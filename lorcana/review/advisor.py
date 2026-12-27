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
from collections import defaultdict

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


def recommend_line(worlds, iterations, rng, max_steps=30, search_kw=None):
    """Play the aggregated best action until the turn ends.
    Returns (steps, worlds_after) where steps are dicts with the action text,
    its value, and the top alternatives at that point."""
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
        steps.append({
            "action": best,
            "text": fmt_action(ref, best),
            "value": ranked[0][2] if ranked[0][0] == best else
            next((v for a, _, v in ranked if a == best), None),
            "alternatives": [(fmt_action(ref, a), n, v) for a, n, v in ranked[:5]
                             if any(a in s for s in legal_sets)],
        })
        nxt = []
        for w, s in zip(live, legal_sets):
            if best in s:
                w.apply(best)
                nxt.append(w)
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
