"""Search the rebuilt positions and compare your turn with the engine's.

For each of your turns:
  1. Build K worlds from the start-of-turn snapshot (hidden cards sampled).
  2. Recommended line: search every world, add up the visits per action, play
     the most visited one in every world where it is legal, repeat until it
     passes.
  3. Score both lines the same way: the position right after the turn ends
     (the recommended line's worlds after its pass; your end-of-turn snapshot
     after a pass) is searched from the opponent's side, and its value is the
     mean value of the opponent's most visited reply, from your side. So
     "turn cost" = recommended value - your value, both measured one ply into
     the opponent's turn with the same search.

Values come from mcts.search (win = 1, loss = 0, otherwise the position
score at the end of a greedy rollout), so read them as estimated win chances,
with noise of a few points. search_kw passes rollout_cap and evaluator to
every search; tools/review_game.py defaults to 2-half-turn rollouts scored by
the learned evaluator.
"""
import random
import re
from collections import Counter, defaultdict

from .. import mcts
from ..runner import fmt_action
from .position import build_worlds


def aggregate_search(worlds, iterations, rng, search_kw=None):
    """Search each world with iterations // len(worlds) iterations; return
    [(action, visits, mean value)] summed over worlds, most visited first."""
    vis = defaultdict(int)
    tot = defaultdict(float)
    per = max(1, iterations // max(1, len(worlds)))
    for w in worlds:
        _, ranked = mcts.search(w, iterations=per, rng=rng, perspective=0,
                                **(search_kw or {}))
        for a, n, v in ranked:
            vis[a] += n
            tot[a] += n * v
    out = [(a, vis[a], tot[a] / vis[a] if vis[a] else 0.0) for a in vis]
    out.sort(key=lambda t: (-t[1], -t[2]))
    return out


def position_value(worlds, iterations, rng, search_kw=None):
    """Value, for seat 0, of positions where the opponent is to act (or the
    game is over)."""
    vals = []
    live = []
    for w in worlds:
        if w.winner is not None:
            vals.append(1.0 if w.winner == 0 else 0.0)
        else:
            live.append(w)
    per = max(1, iterations // max(1, len(worlds)))
    for w in live:
        kw = search_kw or {}
        if w.active == 0:          # opponent's turn was skipped: search our move
            _, ranked = mcts.search(w, iterations=per, rng=rng, perspective=0, **kw)
            vals.append(max(v for _, _, v in ranked) if ranked else 0.5)
            continue
        _, ranked = mcts.search(w, iterations=per, rng=rng, perspective=0, **kw)
        vals.append(ranked[0][2] if ranked else mcts.evaluate(w, 0))
    return sum(vals) / len(vals) if vals else 0.5


# --- what an action did: targets and side effects ----------------------------
# Targets and choices inside abilities aren't part of the action the search
# picks: each card's code chooses them with a fixed rule when the ability
# resolves (Hades - Looking for a Deal: the opposing character with the most
# lore). So the line shows them by comparing the board before and after each
# step, plus the lines where a card's code names its choice.

def _capture(g):
    return {
        "chars": {u: (c.card.name, c.owner, c.damage, c.exerted)
                  for u, c in g.chars.items()},
        "items": {it.uid: (it.card.name, q) for q in range(g.n) for it in g.items[q]},
        "locs": {u: (l.card.name, l.owner, l.damage) for u, l in g.locs.items()},
        "hand": [Counter(c.name for c in pl.hand) for pl in g.players],
        "deck": [Counter(c.name for c in pl.deck) for pl in g.players],
        "discard": [Counter(c.name for c in pl.discard) for pl in g.players],
        "inkc": [Counter(c.name for c in pl.ink_cards) for pl in g.players],
        "ink": [pl.ink_total for pl in g.players],
        "lore": [pl.lore for pl in g.players],
        "under": Counter(x.name for c in g.chars.values() for x in c.under),
    }


WHO = ("your", "the opponent's")
WHO_SUBJ = ("you", "the opponent")


def _fate(before, after, q, name):
    """Where a permanent named `name` (owner q) went after leaving play."""
    if after["discard"][q][name] > before["discard"][q][name]:
        return "banished"
    if after["hand"][q][name] > before["hand"][q][name]:
        return "returned to hand"
    if after["inkc"][q][name] > before["inkc"][q][name]:
        return "put into the inkwell"
    if after["deck"][q][name] > before["deck"][q][name]:
        return "put into the deck"
    if after["under"][name] > before["under"][name]:
        return None          # shifted onto: not news
    return "left play"


_CHOICE_LINE = re.compile(r"^[A-Z][A-Z0-9 ,.'&-]*[A-Z!?]:\s")


def _tidy_emit(line):
    line = line.strip()
    line = re.sub(r"\bP0 keeps\b", "you keep", line)
    line = re.sub(r"\bP1 keeps\b", "the opponent keeps", line)
    line = re.sub(r"\bP0\b", "you", line)
    line = re.sub(r"\bP1\b", "the opponent", line)
    return line


def action_effects(before, g, action, emitted):
    """Plain-English effects of `action`, from the board before and after it.
    Your own draws are counted, not named: in a sampled world the card names
    are random."""
    if action[0] == "pass":
        return []             # what follows is the opponent's turn starting
    after = _capture(g)
    p = 0
    out = []
    subject = set()
    if action[0] in ("quest", "challenge", "move") and len(action) > 1:
        subject.add(action[1])
    # characters
    for u, (name, q, dmg, ex) in before["chars"].items():
        if u not in after["chars"]:
            f = _fate(before, after, q, name)
            if f:
                out.append(f"{WHO[q].capitalize()} {name} {f}")
            continue
        _, _, dmg2, ex2 = after["chars"][u]
        if dmg2 > dmg:
            out.append(f"{dmg2 - dmg} damage to {WHO[q]} {name}")
        elif dmg2 < dmg:
            out.append(f"{dmg - dmg2} damage removed from {WHO[q]} {name}")
        if ex2 != ex and u not in subject:
            if action[0] in ("sing", "sing_together") and ex2 and q == p:
                out.append(f"Sung by {name}")
            else:
                out.append(f"{WHO[q].capitalize()} {name} {'exerted' if ex2 else 'readied'}")
    played = action[1] if action[0] in ("play", "play_discard") else None
    for u, (name, q, _, ex) in after["chars"].items():
        if u not in before["chars"] and not (name == played and q == p):
            out.append(f"{name} enters play for {WHO_SUBJ[q]}")
    for kind in ("items", "locs"):
        for u, val in before[kind].items():
            if u not in after[kind]:
                name, q = val[0], val[1]
                f = _fate(before, after, q, name)
                if f:
                    out.append(f"{WHO[q].capitalize()} {name} {f}")
    for kind in ("items", "locs"):
        for u, val in after[kind].items():
            name, q = val[0], val[1]
            if u not in before[kind] and not (name == played and q == p):
                out.append(f"{name} enters play for {WHO_SUBJ[q]}")
    # cards, ink, lore
    for q in range(g.n):
        drawn = sum(after["hand"][q].values()) - sum(before["hand"][q].values())
        if action[0] in ("play", "sing", "sing_together", "ink", "play_discard") and q == p:
            drawn += 1                       # the card that left the hand
        if drawn > 0:
            out.append(f"{WHO_SUBJ[q].capitalize()} draw{'s' if q else ''} {drawn}")
        elif drawn < 0:
            out.append(f"{WHO_SUBJ[q].capitalize()} discard{'s' if q else ''} {-drawn}")
        ink = after["ink"][q] - before["ink"][q] - (1 if action[0] == "ink" and q == p else 0)
        if ink:
            out.append(f"{WHO_SUBJ[q].capitalize()} {'gain' if q == 0 else 'gains'} "
                       f"{ink} ink" if ink > 0 else f"{WHO_SUBJ[q]} loses {-ink} ink")
        lore = after["lore"][q] - before["lore"][q]
        if action[0] == "quest" and q == p:
            lore -= g.eff_lore(g.chars[action[1]]) if action[1] in g.chars else lore
        if lore:
            out.append(f"{WHO_SUBJ[q].capitalize()} {'+' if lore > 0 else ''}{lore} lore")
    # what the card's code says it chose goes first
    chose = [_tidy_emit(t.strip()) for t in emitted if _CHOICE_LINE.match(t.strip())]
    return chose + out


RULE_PICKED = ("play", "play_discard", "sing", "sing_together", "activate", "cast")


def picked_by_rule(action, effects):
    """True when an ability, not the action itself, chose who was affected:
    the reviewer flags these, since the search didn't weigh other targets."""
    if not effects:
        return False
    if any(":" in e for e in effects):          # the card's code named its choice
        return True
    if action[0] == "quest":                    # a quest trigger hit something
        return any("damage" in e or "banished" in e or "returned" in e
                   or "exerted" in e or "readied" in e for e in effects)
    if action[0] not in RULE_PICKED:
        return False
    return any("opponent's" in e or e.startswith("Your ") for e in effects)


def _world_for(action, ref, worlds, legal_sets):
    """[a world `action` is legal in], `ref` if it can be; [] if none. Sampled
    worlds drift apart once unknown cards are drawn, so a move may refer to a
    character that only some of them have."""
    ok = [w for w, s in zip(worlds, legal_sets) if action in s]
    return [ref] if any(w is ref for w in ok) else ok[:1]


def recommend_line(worlds, iterations, rng, max_steps=30, search_kw=None,
                   note=None, on_step=None):
    """Play the aggregated best action until the turn ends.
    Returns (steps, worlds_after) where steps are dicts with the action text,
    its value, and the top alternatives at that point. note(world, action) ->
    dict is added to each step, from a world just before the action; on_step
    is called with each step as soon as it is found."""
    steps = []
    worlds = [w.clone() for w in worlds]
    for _ in range(max_steps):
        live = [w for w in worlds if w.winner is None and w.active == 0]
        if not live:
            break
        legal_sets = [set(w.legal_actions()) for w in live]
        if all(len(s) == 1 for s in legal_sets) and len(set.union(*legal_sets)) == 1:
            best = next(iter(legal_sets[0]))
            ranked = [(best, 1, None)]
        else:
            ranked = aggregate_search(live, iterations, rng, search_kw)
            # prefer an action legal in every world
            common = set.intersection(*legal_sets)
            pick = [r for r in ranked if r[0] in common] or ranked
            best = pick[0][0]
        ref = next(w for w, s in zip(live, legal_sets) if best in s)
        text = fmt_action(ref, best)
        steps.append({
            "action": best,
            "text": text,
            "value": ranked[0][2] if ranked[0][0] == best else
            next((v for a, _, v in ranked if a == best), None),
            "alternatives": [(fmt_action(w, a), n, v) for a, n, v in ranked[:5]
                             for w in _world_for(a, ref, live, legal_sets)],
        })
        if note:
            steps[-1].update(note(ref, best))
        nxt = []
        for w, s in zip(live, legal_sets):
            if best in s:
                if w is ref:
                    before = _capture(w)
                    w.log = []
                    w.apply(best)
                    emitted, w.log = w.log, None
                    eff = action_effects(before, w, best, emitted)
                    steps[-1]["effects"] = eff
                    steps[-1]["rule_picked"] = picked_by_rule(best, eff)
                else:
                    w.apply(best)
                nxt.append(w)
        if on_step:
            on_step(steps[-1])
        worlds = nxt + [w for w in worlds if w not in live]
        if best == ("pass",) or not nxt:
            break
    return steps, worlds


EVAL_FACTOR = 4   # scoring a finished turn gets this many times the iterations


def review_turn(my_turn, db, my_deck, opp_model, worlds_k=3, iterations=600,
                seed=0, warn=lambda m: None, search_kw=None):
    """Everything the report needs for one of your turns. Both lines are
    scored with the same random stream (common random numbers), so the
    difference between them is steadier than either value."""
    rng = random.Random(seed)
    res = {"turn": my_turn.turn, "lines": my_turn.lines}
    snap = my_turn.now or my_turn.start
    if snap is None:
        return res
    res["from_now"] = my_turn.now is not None
    start_worlds = build_worlds(snap, db, my_deck, opp_model,
                                worlds_k, seed, warn)
    w0 = start_worlds[0]
    res["board"] = describe(w0, snap)
    steps, after = recommend_line(start_worlds, iterations, rng, search_kw=search_kw)
    res["recommended"] = steps
    res["first_choices"] = steps[0]["alternatives"] if steps else []
    eval_iters = iterations * EVAL_FACTOR
    res["best_value"] = position_value(after, eval_iters, random.Random(seed + 7),
                                       search_kw)
    if my_turn.won:
        res["won"] = True
        res["your_value"] = 1.0
        res["cost"] = res["best_value"] - 1.0
    elif my_turn.end is not None:
        end_worlds = build_worlds(my_turn.end, db, my_deck, opp_model,
                                  worlds_k, seed, warn)
        for w in end_worlds:
            if w.winner is None and w.active == 0:
                w.apply(("pass",))
        res["your_value"] = position_value(end_worlds, eval_iters,
                                           random.Random(seed + 7), search_kw)
        res["cost"] = res["best_value"] - res["your_value"]
        played = [ln for ln in my_turn.lines]
        res["unused_in_line"] = _cards_in_line_not_played(steps, played)
    return res


def _cards_in_line_not_played(steps, your_lines):
    """Cards the recommended line plays/sings that never appear in what you
    played this turn (the usual sign of a missed play or combo), plus "no ink
    this turn" when the line inks and you didn't."""
    played = "\n".join(ln for ln in your_lines
                       if " played " in ln or " sang " in ln or " shifted " in ln).lower()
    you_inked = any(" to ink" in ln for ln in your_lines)
    out = []
    for st in steps:
        a = st["action"]
        if a[0] in ("play", "sing", "sing_together", "play_discard") \
                and a[1].lower() not in played:
            out.append(a[1])
        elif a[0] == "ink" and not you_inked:
            out.append(f"no ink this turn (the engine inks {a[1]})")
    return out


def describe(g, snap):
    """Short text of the rebuilt board, from your side."""
    lines = []
    for seat, tag, side in ((0, "You", snap.me), (1, "Opponent", snap.opp)):
        pl = g.players[seat]
        drops = f" + {pl.ink_drops} ink drop{'s' if pl.ink_drops != 1 else ''}" \
            if pl.ink_drops else ""
        lines.append(f"{tag}: lore {pl.lore}, ink {pl.ink_total}{drops}, hand {len(pl.hand)}, "
                     f"deck {len(pl.deck)}, discard {len(pl.discard)}")
        perms = []
        for ch in g.my_chars(seat):
            s = f"{ch.card.name} {g.eff_strength(ch)}/{g.eff_willpower(ch)}"
            if ch.damage:
                s += f" ({ch.damage} dmg)"
            if ch.exerted:
                s += " exerted"
            perms.append(s)
        for loc in g.my_locs(seat):
            perms.append(f"{loc.card.name} (location"
                         + (f", {loc.damage} dmg" if loc.damage else "") + ")")
        for it in g.items[seat]:
            perms.append(f"{it.card.name} (item)")
        lines.append("  in play: " + ("; ".join(perms) if perms else "nothing"))
        if seat == 0:
            known = [n for n in snap.me.hand_names() if n]
            unknown = len(snap.me.hand) - len(known)
            lines.append("  hand: " + (", ".join(known) or "-")
                         + (f" + {unknown} unrevealed (sampled)" if unknown else ""))
    return lines
