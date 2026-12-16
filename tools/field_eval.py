#!/usr/bin/env python3
"""Play one or more decks against every deck in a field and report win rates.

Every test deck faces the SAME seeds against each opponent, with seats
alternating game by game, so two test decks are compared on paired games.

Usage (from the repo root):
    python3 tools/field_eval.py --db card_lists/master_list-core.json \
        --decks my_decks/a.txt my_decks/b.txt \
        --field meta_decks/*.txt \
        --games 100 --policy greedy --workers 8 \
        --out reports/field.md --csv reports/field.csv

    --policy mcts --iters 150   for the slow, more trustworthy pass.
    --checkpoint FILE           appends each game; re-running resumes.
"""
import argparse
import csv
import json
import math
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lorcana.cards import CardDB, parse_decklist  # noqa: E402
from lorcana.analysis.gauntlet import _play, make_policy  # noqa: E402

_W = {}


def _init(db_path, deck_paths, field_paths):
    db = CardDB(db_path)
    _W["decks"] = [parse_decklist(p, db)[0] for p in deck_paths]
    _W["field"] = [parse_decklist(p, db)[0] for p in field_paths]


def _task(t):
    di, oi, seed, seat0, pol, iters = t
    polU = make_policy(pol, iters, seed=seed * 2 + 1)
    polO = make_policy(pol, iters, seed=seed * 2 + 2)
    won = _play(_W["decks"][di], _W["field"][oi], polU, polO, seed, seat0)
    return t, won


def _key(t):
    return "|".join(str(x) for x in t)


def label(p):
    b = os.path.basename(p)
    for pre in ("set14meta_", "set14-meta_"):
        if b.startswith(pre):
            b = b[len(pre):]
    return b.rsplit(".", 1)[0]


