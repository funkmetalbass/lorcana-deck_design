#!/usr/bin/env python3
"""Compatibility wrapper: `run.py deckbuild` now has these options itself.

    python3 tools/deckbuild_plus.py [OPTIONS] -- [run.py global options] deckbuild ...

is the same as putting OPTIONS after `deckbuild` in a run.py command line:

  --force "NAME:N"     card floor (repeatable)
  --min-songs N        song-copy floor (default 0)
  --min-one-drops N    1-cost permanent floor (default 0)
  --seed-deck FILE     inject a decklist into generation 0 (repeatable)
  --robust-target T    fitness = mean - L * mean(max(0, T - wr_vs_each_opp))
  --robust-lambda L    (0 = plain mean)

e.g. these two are equivalent:

  python3 tools/deckbuild_plus.py --force "Powerline - World's Greatest Rock Star:2" \\
      --min-songs 8 --robust-lambda 1.0 -- --db DB deckbuild --pool P --field ...
  python3 run.py --db DB deckbuild --force "Powerline - World's Greatest Rock Star:2" \\
      --min-songs 8 --robust-lambda 1.0 --pool P --field ...

(Until Dec 16 this script patched lorcana/analysis/deckbuild.py at runtime;
`run.py deckbuild` then forced 4x Powerline and 4x Max Goof plus song and
one-drop quotas by default. Its defaults are now the same as this script's:
nothing forced, no quotas, plain-mean fitness.)
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lorcana import cli  # noqa: E402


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
    if "deckbuild" not in rest:
        sys.exit("deckbuild_plus: the command after `--` must be `deckbuild`")
    flags = []
    for f in a.force:
        flags += ["--force", f]
    flags += ["--min-songs", str(a.min_songs),
              "--min-one-drops", str(a.min_one_drops)]
    for p in a.seed_deck:
        flags += ["--seed-deck", p]
    flags += ["--robust-target", repr(a.robust_target),
              "--robust-lambda", repr(a.robust_lambda)]
    k = rest.index("deckbuild") + 1
    sys.argv = [os.path.join(ROOT, "run.py")] + rest[:k] + flags + rest[k:]
    cli.main()


if __name__ == "__main__":
    main()
