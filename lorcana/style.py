"""A pilot that plays like a particular person (branch play-style-pilot).

The model is a choice model over what that person did in their logged games.
At each decision the legal actions are grouped by what a log would call them
("quest with Lilo", "ink Winterspell"; targets and optional parts of an ability
aren't told apart). A group's score is

    search terms   how good a short MCTS search thinks it is, plus
    habit terms    what kind of move it is, in this situation (features())

and the chance of choosing it is softmax(score). tools/style_fit.py fits the
weights. No feature names a card or a colour, so the model carries over to decks
the person has never played. Inside a group the search's favourite is played.

StylePolicy samples from those chances, so it makes this person's mistakes about
as often as they do. It always searches with the settings it was fitted with
(the weights only mean something for that search), whatever the opponents use.
"""
import json
import math
import os
import random

from . import abilities, mcts
from .memo import frozen

VERSION = 1

SEARCH_TERMS = ("value", "visits")
HABITS = (
    "ink", "ink_cost", "ink_one_drop", "ink_spare_copy", "ink_late", "ink_unlocks",
    "play_character", "play_action", "play_item", "play_location",
    "play_ink_share", "play_one_drop", "shift", "sing",
    "quest", "quest_early", "quest_extra_lore", "quest_exposed", "quest_ahead",
    "challenge", "challenge_early", "challenge_kills", "challenge_dies",
    "challenge_lore", "challenge_location",
    "move", "boost", "activate",
    "pass_with_quest", "pass_with_quest_early", "pass_with_play", "pass_with_ink",
)
TERMS = SEARCH_TERMS + HABITS
EARLY = 3          # own turns 1-3


def my_turn_number(g):
    """The active player's own turn count (their 1st, 2nd, ... turn)."""
    return (g.turn + 1) // 2 if g.n == 2 else (g.turn - 1) // g.n + 1


def _is_shift(a):
    return a[0] == "play" and len(a) > 2 and isinstance(a[2], tuple) and any(
        isinstance(x, tuple) and x and "shift" in str(x[0]) for x in a[2])


def _obj_name(g, uid):
    o = g.chars.get(uid) or g.locs.get(uid)
    if o is None:
        o = next((it for q in range(g.n) for it in g.items[q] if it.uid == uid), None)
    return o.card.name if o is not None else str(uid)


def signature(g, a):
    """What a log would call this action."""
    k = a[0]
    if k == "pass":
        return ("pass",)
    if k == "ink":
        return ("ink", a[1])
    if k in ("play", "play_discard"):
        return ("shift" if _is_shift(a) else "play", a[1])
    if k in ("sing", "sing_together"):
        return ("sing", a[1])
    if k == "cast":
        return ("cast", a[1])
    if k == "quest":
        return ("quest", _obj_name(g, a[1]))
    if k == "challenge":
        return ("challenge", _obj_name(g, a[1]), _obj_name(g, a[3]))
    if k == "move":
        return ("move", _obj_name(g, a[1]), _obj_name(g, a[2]))
    if k == "boost":
        return ("boost", _obj_name(g, a[2]))
    if k == "activate":
        return ("activate", a[1]) + tuple(_obj_name(g, x) for x in a[2:3]
                                          if isinstance(x, int))
    return (k,) + tuple(str(x) for x in a[1:2])


def groups(g, legal):
    """{signature: [actions]}, in legal-action order."""
    out = {}
    for a in legal:
        out.setdefault(signature(g, a), []).append(a)
    return out


def features(g, sigs):
    """{signature: {habit term: value}} for the active player's options.
    sigs is groups(g, legal)."""
    with frozen(g):
        return {s: _features(g, s, acts[0], sigs) for s, acts in sigs.items()}


