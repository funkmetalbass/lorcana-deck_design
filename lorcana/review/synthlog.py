"""Play an engine game and write it in the finished-log grammar, with the true
state recorded at the start of each player's turn. Used to test the tracker
(tracker output vs the engine's real state) and to demo the reviewer.

The log is written from state differences after each action, as a real
client's log would show them: draws, discards, banishes, damage counters.
What the engine does that this writer has no line for (activated abilities,
moves, cards returned to hand) is written as a free-text line the parser
reports as unparsed, so drift from those shows up in the test.
"""
import random
from collections import Counter

from ..engine import Game
from ..policies import default_mulligan, greedy_policy

P = ("Player 1", "Player 2")


def _state(g):
    return {
        "hand": [Counter(c.name for c in pl.hand) for pl in g.players],
        "chars": {u: (c.card.name, c.owner, c.damage, c.exerted)
                  for u, c in g.chars.items()},
        "items": {it.uid: (it.card.name, q) for q in range(g.n) for it in g.items[q]},
        "locs": {u: (l.card.name, l.owner, l.damage) for u, l in g.locs.items()},
        "discard": [Counter(c.name for c in pl.discard) for pl in g.players],
        "lore": [pl.lore for pl in g.players],
        "ready": [pl.ink_ready for pl in g.players],
        "ink": [pl.ink_total for pl in g.players],
    }


def truth(g):
    """The facts the tracker should reproduce, for each seat."""
    out = []
    for q, pl in enumerate(g.players):
        out.append({
            "lore": pl.lore,
            "ink": pl.ink_total,
            "hand": sorted(c.name for c in pl.hand),
            "chars": sorted((c.card.name, c.damage, c.exerted)
                            for c in g.my_chars(q)),
            "discard": sorted(c.name for c in pl.discard),
        })
    return out


def play_logged(deckA, deckB, seed=1, turn_cap=60, policies=None):
    """Returns (log_lines, truths) where truths[turn] = truth(g) right after
    that turn's draw."""
    g = Game(deckA, deckB, seed=seed)
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    rng = random.Random(seed)
    pols = policies or (lambda gg, r: greedy_policy(gg, r),) * 2
    out = []
    truths = {}

    def header():
        out.append(f"--- Turn {g.turn} ---")
        out.append(f"{P[g.active]}'s turn begins")
        truths[g.turn] = truth(g)

    # the first turn's state: no draw on turn 1
    header()
    while g.winner is None and g.turn < turn_cap:
        p = g.active
        a = pols[p](g, rng)
        before = _state(g)
        turn_before = g.turn
        if a == ("pass",):
            out.append(f"{P[p]} ended their turn")
            g.apply(a)
            if g.winner is None:
                # what happened at the start of the new turn (draw etc.)
                mid = _state(g)
                out.insert(len(out), f"--- Turn {g.turn} ---")
                out.append(f"{P[g.active]}'s turn begins")
                _diff(g, before, mid, out, skip=None)
                truths[g.turn] = truth(g)
            continue
        line, skip = _action_line(g, a, before)
        g.apply(a)
        if line is None:
            line = _after_line(g, a, before)
        out.append(line)
        _diff(g, before, _state(g), out, skip=skip)
        if g.turn != turn_before and g.winner is None:
            header()
    if g.winner is not None:
        out.append(f"{P[g.winner]} won with {g.players[g.winner].lore} [LORE]!")
    return out, truths


def _action_line(g, a, before):
    p = g.active
    k = a[0]
    if k == "ink":
        return f"{P[p]} added {a[1]} to ink", ("hand", p, a[1], "ink")
    if k == "quest":
        ch = g.chars[a[1]]
        lore = g.players[p].lore
        return None, ("quest", a[1], ch.card.name, lore)
    if k == "challenge":
        return None, ("challenge", a[1], a[3])
    if k == "play":
        return None, ("hand", p, a[1])
    if k in ("sing", "sing_together"):
        return None, ("hand", p, a[1])
    return None, None


