#!/usr/bin/env python3
"""Engine benchmark: a fixed workload, timed, appended to reports/bench.csv.

    python3 tools/bench.py              # greedy + MCTS 40 + MCTS 150 (~2-3 min)
    python3 tools/bench.py --quick      # skip MCTS 150
    python3 tools/bench.py --profile    # also write a py-spy profile of the
                                        # MCTS 40 workload (needs py-spy)
    python3 tools/bench.py --note "phase 1 static index"

Workload (single process, so numbers are comparable between machines):
  greedy    the 210 ordered pairings of the meta fixture decks, greedy vs
            greedy; run --repeat times (default 3), best time kept
  mcts40    2 games, one MCTS seat at 40 iterations vs greedy
  mcts150   1 game, one MCTS seat at 150 iterations vs greedy

Each row of reports/bench.csv records the commit (with "+dirty" if the tree
has uncommitted changes under lorcana/), the Python implementation and version, the machine,
and the timings. The games are the same as in tools/golden_trace.py, so a
speedup that changes play shows up there, not here.
"""
import argparse
import csv
import datetime
import glob
import os
import platform
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CSV_PATH = os.path.join(ROOT, "reports", "bench.csv")
FIELDS = ["when", "commit", "python", "machine", "cpus", "greedy_games",
          "greedy_ms_per_game", "mcts40_s_per_game", "mcts150_s_per_game", "note"]

MCTS_GAMES = [  # (deck A, deck B, iterations, seed); MCTS plays seat 0
    ("amber-steel_aggro", "emerald-steel_evasive", 40, 1),
    ("emerald-ruby_actions", "amethyst-emerald_retro", 40, 2),
    ("amethyst-steel_midrange", "amber-sapphire_princesses", 150, 3),
]


def commit():
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                             capture_output=True, text=True).stdout.strip()
        # Only engine code affects timings, so only lorcana/ counts as dirty.
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "lorcana"],
                               cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return rev + ("+dirty" if dirty else "")
    except OSError:
        return "?"


def cpu_model():
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "?"


def load_meta(db):
    from lorcana.cards import parse_decklist
    paths = sorted(glob.glob(os.path.join(ROOT, "test", "decks", "meta", "*.txt")))
    return {os.path.basename(p)[len("set14meta_"):-4]: parse_decklist(p, db)[0]
            for p in paths}


def bench_greedy(decks, repeat):
    from lorcana.cli import make_policy, run_game
    names = sorted(decks)
    pairs = [(a, b) for a in names for b in names if a != b]
    best = None
    for _ in range(repeat):
        pol = make_policy("greedy", 0, 1)
        t = time.perf_counter()
        for k, (a, b) in enumerate(pairs):
            run_game(decks[a], decks[b], pol, pol, seed=1000 + k)
        dt = time.perf_counter() - t
        best = dt if best is None else min(best, dt)
    return len(pairs), 1000 * best / len(pairs)


def bench_mcts(decks, iters):
    from lorcana.cli import make_policy, run_game
    games = [g for g in MCTS_GAMES if g[2] == iters]
    t = time.perf_counter()
    for a, b, it, seed in games:
        run_game(decks[a], decks[b], make_policy("mcts", it, seed),
                 make_policy("greedy", 0, 2), seed=seed)
    return (time.perf_counter() - t) / len(games)


def profile(note):
    """Re-run the MCTS 40 workload under py-spy (separate process)."""
    out = os.path.join(ROOT, "reports", f"profile_{commit()}.speedscope.json")
    cmd = ["py-spy", "record", "--rate", "200", "--format", "speedscope",
           "-o", out, "--", sys.executable, os.path.abspath(__file__),
           "--only-mcts40", "--no-csv"]
    try:
        subprocess.run(cmd, check=True)
        print(f"profile: {out} (open at https://www.speedscope.app)")
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"profile skipped: {e} (pip install py-spy)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="skip MCTS 150")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--profile", action="store_true")
    ap.add_argument("--note", default="")
    ap.add_argument("--no-csv", action="store_true")
    ap.add_argument("--only-mcts40", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    os.chdir(ROOT)

    from lorcana.cards import CardDB
    db = CardDB(os.path.join(ROOT, "card_lists", "master_list-infinity.json"))
    decks = load_meta(db)
    if args.only_mcts40:
        bench_mcts(decks, 40)
        return

    row = {"when": datetime.datetime.now().isoformat(timespec="seconds"),
           "commit": commit(),
           "python": f"{platform.python_implementation()} {platform.python_version()}",
           "machine": f"{platform.system()} {platform.machine()} {cpu_model()}",
           "cpus": os.cpu_count(), "note": args.note}
    n, ms = bench_greedy(decks, args.repeat)
    row.update(greedy_games=n, greedy_ms_per_game=f"{ms:.2f}")
    print(f"greedy:  {ms:7.2f} ms/game   ({n} games, best of {args.repeat})", flush=True)
    s40 = bench_mcts(decks, 40)
    row["mcts40_s_per_game"] = f"{s40:.2f}"
    print(f"mcts40:  {s40:7.2f} s/game", flush=True)
    if not args.quick:
        s150 = bench_mcts(decks, 150)
        row["mcts150_s_per_game"] = f"{s150:.2f}"
        print(f"mcts150: {s150:7.2f} s/game", flush=True)
    if not args.no_csv:
        os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
        new = not os.path.exists(CSV_PATH)
        with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)
        print(f"appended to {os.path.relpath(CSV_PATH, ROOT)}")
    if args.profile:
        profile(args.note)


if __name__ == "__main__":
    main()
