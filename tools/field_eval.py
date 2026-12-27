#!/usr/bin/env python3
"""Play one or more decks against every deck in a field and report win rates.

Every test deck faces the SAME seeds against each opponent, with seats
alternating game by game, so two test decks are compared on paired games. Every
win rate is also split by who went first: "on the play" (the test deck took the
first turn) and "on the draw" (it went second).

Usage (from the repo root):
    python3 tools/field_eval.py --db card_lists/master_list-core.json \
        --decks my_decks/a.txt my_decks/b.txt \
        --field meta_decks/*.txt \
        --games 100 --policy greedy --workers 8 \
        --out reports/field.md --csv reports/field.csv

    --policy mcts --iters 150   for the slow, more trustworthy pass.
    --checkpoint FILE           appends each game; re-running resumes.
    --early-stop                play in rounds of 10 games per matchup and drop
                                decks that are confidently behind the leader
                                (lorcana/analysis/early_stop.py). A checkpoint
                                resumes in either mode.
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
from lorcana.analysis import early_stop as ES  # noqa: E402
from lorcana.analysis.gauntlet import _play, make_policy  # noqa: E402
from lorcana import pilot  # noqa: E402

_W = {}


def _init(db_path, deck_paths, field_paths):
    db = CardDB(db_path)
    _W["decks"] = [parse_decklist(p, db)[0] for p in deck_paths]
    _W["field"] = [parse_decklist(p, db)[0] for p in field_paths]


def _task(t):
    di, oi, seed, seat0, pol, iters = t
    polU = pilot.make_pilot(pol, iters, seed=seed * 2 + 1)   # the studied deck's seat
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


def pct(x):
    return "–" if x is None else f"{x:.1%}"


def wilson(w, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def _play_early_stop(a, tasks, game_no, done, ckf, eligible, t0):
    """Play the games in rounds of a.es_batch per matchup; after each round
    that is a look, drop decks confidently behind the leader. Games already in
    `done` (a checkpoint) are not replayed, and decisions use only completed
    rounds, so a resumed run makes the same decisions as an uninterrupted
    one. Returns the FieldStopper (its .dropped is the record)."""
    st = ES.FieldStopper(len(a.decks), a.games, a.target, a.robust_lambda,
                         alpha=a.es_alpha, batch=a.es_batch, min_n=a.es_min,
                         eligible=eligible)
    if st.looks:
        print(f"early stopping: rounds of {a.es_batch} games per matchup; looks "
              f"at {', '.join(map(str, st.looks))}; z = {st.z:.2f}", flush=True)
    else:
        print(f"early stopping: no look below {a.games} games per matchup "
              f"(the first is at {a.es_min}); every game is played", flush=True)
    by_deck_opp = {}
    for t in tasks:
        by_deck_opp.setdefault((t[0], t[1]), []).append(t)   # in game order
    played = 0
    with Pool(a.workers, initializer=_init,
              initargs=(a.db, a.decks, a.field)) as pool:
        for lo in range(0, a.games, a.es_batch):
            hi = min(a.games, lo + a.es_batch)
            todo = [t for t in tasks if t[0] in st.active
                    and lo <= game_no[t] < hi and _key(t) not in done]
            for t, won in pool.imap_unordered(_task, todo, chunksize=1):
                done[_key(t)] = won
                if ckf:
                    ckf.write(f"{_key(t)}\t{won}\n")
                    ckf.flush()
            played += len(todo)
            print(f"  games {lo}-{hi - 1}: {len(st.active)} deck(s) active, "
                  f"{len(todo)} played ({played} this run)  "
                  f"{time.time() - t0:.0f}s elapsed", flush=True)
            outs = {d: [[done[_key(t)] for t in by_deck_opp[(d, oi)][:hi]]
                        for oi in range(len(a.field))]
                    for d in st.active}
            for d in st.decide(hi, outs):
                nd, leader, diff, se = st.dropped[d]
                print(f"  dropped {label(a.decks[d])} after {nd} games/matchup: "
                      f"R - R_leader = {diff:+.3f} ± {se:.3f} vs "
                      f"{label(a.decks[leader])}", flush=True)
    return st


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
    ap.add_argument("--early-stop", action="store_true",
                    help="play in rounds and drop decks confidently behind the "
                         "leader on the robust score (off by default)")
    ap.add_argument("--es-batch", type=int, default=ES.BATCH,
                    help=f"games per matchup per round (default {ES.BATCH})")
    ap.add_argument("--es-alpha", type=float, default=ES.DROP_ALPHA,
                    help="chance of ever dropping the truly best deck "
                         f"(Bonferroni; default {ES.DROP_ALPHA})")
    ap.add_argument("--es-min", type=int, default=ES.DROP_MIN,
                    help=f"no drop before this many games per matchup "
                         f"(default {ES.DROP_MIN})")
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
    game_no = {}            # task -> its game index g (for early stopping)
    for di in range(len(a.decks)):
        for oi in range(len(a.field)):
            for g in range(a.games):
                t = (di, oi, a.seed + oi * 100003 + g, g % 2 == 0,
                     a.policy, a.iters)
                tasks.append(t)
                game_no[t] = g

    done = {}
    sig = json.dumps([a.db, [os.path.abspath(p) for p in a.decks],
                      [os.path.abspath(p) for p in a.field], a.policy,
                      a.iters, a.seed]
                     # only when set, so runs without a pilot keep their signature
                     + ([pilot.describe()] if pilot.active() else []))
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
          f"{'/' + str(a.iters) if a.policy == 'mcts' else ''}, workers={a.workers}"
          + (f"\nthe studied decks are played by a weaker pilot: {pilot.describe()}"
             if pilot.active() else ""),
          flush=True)
    t0 = time.time()
    stopper = None
    if a.early_stop:
        eligible = None
        if a.best_among:
            among = {os.path.abspath(p) for p in a.best_among}
            eligible = [d for d, p in enumerate(a.decks)
                        if os.path.abspath(p) in among]
        stopper = _play_early_stop(a, tasks, game_no, done, ckf, eligible, t0)
    else:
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

    # aggregate (a dropped deck only up to its drop point, even if a
    # checkpoint holds later games for it)
    dropped = stopper.dropped if stopper else {}
    res = {}
    seat = {}       # (deck, opponent, on the play?) -> (wins, games)
    for t in tasks:
        di, oi = t[0], t[1]
        if di in dropped and game_no[t] >= dropped[di][0]:
            continue
        w, m = res.get((di, oi), (0, 0))
        res[(di, oi)] = (w + done[_key(t)], m + 1)
        w, m = seat.get((di, oi, t[3]), (0, 0))
        seat[(di, oi, t[3])] = (w + done[_key(t)], m + 1)

    def seat_rate(di, oi, on_play):
        w, m = seat.get((di, oi, on_play), (0, 0))
        return w / m if m else None

    def seat_mean(di, on_play):
        xs = [x for x in (seat_rate(di, oi, on_play)
                          for oi in range(len(a.field))) if x is not None]
        return sum(xs) / len(xs) if xs else None

    opp = [label(p) for p in a.field]
    L = [f"# Field results ({a.policy}"
         f"{' ' + str(a.iters) + ' iters' if a.policy == 'mcts' else ''}, "
         f"{a.games} games per matchup, seats alternate"
         f"{'; early stopping' if stopper else ''})", "",
         "On the play = the deck went first; on the draw = it went second. Each is "
         "half of a matchup's games, so it is rougher than the win rate (at "
         f"{a.games} games per matchup, about ±{98 / math.sqrt(max(1, a.games / 2)):.0f} "
         "points for one matchup).", ""]
    if stopper:
        if stopper.looks:
            L.append(f"Early stopping: looks at {', '.join(map(str, stopper.looks))} "
                     f"games per matchup, z = {stopper.z:.2f} (alpha {a.es_alpha:g}, "
                     f"Bonferroni over {len(a.decks) - 1} deck(s) x "
                     f"{len(stopper.looks)} look(s)); {len(dropped)} deck(s) dropped.")
        else:
            L.append(f"Early stopping: no look below {a.games} games per matchup; "
                     f"every game was played.")
        L.append("")
    rows = []
    for di, dp in enumerate(a.decks):
        wr = [res[(di, oi)][0] / res[(di, oi)][1] for oi in range(len(a.field))]
        mean = sum(wr) / len(wr)
        worst = min(range(len(wr)), key=lambda i: wr[i])
        below = sum(1 for x in wr if x < a.target)
        L.append(f"## {label(dp)}")
        L.append(f"mean {mean:.1%} (on the play {pct(seat_mean(di, True))}, "
                 f"on the draw {pct(seat_mean(di, False))}) | worst {wr[worst]:.1%} vs {opp[worst]} | "
                 f"{below} matchup(s) below {a.target:.0%}")
        if di in dropped:
            nd, leader, diff, se = dropped[di]
            L.append(f"dropped after {nd} games/matchup: R - R_leader = "
                     f"{diff:+.3f} ± {se:.3f} vs {label(a.decks[leader])}")
        L.append("")
        L.append("| opponent | win rate | 95% CI | on the play | on the draw | n |")
        L.append("|---|---|---|---|---|---|")
        for oi in sorted(range(len(wr)), key=lambda i: wr[i]):
            w, m = res[(di, oi)]
            lo, hi = wilson(w, m)
            flag = " ⚠" if wr[oi] < a.target else ""
            L.append(f"| {opp[oi]} | {wr[oi]:.1%}{flag} | {lo:.0%}–{hi:.0%} | "
                     f"{pct(seat_rate(di, oi, True))} | "
                     f"{pct(seat_rate(di, oi, False))} | {m} |")
            rows.append([label(dp), opp[oi], w, m, f"{wr[oi]:.4f}",
                         *seat.get((di, oi, True), (0, 0)),
                         *seat.get((di, oi, False), (0, 0))]
                        + ([dropped[di][0] if di in dropped else ""]
                           if stopper else []))
        L.append("")
    def stats(di):
        wr = [res[(di, oi)][0] / res[(di, oi)][1] for oi in range(len(a.field))]
        mean = sum(wr) / len(wr)
        short = sum(max(0.0, a.target - x) for x in wr) / len(wr)
        return wr, mean, mean - a.robust_lambda * short

    ranked = sorted(range(len(a.decks)), key=lambda d: -stats(d)[2])
    L.append(f"## Summary (paired seeds; robust = mean - {a.robust_lambda:g} x "
             f"mean shortfall below {a.target:.0%})")
    L.append("| deck | robust | mean | on the play | on the draw | worst | below target |")
    L.append("|---|---|---|---|---|---|---|")
    for di in ranked:
        wr, mean, rob = stats(di)
        mark = f" (dropped at n={dropped[di][0]})" if di in dropped else ""
        L.append(f"| {label(a.decks[di])}{mark} | {rob:.3f} | {mean:.1%} | "
                 f"{pct(seat_mean(di, True))} | {pct(seat_mean(di, False))} | "
                 f"{min(wr):.1%} | "
                 f"{sum(1 for x in wr if x < a.target)} |")
    if a.best_out:
        allowed = ({os.path.abspath(p) for p in a.best_among}
                   if a.best_among else None)
        pick = next((d for d in ranked if (allowed is None
                     or os.path.abspath(a.decks[d]) in allowed)
                     and d not in dropped), None)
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
            cw.writerow(["deck", "opponent", "wins", "games", "win_rate",
                         "play_wins", "play_games", "draw_wins", "draw_games"]
                        + (["dropped_at"] if stopper else []))
            cw.writerows(rows)


if __name__ == "__main__":
    main()
