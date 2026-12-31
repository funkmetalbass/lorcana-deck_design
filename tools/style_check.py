#!/usr/bin/env python3
"""Does a style pilot play like the person it was fitted to?

    python3 tools/style_check.py styles/my-style.json test/logs/game0*.log --games 10

Replays each logged matchup (same decks, same player first) with the style
pilot, and with the plain engine for contrast, against the engine at
--iters / the LORCANA_MCTS_* settings. Prints the same habits for the real
games and both sets of simulated ones. Decisions were fitted one at a time;
this checks that they add up to the same kind of game.
"""
import argparse
import collections
import multiprocessing as mp
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lorcana import loopguard, mcts, pilot, style as S  # noqa: E402
from lorcana.cards import CardDB, parse_decklist  # noqa: E402
from lorcana.engine import Game  # noqa: E402
from lorcana.review import logclean, logparse, tracker  # noqa: E402

CARDS = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
_W = {}


def new():
    return collections.Counter()


def bucket(k):
    return "1-3" if k <= 3 else "4-6" if k <= 6 else "7+"


def tally(st, k, kinds, inked, hand, early):
    b = bucket(k)
    st["turns", b] += 1
    st["inked", b] += inked
    st["hand", b] += hand
    for x, n in kinds.items():
        st[x, b] += n


def real(path, me):
    db = _W.setdefault("db", CardDB(CARDS))
    text = open(path, encoding="utf-8").read()
    text, _ = logclean.clean(text, me, db)
    ev, _ = logparse.parse(text, name_ok=lambda n: db.get(n) is not None)
    t = tracker.track(ev, me, lambda n: db.get(n).card_type if db.get(n) else None,
                      lambda n: db.get(n).text if db.get(n) else "", decisions=True)
    st = new()
    per = collections.defaultdict(collections.Counter)
    for e, snap in t.decisions:
        per[snap.turn][{"shift": "play"}.get(e[0], e[0])] += 1
    turns = [mt for mt in t.my_turns if mt.start is not None]
    for k, mt in enumerate(turns, 1):
        end = mt.end or mt.start
        tally(st, k, per[mt.turn], end.me.inked_this_turn, len(end.me.hand), None)
    st["games"] += 1
    st["wins"] += t.sides[me].lore >= 20
    st["lore"] += t.sides[me].lore
    st["length"] += len(turns)
    m = next((e for e, _, _ in ev if e[0] == "mulligan" and e[1] == me), None)
    st["mull"] += 0 if m is None else len(m[2]) if not isinstance(m[2], int) else m[2]
    first = re.search(r"Turn 1 ---\s*\n(Player \d+)", text).group(1) == me
    return st, first


def simulate(job):
    who, path, first, iters, seed = job
    db = _W.setdefault("db", CardDB(CARDS))
    base = re.sub(r"\.log$", "", path)
    mine = parse_decklist(base + ".deck.txt", db)[0]
    opp = parse_decklist(base + ".meta.txt", db)[0]
    if who == "engine":
        me_pol = mcts.mcts_policy_factory(iters, seed=seed * 2 + 1)
    else:
        me_pol = S.style_policy_factory(who, seed=seed * 2 + 1)
    op_pol = mcts.mcts_policy_factory(iters, seed=seed * 2 + 2)
    seat = 0 if first else 1
    g = Game(mine, opp, seed=seed) if first else Game(opp, mine, seed=seed)
    st = new()
    mf = pilot.mulligan_for(seat, me_pol)

    def mull(game, p):
        back = mf(game, p)
        if p == seat:
            st["mull"] += len(back)
        return back
    g.start(mulligan_fn=mull)
    rng = random.Random(seed)
    k, n, kinds, inked, turn, hand = 0, 0, collections.Counter(), False, None, 0
    while g.winner is None and g.turn < 120 and n < 5000:
        n += 1
        mineturn = g.active == seat
        if mineturn and g.turn != turn:
            turn, k = g.turn, k + 1
            kinds, inked = collections.Counter(), False
        a = (me_pol if mineturn else op_pol)(g, rng)
        if mineturn:
            kinds[S.signature(g, a)[0].replace("shift", "play")] += 1
            inked |= a[0] == "ink"
            hand = len(g.players[seat].hand)
        g.apply(a)
        if mineturn and (g.turn != turn or g.winner is not None):
            tally(st, k, kinds, inked, hand, None)
    st["games"] += 1
    st["wins"] += g.winner == seat
    st["lore"] += min(20, g.players[seat].lore)
    st["length"] += k
    return who, st


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("style")
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--me", default="Player 1")
    ap.add_argument("--games", type=int, default=10, help="per logged game and pilot")
    ap.add_argument("--iters", type=int, default=40, help="the engine's iterations")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--no-engine", action="store_true")
    args = ap.parse_args()
    logs = [p for p in sorted(args.logs) if os.path.getsize(p) > 200]
    tot = {"you": new()}
    jobs = []
    for i, p in enumerate(logs):
        st, first = real(p, args.me)
        tot["you"].update(st)
        for who in [args.style] + ([] if args.no_engine else ["engine"]):
            tot.setdefault(who, new())
            jobs += [(who, p, first, args.iters, 1000 * i + s) for s in range(args.games)]
    with mp.get_context("fork").Pool(args.workers) as pool:
        for who, st in pool.imap_unordered(simulate, jobs):
            tot[who].update(st)
    cols = ["you", args.style] + ([] if args.no_engine else ["engine"])
    print(f"{'':34s}" + "".join(f"{c if c in ('you', 'engine') else 'pilot':>9s}" for c in cols))

    def row(name, f):
        print(f"{name:34s}" + "".join(f"{f(tot[c]):9.2f}" for c in cols))
    row("games", lambda s: s["games"])
    row("win rate", lambda s: s["wins"] / s["games"])
    row("final lore", lambda s: s["lore"] / s["games"])
    row("own turns per game", lambda s: s["length"] / s["games"])
    row("cards mulliganed", lambda s: s["mull"] / s["games"])
    for x in ("quest", "challenge", "play", "sing", "move", "inked", "hand"):
        for b in ("1-3", "4-6", "7+"):
            nm = {"inked": "share of turns with an ink", "hand": "cards left in hand"}.get(
                x, f"{x}s a turn")
            row(f"{nm}, turns {b}", lambda s: s[x, b] / max(1, s["turns", b]))


if __name__ == "__main__":
    main()
