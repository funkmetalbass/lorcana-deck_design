#!/usr/bin/env python3
"""Round-robin / one-vs-field matchup matrix.

    # every meta deck vs every other (who is strongest in-sim?)
    python3 tools/roundrobin.py --db card_lists/master_list-core.json \
        --decks meta_decks/*.txt --games 200

    # one (or a few) of your decks vs the whole field
    python3 tools/roundrobin.py --db card_lists/master_list-core.json \
        --hero my_decks/foo.txt --decks meta_decks/*.txt --games 200 \
        --policy mcts --iters 60 --workers 6

Seats alternate every game and seeds are shared across pairings, so results
are reproducible. Prints win% for the row deck vs the column deck plus a
field mean and worst matchup per row.
"""
import argparse
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lorcana.cards import CardDB, parse_decklist          # noqa: E402
from lorcana.gauntlet import _play, make_policy           # noqa: E402

_W = {}


def _init(db_path, paths, policy, iters):
    db = CardDB(db_path)
    _W["decks"] = {p: parse_decklist(p, db)[0] for p in paths}
    _W["pol"] = (policy, iters)


def _task(t):
    a, b, seed = t
    policy, iters = _W["pol"]
    pa = make_policy(policy, iters, seed=1000 + seed)
    pb = make_policy(policy, iters, seed=2000 + seed)
    won = _play(_W["decks"][a], _W["decks"][b], pa, pb, seed, seed % 2 == 0)
    return a, b, won


def label(p):
    return os.path.splitext(os.path.basename(p))[0].replace("set14meta_", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="card_lists/master_list-core.json")
    ap.add_argument("--decks", nargs="+", required=True, help="the field")
    ap.add_argument("--hero", nargs="*", default=None,
                    help="only these decks play the field (default: full round robin)")
    ap.add_argument("--games", type=int, default=100, help="games per pairing")
    ap.add_argument("--policy", default="greedy", choices=["greedy", "mcts"])
    ap.add_argument("--iters", type=int, default=60)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    field = [os.path.abspath(p) for p in a.decks]
    heroes = [os.path.abspath(p) for p in a.hero] if a.hero else field
    allp = sorted(set(field) | set(heroes))
    tasks = [(h, f, a.seed + i) for h in heroes for f in field if h != f
             for i in range(a.games)]
    wins = {}
    t0 = time.time()
    with Pool(a.workers, initializer=_init,
              initargs=(a.db, allp, a.policy, a.iters)) as pool:
        for n, (h, f, w) in enumerate(pool.imap_unordered(_task, tasks, chunksize=4), 1):
            wins[(h, f)] = wins.get((h, f), 0) + w
            if n % max(1, len(tasks) // 20) == 0:
                el = time.time() - t0
                print(f"  {n}/{len(tasks)} games  {el:.0f}s  ETA {el/n*(len(tasks)-n):.0f}s",
                      file=sys.stderr)

    L = [f"policy={a.policy} iters={a.iters} games/pair={a.games}  ({time.time()-t0:.0f}s)", ""]
    w = max(len(label(p)) for p in allp)
    L.append(f"{'deck (row win% vs column)':<{w}}  mean  worst  " +
             " ".join(f"{i+1:>3}" for i in range(len(field))))
    rows = []
    for h in heroes:
        r = [100 * wins[(h, f)] / a.games if h != f else None for f in field]
        v = [x for x in r if x is not None]
        rows.append((sum(v) / len(v), min(v), h, r))
    for mean, worst, h, r in sorted(rows, reverse=True):
        L.append(f"{label(h):<{w}}  {mean:4.0f}%  {worst:4.0f}%  " +
                 " ".join("  -" if x is None else f"{x:3.0f}" for x in r))
    L.append("")
    L += [f"  {i+1:>2}: {label(f)}" for i, f in enumerate(field)]
    out = "\n".join(L)
    print(out)
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(out + "\n")


if __name__ == "__main__":
    main()
