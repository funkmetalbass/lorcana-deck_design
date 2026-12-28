#!/usr/bin/env python3
"""`run.py deckbuild` with the hard-coded constraints in lorcana/deckbuild.py
made configurable from the command line, plus seed decks.

lorcana/deckbuild.py hard-codes FORCE = {Powerline, Max Goof - Chart Topper}
and MIN_SONGS = 12 (left over from the songs builds). For any other archetype
those constraints warp the search, so this wrapper overrides them without
editing the library. Every argument it doesn't recognise is passed straight
through to run.py, so the usual deckbuild flags work unchanged.

    python3 tools/deckbuild_cfg.py \
        --force none --min-songs 0 --min-one-drops 4 \
        --seed-deck meta_decks/set14meta_emerald-steel_evasive.txt \
        -- --db card_lists/master_list-core.json \
           --deck-a POOL --deck-b POOL deckbuild --pool POOL --field ... --inks Emerald,Steel ...

--force takes "Card Name:N" (repeatable) or "none".
--seed-deck adds a known decklist to the initial population (repaired into the
pool's legality; ignored when resuming from a checkpoint, which already has its
population). The constraint values are part of deckbuild's checkpoint
signature, so a resume with different values is detected, not mixed.

repair() and the seed genomes run in the parent process; worker processes only
play games, so these module-level overrides are safe under fork or spawn.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lorcana import deckbuild                      # noqa: E402
from lorcana.cards import CardDB, parse_decklist   # noqa: E402
from lorcana.cli import main as cli_main           # noqa: E402


def _parse_force(items):
    if not items or items == ["none"]:
        return {}
    out = {}
    for it in items:
        name, _, n = it.rpartition(":")
        if not name or not n.isdigit():
            sys.exit(f"--force expects 'Card Name:N', got {it!r}")
        out[name] = int(n)
    return out


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--force", action="append", default=None)
    ap.add_argument("--min-songs", type=int, default=None)
    ap.add_argument("--min-one-drops", type=int, default=None)
    ap.add_argument("--seed-deck", action="append", default=[])
    ap.add_argument("--help-wrapper", action="store_true")
    mine, rest = ap.parse_known_args()
    if mine.help_wrapper:
        print(__doc__)
        return
    if rest and rest[0] == "--":
        rest = rest[1:]

    if mine.force is not None:
        deckbuild.FORCE.clear()
        deckbuild.FORCE.update(_parse_force(mine.force))
    if mine.min_songs is not None:
        deckbuild.MIN_SONGS = mine.min_songs
    if mine.min_one_drops is not None:
        deckbuild.MIN_ONE_DROPS = mine.min_one_drops
    print(f"[deckbuild_cfg] FORCE={deckbuild.FORCE or 'none'} "
          f"MIN_SONGS={deckbuild.MIN_SONGS} MIN_ONE_DROPS={deckbuild.MIN_ONE_DROPS} "
          f"seed decks={len(mine.seed_deck)}")

    if mine.seed_deck:
        db_path = "card_lists/master_list-infinity.json"
        if "--db" in rest:
            db_path = rest[rest.index("--db") + 1]
        db = CardDB(db_path)
        seeds = []
        for p in mine.seed_deck:
            cards, errs, _ = parse_decklist(p, db)
            if errs:
                sys.exit(f"seed deck {p}: {errs[:3]}")
            g = {}
            for c in cards:
                g[c.name] = min(deckbuild.MAX_COPIES, g.get(c.name, 0) + 1)
            seeds.append((p, g))
        orig = deckbuild.seeded_genomes

        def seeded_with_decks(pool, rng, n, ink_pair=None):
            names = {c.name for c in pool}
            fixed = []
            for p, g in seeds:
                missing = sorted(k for k in g if k not in names)
                if missing:
                    print(f"[deckbuild_cfg] seed {os.path.basename(p)}: "
                          f"{len(missing)} card(s) not in pool, repair will refill: "
                          f"{', '.join(missing[:5])}")
                fixed.append(deckbuild.repair(
                    {k: v for k, v in g.items() if k in names}, pool, rng, ink_pair))
            return fixed + orig(pool, rng, max(0, n - len(fixed)), ink_pair)

        deckbuild.seeded_genomes = seeded_with_decks

    sys.argv = [os.path.join(ROOT, "run.py")] + rest
    cli_main()


if __name__ == "__main__":
    main()