def _features(g, s, a, sigs):
    p = g.active
    pl = g.players[p]
    early = my_turn_number(g) <= EARLY
    k = s[0]
    f = {}
    if k == "pass":
        n = sum(len(v) for t, v in sigs.items() if t[0] == "quest")
        if n:
            f["pass_with_quest"] = 1.0
            if early:
                f["pass_with_quest_early"] = 1.0
        if any(t[0] in ("play", "shift", "sing", "cast") for t in sigs):
            f["pass_with_play"] = 1.0
        if any(t[0] == "ink" for t in sigs):
            f["pass_with_ink"] = 1.0
        return f
    zone = pl.discard if a[0] == "play_discard" or (k == "ink" and len(a) > 2) else pl.hand
    card = next((c for c in zone if c.name == a[1]), None) \
        if k in ("ink", "play", "shift", "sing", "cast") else None
    if k == "ink":
        f["ink"] = 1.0
        if card is not None:
            f["ink_cost"] = (card.cost - 3) / 3.0
            if card.cost <= 1:
                f["ink_one_drop"] = 1.0
            if sum(c.name == card.name for c in zone) > 1:
                f["ink_spare_copy"] = 1.0
        if my_turn_number(g) > 6:
            f["ink_late"] = 1.0
        # one more ink pays for a card in hand that is out of reach now
        if any(c is not card and g.play_cost(p, c) == pl.ink_ready + 1 for c in pl.hand):
            f["ink_unlocks"] = 1.0
    elif k == "shift":
        f["shift"] = 1.0
    elif k in ("sing", "cast"):
        f["sing"] = 1.0
    elif k == "play":
        t = card.card_type if card is not None else "Character"
        f[{"Character": "play_character", "Item": "play_item",
           "Location": "play_location"}.get(t, "play_action")] = 1.0
        if card is not None:
            have = max(1, pl.ink_ready)
            f["play_ink_share"] = min(1.0, g.play_cost(p, card) / have)
            if card.cost <= 1 and t == "Character":
                f["play_one_drop"] = 1.0
    elif k == "quest":
        ch = g.chars[a[1]]
        f["quest"] = 1.0
        if early:
            f["quest_early"] = 1.0
        f["quest_extra_lore"] = max(-1, g.eff_lore(ch) - 1)
        left = g.eff_willpower(ch) - ch.damage
        if any(g.eff_strength(o) - g.eff_resist(ch) >= left for o in g.opp_chars(p)) \
                and not g.has_evasive(ch):
            f["quest_exposed"] = 1.0
        opp = max(g.players[q].lore for q in g.opponents(p))
        f["quest_ahead"] = (pl.lore - opp) / 10.0
    elif k == "challenge":
        ch = g.chars[a[1]]
        if a[2] == "loc":
            f["challenge_location"] = 1.0
        else:
            d = g.chars[a[3]]
            f["challenge"] = 1.0
            if early:
                f["challenge_early"] = 1.0
            hit = g.eff_strength(ch) + abilities.challenger_bonus(g, ch) - g.eff_resist(d)
            back = g.eff_strength(d) - g.eff_resist(ch)
            if d.damage + max(0, hit) >= g.eff_willpower(d):
                f["challenge_kills"] = 1.0
            if ch.damage + max(0, back) >= g.eff_willpower(ch):
                f["challenge_dies"] = 1.0
            f["challenge_lore"] = float(g.eff_lore(d))
    elif k in ("move", "boost", "activate"):
        f[k] = 1.0
    return f


def search_terms(sigs, ranked):
    """{signature: (value, visits, favourite action)} from mcts.search's ranked
    list. value is the shrunk mean value on the log-odds scale, relative to the
    average option; visits is the log share of visits."""
    by = {a: (n, v) for a, n, v in ranked}
    total = sum(n for n, _ in by.values()) or 1
    mean = sum(n * v for n, v in by.values()) / total
    out = {}
    for s, acts in sigs.items():
        best = max(acts, key=lambda a: by.get(a, (0, 0.0)))
        n, v = by.get(best, (0, mean))
        q = (n * v + 2 * mean) / (n + 2)
        out[s] = (_logit(q), math.log(n + 1.0), best)
    m0 = sum(x[0] for x in out.values()) / len(out)
    m1 = sum(x[1] for x in out.values()) / len(out)
    return {s: (x[0] - m0, x[1] - m1, x[2]) for s, x in out.items()}


