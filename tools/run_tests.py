#!/usr/bin/env python3
"""Run every test suite and regression check; exit 1 if anything fails.

    python3 tools/run_tests.py               # everything (~2-3 min on 2 cores)
    python3 tools/run_tests.py --quick       # skip the golden traces (~40 s)
    python3 tools/run_tests.py --check-mode  # also run the suites with LORCANA_CHECK_CACHE=1
    python3 tools/run_tests.py --only set1   # suites whose file name matches a regex
    python3 tools/run_tests.py --python python3.12

What runs:
  1. every test/test_*.py, in parallel, each in its own process (they are
     scripts with module-level state). A suite passes when it exits 0; each
     prints "PASS n  FAIL m".
  2. tools/golden_2p.py         72 seeded 2-player games replay identically
  3. tools/registry_snapshot.py which function runs each effect/condition,
                                how each card is implemented
  4. tools/golden_trace.py      859 games, every decision (skipped by --quick)

(Not `python -m test`: `test` is also the name of CPython's own test package.)
Run from anywhere.
"""
import argparse
import glob
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECKS = [
    ("golden_2p", ["tools/golden_2p.py"]),
    ("registry_snapshot", ["tools/registry_snapshot.py"]),
    ("golden_trace", ["tools/golden_trace.py"]),
]


def run(cmd, env_extra=None):
    env = dict(os.environ, **(env_extra or {}))
    t0 = time.time()
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr, time.time() - t0


def summary_of(out):
    m = re.findall(r"PASS (\d+)\s+FAIL (\d+)", out)
    return f"{m[-1][0]} passed, {m[-1][1]} failed" if m else ""


def last_line(out, pattern):
    hits = [ln.strip() for ln in out.splitlines() if re.search(pattern, ln)]
    return hits[-1] if hits else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="skip tools/golden_trace.py")
    ap.add_argument("--check-mode", action="store_true",
                    help="also run every suite with LORCANA_CHECK_CACHE=1")
    ap.add_argument("--only", default=None, help="regex on suite file names; skips the regression checks")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("-v", "--verbose", action="store_true", help="print every suite's output")
    args = ap.parse_args()

    suites = sorted(glob.glob(os.path.join(ROOT, "test", "test_*.py")))
    if args.only:
        suites = [s for s in suites if re.search(args.only, os.path.basename(s))]
    jobs = [(os.path.basename(s)[:-3], [args.python, s], None) for s in suites]
    if args.check_mode:
        jobs += [(os.path.basename(s)[:-3] + " [check mode]", [args.python, s],
                  {"LORCANA_CHECK_CACHE": "1"}) for s in suites]

    t0 = time.time()
    failed = []
    print(f"Running {len(jobs)} suite run(s) with {args.workers} workers ({args.python})")
    with ThreadPoolExecutor(args.workers) as pool:
        futs = [(name, pool.submit(run, cmd, env)) for name, cmd, env in jobs]
        for name, fut in futs:
            rc, out, secs = fut.result()
            ok = rc == 0
            print(f"  {'ok  ' if ok else 'FAIL'}  {name:34s} {secs:6.1f}s  {summary_of(out)}")
            if not ok:
                failed.append(name)
                print("\n".join("        " + ln for ln in out.strip().splitlines()[-15:]))
            elif args.verbose:
                print("\n".join("        " + ln for ln in out.strip().splitlines()))

    if not args.only:
        print("Regression checks")
        for name, script in CHECKS:
            if name == "golden_trace" and args.quick:
                print(f"  skip  {name} (--quick)")
                continue
            rc, out, secs = run([args.python] + script)
            ok = rc == 0
            line = last_line(out, r"identical|unchanged|DUPLICATE") or out.strip()[-200:]
            print(f"  {'ok  ' if ok else 'FAIL'}  {name:34s} {secs:6.1f}s  {line}")
            if not ok:
                failed.append(name)
                print("\n".join("        " + ln for ln in out.strip().splitlines()[-25:]))

    print(f"\n{'ALL PASSED' if not failed else 'FAILED: ' + ', '.join(failed)}"
          f"  ({time.time() - t0:.0f}s)")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
