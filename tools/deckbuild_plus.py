#!/usr/bin/env python3
"""`run.py deckbuild` with the hard-coded settings made configurable.

lorcana/analysis/deckbuild.py hard-codes FORCE (4x Powerline - World's Greatest Rock
Star + 4x Max Goof - Chart Topper), MIN_SONGS=12 and MIN_ONE_DROPS=4, and it
scores a deck by its MEAN win rate over the field. This wrapper patches those
at runtime (no edit to the library) and adds:

  --force "NAME:N"     card floor (repeatable). Replaces the built-in FORCE.
  --min-songs N        song-copy floor (default 0)
  --min-one-drops N    1-cost permanent floor (default 0)
  --seed-deck FILE     inject a decklist into generation 0 (repeatable); it is
                       repaired, so forced floors and ink limits still apply
  --robust-target T    fitness = mean - L * mean(max(0, T - wr_vs_each_opp)).
  --robust-lambda L    Pushes the GA toward decks with no losing matchup,
                       instead of decks that farm the easy ones. 0 = plain mean.

Everything after `--` goes to run.py unchanged, e.g.

  python3 tools/deckbuild_plus.py \
      --force "Powerline - World's Greatest Rock Star:2" --min-songs 8 \
      --seed-deck seeds/x.txt --robust-target 0.55 --robust-lambda 1.0 \
      -- --db card_lists/master_list-core.json deckbuild --pool P --field ...
"""
import argparse
import os
import random
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lorcana.analysis import deckbuild as DB  # noqa: E402
from lorcana import cli  # noqa: E402

LINE = re.compile(r"^\s*(\d+)\s+(.+?)\s*$")


def read_deck(path):
    g = Counter()
    with open(path) as f:
        for raw in f:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            m = LINE.match(s)
            if m:
                g[m.group(2)] += int(m.group(1))
    return dict(g)


def main():
    if "--" not in sys.argv:
        print(__doc__)
        sys.exit(2)
    i = sys.argv.index("--")
    mine, rest = sys.argv[1:i], sys.argv[i + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="append", default=[])
    ap.add_argument("--min-songs", type=int, default=0)
    ap.add_argument("--min-one-drops", type=int, default=0)
    ap.add_argument("--seed-deck", action="append", default=[])
    ap.add_argument("--robust-target", type=float, default=0.55)
    ap.add_argument("--robust-lambda", type=float, default=0.0)
    a = ap.parse_args(mine)

    force = {}
    for f in a.force:
        name, _, n = f.rpartition(":")
        force[name.strip()] = int(n)
    DB.FORCE = force
    DB.MIN_SONGS = a.min_songs
    DB.MIN_ONE_DROPS = a.min_one_drops
    print(f"[deckbuild_plus] FORCE={force or 'none'} MIN_SONGS={a.min_songs} "
          f"MIN_ONE_DROPS={a.min_one_drops} robust: target={a.robust_target} "
          f"lambda={a.robust_lambda}", flush=True)

    # --- seed decks into generation 0 ------------------------------------
    seeds = [(p, read_deck(p)) for p in a.seed_deck]
    _orig_seeded = DB.seeded_genomes

    def seeded_genomes(pool, rng, n, ink_pair=None):
        names = {c.name for c in pool}
        out = []
        for p, g in seeds:
            miss = [k for k in g if k not in names]
            if miss:
                print(f"[deckbuild_plus] seed {os.path.basename(p)}: "
                      f"{len(miss)} card(s) not in pool, dropped: "
                      f"{', '.join(miss[:5])}")
            out.append(DB.repair(dict(g), pool, rng, ink_pair))
            # a couple of light mutants of each seed, so the seed's region of
            # deck-space is explored instead of a single point
            for _ in range(2):
                out.append(DB.mutate(dict(out[-1]), pool, rng, 0.15, ink_pair))
        out = out[:n]
        return out + _orig_seeded(pool, rng, n - len(out), ink_pair)

    DB.seeded_genomes = seeded_genomes

    # --- robust fitness ---------------------------------------------------
    if a.robust_lambda > 0:
        T, L = a.robust_target, a.robust_lambda

        def evaluate_population(genomes, db_path, field_paths, games, pol, iters,
                                workers, seed0, pool_obj=None, label=None):
            tasks = []
            for gid, g in enumerate(genomes):
                gser = tuple(sorted(g.items()))
                for oi in range(len(field_paths)):
                    for gi in range(games):
                        tasks.append((gid, gser, oi, seed0 + gi, gi % 2 == 0,
                                      pol, iters))
            # _fit_task returns (gid, won) and drops the opponent, so tag tasks
            wins = defaultdict(int)
            played = defaultdict(int)
            chunk = 1
            if pol == "greedy" and len(tasks) > (workers or 1) * 4:
                chunk = max(1, len(tasks) // ((workers or 1) * 4))
            _p = None
            if workers == 1:
                if "db" not in DB._W:
                    DB._init_fit(db_path, field_paths)
                it = (_tagged(t) for t in tasks)
            elif pool_obj is not None:
                it = pool_obj.imap_unordered(_tagged, tasks, chunksize=chunk)
            else:
                _p = Pool(workers, initializer=DB._init_fit,
                          initargs=(db_path, field_paths))
                it = _p.imap_unordered(_tagged, tasks, chunksize=chunk)
            done = 0
            for gid, oi, won in it:
                wins[(gid, oi)] += won
                played[(gid, oi)] += 1
                done += 1
                if label and done % max(1, len(tasks) // 50) == 0:
                    print(f"  [{label}] {done}/{len(tasks)} games", flush=True)
            if _p is not None:
                _p.close()
                _p.join()
            out = []
            nopp = len(field_paths)
            for gid in range(len(genomes)):
                wr = [wins[(gid, oi)] / played[(gid, oi)] if played[(gid, oi)] else 0
                      for oi in range(nopp)]
                mean = sum(wr) / nopp
                short = sum(max(0.0, T - w) for w in wr) / nopp
                out.append(mean - L * short)
            return out

        DB.evaluate_population = evaluate_population

    sys.argv = [os.path.join(ROOT, "run.py")] + rest
    cli.main()


def _tagged(t):
    gid, won = DB._fit_task(t)
    return gid, t[2], won


if __name__ == "__main__":
    main()