def _logit(q):
    q = min(0.995, max(0.005, q))
    return math.log(q / (1.0 - q))


class Style:
    """A fitted style: weights, the search they belong to, and the mulligan."""

    def __init__(self, spec, path=None):
        if spec.get("version") != VERSION:
            raise ValueError(f"{path}: style version {spec.get('version')}, "
                             f"this code has {VERSION}")
        unknown = set(spec["weights"]) - set(TERMS)
        if unknown:
            raise ValueError(f"{path}: unknown style terms {sorted(unknown)}")
        self.spec, self.path = spec, path
        self.w = {k: float(v) for k, v in spec["weights"].items() if v}
        self.search = dict(spec["search"])
        self.mull = spec.get("mulligan")

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f), path)

    def key(self):
        """Short id for checkpoint signatures: name and a digest of the file."""
        import hashlib
        h = hashlib.sha1(json.dumps(self.spec, sort_keys=True).encode()).hexdigest()[:8]
        name = os.path.splitext(os.path.basename(self.path or "style"))[0]
        return f"{name}@{h}"

    def chances(self, g, legal, ranked):
        """[(signature, favourite action, probability)]."""
        sigs = groups(g, legal)
        fs = features(g, sigs)
        st = search_terms(sigs, ranked)
        w = self.w
        z = []
        for s in sigs:
            v, n, _ = st[s]
            z.append(w.get("value", 0.0) * v + w.get("visits", 0.0) * n
                     + sum(w.get(k, 0.0) * x for k, x in fs[s].items()))
        top = max(z)
        e = [math.exp(x - top) for x in z]
        tot = sum(e)
        return [(s, st[s][2], x / tot) for s, x in zip(sigs, e)]

    # -- opening hand -------------------------------------------------------
    def mulligan(self, hand, rng):
        """The cards to put back, sampled card by card (see fit_mulligan in
        tools/style_fit.py)."""
        m = self.mull
        if not m:
            return None
        one = any(c.cost <= 1 for c in hand)
        if not one and rng.random() < m["all_without_one_drop"]:
            return list(hand)
        out, seen = [], set()
        for c in hand:
            z = m["base"] + m["cost"] * (c.cost - 3) + m["not_inkable"] * (not c.inkable) \
                + m["extra_copy"] * (c.name in seen)
            seen.add(c.name)
            if rng.random() < 1.0 / (1.0 + math.exp(-z)):
                out.append(c)
        return out


def style_policy_factory(style, seed=None, iterations=None):
    """An MCTS player that chooses like `style` (a Style or a path).
    policy.decisions / policy.off_best count its real choices and how often it
    didn't play the search's favourite. policy.mulligan(game, p) is its opening
    hand rule."""
    if not isinstance(style, Style):
        style = Style.load(style)
    kw = dict(style.search)
    iters = iterations or kw.pop("iterations")
    kw.pop("iterations", None)
    rng = random.Random(seed)
    srng = random.Random(f"style:{seed}")

    def policy(game, _rng=None):
        legal = game.legal_actions()
        if len(legal) == 1:
            return legal[0]
        best, ranked = mcts.search(game, iterations=iters, rng=rng, **kw)
        opts = style.chances(game, legal, ranked)
        r = srng.random()
        a = opts[-1][1]
        for _s, act, pr in opts:
            r -= pr
            if r < 0:
                a = act
                break
        policy.decisions += 1
        policy.off_best += a != best
        return a

    def mulligan(game, p):
        return style.mulligan(game.players[p].hand, srng)

    policy.decisions = policy.off_best = 0
    policy.mulligan = mulligan if style.mull else None
    policy.style = style
    return policy
