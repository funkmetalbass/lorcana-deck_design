"""Multiplayer (pod) games: running them and summarising results.

A "pod" is 3+ decks playing all-vs-all in one game (Format Coconut is
recommended for 3 or 4 players). Seat 0 goes first; turns pass to seat 1, 2...
"""
import random, time
from collections import Counter

from ..engine import Game
from ..policies import default_mulligan
from ..runner import fmt_action


def run_pod(decks, policies, seed=None, coconuts=None, lore_to_win=25,
            turn_cap=None, log=None):
    """Play one game. `decks`, `policies` and `coconuts` are per seat.
    Returns the finished Game; game.winner is None if the turn cap hit
    (then the seat with the most lore wins ties-to-None, see pod_winner)."""
    n = len(decks)
    g = Game(*decks, seed=seed, log=log, coconuts=coconuts,
             lore_to_win=lore_to_win)
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    rng = random.Random(seed)
    cap = turn_cap if turn_cap is not None else 60 * n
    while g.winner is None and g.turn < cap:
        a = policies[g.active](g, rng)
        if log is not None:
            log.append(f"P{g.active}: {fmt_action(g, a)}")
        g.apply(a)
    return g


def pod_winner(g):
    """Winner, or at the turn cap the unique lore leader among living
    players (None on a tie)."""
    if g.winner is not None:
        return g.winner
    alive = [q for q in range(g.n) if g.alive[q]]
    best = max(g.players[q].lore for q in alive)
    top = [q for q in alive if g.players[q].lore == best]
    return top[0] if len(top) == 1 else None


def simulate_pod(decks, names, policies, games, seed=0, coconuts=None,
                 lore_to_win=25, rotate=True, progress=None):
    """Play `games` seeds. With rotate=True each seed is played in all n
    cyclic seatings (n games per seed), so every deck sits in every seat
    equally often and starting-player advantage cancels out.

    Returns a dict of per-deck stats keyed by deck index."""
    n = len(decks)
    stats = {i: Counter() for i in range(n)}
    lengths, t0, played = [], time.time(), 0
    rotations = range(n) if rotate else range(1)
    for s in range(games):
        for r in rotations:
            order = [(i + r) % n for i in range(n)]       # seat -> deck index
            g = run_pod([decks[i] for i in order],
                        [policies[i] for i in order],
                        seed=seed + s,
                        coconuts=[coconuts[i] for i in order] if coconuts else None,
                        lore_to_win=lore_to_win)
            w = pod_winner(g)
            for seat, i in enumerate(order):
                st = stats[i]
                st["games"] += 1
                st["lore"] += g.players[seat].lore
                st[f"seat{seat}_games"] += 1
                if w == seat:
                    st["wins"] += 1
                    st[f"seat{seat}_wins"] += 1
                if seat in g.eliminated:
                    st["decked"] += 1
            if g.winner is None:
                stats[0]["_capped"] += 1
            lengths.append(g.turn)
            played += 1
            if progress:
                progress(played, games * len(rotations), time.time() - t0)
    return {"stats": stats, "names": names, "lengths": lengths,
            "seconds": time.time() - t0, "games": played}


def format_report(res):
    n = len(res["names"])
    games = res["games"]
    lines = [f"{games} games, {res['seconds']:.1f}s "
             f"({res['seconds'] / max(1, games):.2f}s/game), "
             f"avg length {sum(res['lengths']) / max(1, games) / n:.1f} rounds "
             f"({sum(res['lengths']) / max(1, games):.1f} turns)"]
    capped = res["stats"][0]["_capped"]
    if capped:
        lines.append(f"{capped} game(s) hit the turn cap (decided on lore)")
    lines.append(f"{'deck':44s} {'win%':>6s} {'(vs ' + str(round(100 / n)) + '%)':>8s}"
                 f" {'avg lore':>9s} {'decked':>7s}   wins by seat")
    for i, name in enumerate(res["names"]):
        st = res["stats"][i]
        g_ = max(1, st["games"])
        seats = " ".join(f"{st[f'seat{s}_wins']}/{st[f'seat{s}_games']}"
                         for s in range(n))
        lines.append(f"{name[:44]:44s} {100 * st['wins'] / g_:6.1f} {'':8s}"
                     f" {st['lore'] / g_:9.1f} {st['decked']:7d}   {seats}")
    return "\n".join(lines)