def _after_line(g, a, before):
    p = g.active
    k = a[0]
    if k == "quest":
        name = before["chars"][a[1]][0]
        lb, la = before["lore"][p], g.players[p].lore
        return f"{P[p]} quested with {name} (+{la - lb} [LORE], {lb} -> {la})"
    if k == "challenge":
        an = before["chars"][a[1]][0]
        dn = (before["chars"].get(a[3]) or before["locs"].get(a[3]))[0]
        ac = g.chars.get(a[1])
        dc = g.chars.get(a[3]) or g.locs.get(a[3])
        # a banished combatant shows as full damage (the banish line follows)
        ad = ac.damage if ac else 99
        dd = dc.damage if dc else 99
        return (f"{P[p]} challenged {dn} with {an} | {an} dealt 0 dmg to {dn} "
                f"({dd}/0 [WILLPOWER]), took 0 dmg ({ad}/0 [WILLPOWER])")
    if k == "play":
        pd = dict(a[2]) if len(a) > 2 and a[2] else {}
        spent = before["ready"][p] - g.players[p].ink_ready
        if pd.get("shift"):
            base = before["chars"][pd["shift"]][0]
            return f"{P[p]} shifted {a[1]} onto {base} (Shift {spent})"
        return f"{P[p]} played {a[1]} (cost {spent})"
    if k in ("sing", "sing_together"):
        singers = [before["chars"][u][0] for u, c in g.chars.items()
                   if u in before["chars"] and c.exerted and not before["chars"][u][3]]
        return f"{P[p]} sang {a[1]} with {' and '.join(singers) or '?'}"
    return f"{P[p]} used {a}"


def _diff(g, before, after, out, skip):
    """Lines for the side effects of one action."""
    # banishes
    for u, (name, owner, dmg, ex) in before["chars"].items():
        if u not in after["chars"]:
            out.append(f"{name} was banished")
    for u, (name, owner, dmg) in before["locs"].items():
        if u not in after["locs"]:
            out.append(f"{name} was banished")
    for u, (name, owner) in before["items"].items():
        if u not in after["items"]:
            out.append(f"{name} was banished")
    # effect damage on characters that survived (challenge damage is in
    # the challenge line)
    chal = set(skip[1:3]) if skip and skip[0] == "challenge" else set()
    for u, (name, owner, dmg, ex) in after["chars"].items():
        if u in before["chars"] and u not in chal:
            d0 = before["chars"][u][2]
            if dmg > d0:
                out.append(f"{dmg - d0} damage counters put on {name}")
    # lore from anything but the quest line itself
    for q in range(g.n):
        lb, la = before["lore"][q], after["lore"][q]
        if la != lb and not (skip and skip[0] == "quest" and q == g.active):
            out.append(f"{P[q]} gained {la - lb} [LORE] ({lb} -> {la})")
    # hand changes
    for q in range(g.n):
        hb, ha = before["hand"][q], after["hand"][q]
        gone = hb - ha
        if skip and skip[0] == "hand" and skip[1] == q:
            gone[skip[2]] -= 1
            gone = +gone
        added = ha - hb
        for name, k in added.items():
            for _ in range(k):
                out.append(f"{P[q]} drew {name}")
        new_disc = after["discard"][q] - before["discard"][q]
        new_ink = after["ink"][q] - before["ink"][q]
        if skip and skip[0] == "hand" and skip[1] == q and skip[3:] == ("ink",):
            new_ink -= 1
        for name, k in gone.items():
            for _ in range(k):
                if new_ink > 0:
                    new_ink -= 1
                    out.append(f"{P[q]} added {name} to ink")
                elif new_disc[name] > 0:
                    new_disc[name] -= 1
                    out.append(f"{P[q]} discarded {name} from hand")
                else:
                    out.append(f"{P[q]} moved {name} out of hand")