def wilson(w, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="card_lists/master_list-core.json")
    ap.add_argument("--decks", nargs="+", required=True)
    ap.add_argument("--field", nargs="+", required=True)
    ap.add_argument("--games", type=int, default=100, help="games per matchup")
    ap.add_argument("--policy", default="greedy", choices=["greedy", "mcts", "random"])
    ap.add_argument("--iters", type=int, default=150)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--checkpoint", default=None)
    ap.add_argument("--out", default=None, help="markdown report path")
    ap.add_argument("--csv", default=None, help="per-matchup CSV path")
    ap.add_argument("--target", type=float, default=0.55,
                    help="flag matchups below this win rate (default 0.55)")
    ap.add_argument("--robust-lambda", type=float, default=1.0,
                    help="robust score = mean - L * mean shortfall below --target")
    ap.add_argument("--best-out", default=None,
                    help="copy the deck with the best robust score here")
    ap.add_argument("--best-among", nargs="*", default=None,
                    help="only these --decks may be picked by --best-out")
    a = ap.parse_args()

    # Legality / parse check up front, so a typo fails in seconds, not hours.
    db = CardDB(a.db)
    for p in a.decks + a.field:
        cards, errs, _ = parse_decklist(p, db)
        if errs:
            print(f"ERROR in {p}:", *errs, sep="\n  ")
            sys.exit(1)
        if len(cards) < 60:
            print(f"ERROR: {p} has {len(cards)} cards (<60)")
            sys.exit(1)

    tasks = []
    for di in range(len(a.decks)):
        for oi in range(len(a.field)):
            for g in range(a.games):
                tasks.append((di, oi, a.seed + oi * 100003 + g, g % 2 == 0,
                              a.policy, a.iters))

    done = {}
    sig = json.dumps([a.db, [os.path.abspath(p) for p in a.decks],
                      [os.path.abspath(p) for p in a.field], a.policy,
                      a.iters, a.seed])
    ckf = None
    if a.checkpoint:
        if os.path.exists(a.checkpoint):
            with open(a.checkpoint) as f:
                first = f.readline().strip()
                if first == sig:
                    for line in f:
                        k, v = line.rstrip("\n").rsplit("\t", 1)
                        done[k] = int(v)
                    print(f"resuming: {len(done)} games already in checkpoint")
                else:
                    print("checkpoint signature differs; starting fresh")
                    os.remove(a.checkpoint)
        new = not os.path.exists(a.checkpoint)
        ckf = open(a.checkpoint, "a")
        if new:
            ckf.write(sig + "\n")
            ckf.flush()

    todo = [t for t in tasks if _key(t) not in done]
    print(f"{len(a.decks)} deck(s) x {len(a.field)} opponents x {a.games} games "
          f"= {len(tasks)} games ({len(todo)} to play), policy={a.policy}"
          f"{'/' + str(a.iters) if a.policy == 'mcts' else ''}, workers={a.workers}",
          flush=True)
    t0 = time.time()
    n = 0
    step = max(1, len(todo) // 20)
    with Pool(a.workers, initializer=_init,
              initargs=(a.db, a.decks, a.field)) as pool:
        for t, won in pool.imap_unordered(_task, todo, chunksize=1):
            done[_key(t)] = won
            if ckf:
                ckf.write(f"{_key(t)}\t{won}\n")
                ckf.flush()
            n += 1
            if n % step == 0 or n == len(todo):
                el = time.time() - t0
                eta = el / n * (len(todo) - n)
                print(f"  {n}/{len(todo)}  {el:.0f}s elapsed  eta {eta:.0f}s",
                      flush=True)

    # aggregate
    res = {}
    for t in tasks:
        di, oi = t[0], t[1]
        w, m = res.get((di, oi), (0, 0))
        res[(di, oi)] = (w + done[_key(t)], m + 1)

    opp = [label(p) for p in a.field]
    L = [f"# Field results ({a.policy}"
         f"{' ' + str(a.iters) + ' iters' if a.policy == 'mcts' else ''}, "
         f"{a.games} games per matchup, seats alternate)", ""]
    rows = []
    for di, dp in enumerate(a.decks):
        wr = [res[(di, oi)][0] / res[(di, oi)][1] for oi in range(len(a.field))]
        mean = sum(wr) / len(wr)
        worst = min(range(len(wr)), key=lambda i: wr[i])
        below = sum(1 for x in wr if x < a.target)
        L.append(f"## {label(dp)}")
        L.append(f"mean {mean:.1%} | worst {wr[worst]:.1%} vs {opp[worst]} | "
                 f"{below} matchup(s) below {a.target:.0%}")
        L.append("")
        L.append("| opponent | win rate | 95% CI | n |")
        L.append("|---|---|---|---|")
        for oi in sorted(range(len(wr)), key=lambda i: wr[i]):
            w, m = res[(di, oi)]
            lo, hi = wilson(w, m)
            flag = " ⚠" if wr[oi] < a.target else ""
            L.append(f"| {opp[oi]} | {wr[oi]:.1%}{flag} | {lo:.0%}–{hi:.0%} | {m} |")
            rows.append([label(dp), opp[oi], w, m, f"{wr[oi]:.4f}"])
        L.append("")
    def stats(di):
        wr = [res[(di, oi)][0] / res[(di, oi)][1] for oi in range(len(a.field))]
        mean = sum(wr) / len(wr)
        short = sum(max(0.0, a.target - x) for x in wr) / len(wr)
        return wr, mean, mean - a.robust_lambda * short

    ranked = sorted(range(len(a.decks)), key=lambda d: -stats(d)[2])
    L.append(f"## Summary (paired seeds; robust = mean - {a.robust_lambda:g} x "
             f"mean shortfall below {a.target:.0%})")
    L.append("| deck | robust | mean | worst | below target |")
    L.append("|---|---|---|---|---|")
    for di in ranked:
        wr, mean, rob = stats(di)
        L.append(f"| {label(a.decks[di])} | {rob:.3f} | {mean:.1%} | {min(wr):.1%} | "
                 f"{sum(1 for x in wr if x < a.target)} |")
    if a.best_out:
        allowed = ({os.path.abspath(p) for p in a.best_among}
                   if a.best_among else None)
        pick = next((d for d in ranked if allowed is None
                     or os.path.abspath(a.decks[d]) in allowed), None)
        if pick is not None:
            import shutil
            shutil.copyfile(a.decks[pick], a.best_out)
            L.append("")
            L.append(f"Best (robust score): {label(a.decks[pick])} -> {a.best_out}")
    rep = "\n".join(L)
    print("\n" + rep)
    print(f"\n({time.time()-t0:.0f}s)")
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w") as f:
            f.write(rep + "\n")
    if a.csv:
        os.makedirs(os.path.dirname(os.path.abspath(a.csv)), exist_ok=True)
        with open(a.csv, "w", newline="") as f:
            cw = csv.writer(f)
            cw.writerow(["deck", "opponent", "wins", "games", "win_rate"])
            cw.writerows(rows)


if __name__ == "__main__":
    main()
