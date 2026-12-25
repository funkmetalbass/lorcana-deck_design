"""CLI command `deckbuild`: evolve a deck from a card pool (lorcana/analysis/deckbuild.py)."""
import os
import sys
import time

from ..analysis import deckbuild


def cmd_deckbuild(args):
    t0 = time.time()
    ink_pair = [i.strip() for i in args.inks.split(",")] if args.inks else None
    if ink_pair and len(ink_pair) > 2:
        print("ERROR: at most 2 ink colors"); sys.exit(1)
    workers = args.workers if args.workers is not None else (os.cpu_count() or 1)
    print(f"Evolving a {deckbuild.DECK_SIZE}-card deck from {args.pool}")
    print(f"  field: {', '.join(args.field)}")
    print(f"  {args.generations} generations x {args.pop} population, "
          f"{args.games} games/matchup on {workers} workers")
    deckbuild.evolve(
        args.db, args.pool, args.field, ink_pair,
        generations=args.generations, pop_size=args.pop, games=args.games,
        elite=args.elite, mut_rate=args.mut_rate, pol=args.fitness,
        iters=args.fit_iters, workers=workers, seed=args.seed,
        checkpoint=args.checkpoint, verify_games=args.verify_games,
        verify_iters=args.verify_iters, verify_top=args.verify_top,
        out_path=args.out, force=deckbuild.parse_force(args.force),
        min_songs=args.min_songs, min_one_drops=args.min_one_drops,
        seed_decks=args.seed_deck, robust_target=args.robust_target,
        robust_lambda=args.robust_lambda, max_uninkable=args.max_uninkable)
    print(f"\n(deckbuild took {time.time()-t0:.0f}s)")



def register(sub):
    s = sub.add_parser("deckbuild")
    s.add_argument("--pool", required=True,
                   help="card pool file (a decklist of any size, e.g. 100 cards)")
    s.add_argument("--field", nargs="+", required=True,
                   help="opponent decklists to optimize against")
    s.add_argument("--inks", default=None,
                   help="comma-separated ink pair, e.g. 'Ruby,Steel' (recommended)")
    s.add_argument("--generations", type=int, default=15)
    s.add_argument("--pop", type=int, default=24, help="population size")
    s.add_argument("--games", type=int, default=8,
                   help="games per deck per opponent during the GA search")
    s.add_argument("--elite", type=int, default=4)
    s.add_argument("--mut-rate", type=float, default=0.25)
    s.add_argument("--fitness", default="greedy", choices=["greedy", "mcts"],
                   help="search policy (greedy is ~1000x faster; default)")
    s.add_argument("--fit-iters", type=int, default=1,
                   help="MCTS iters if --fitness mcts")
    s.add_argument("--verify-games", type=int, default=40,
                   help="MCTS games per opponent for each finalist (default 40; "
                        "0 = skip the verification and keep the search's own "
                        "ranking)")
    s.add_argument("--verify-iters", type=int, default=100)
    s.add_argument("--verify-top", type=int, default=3)
    s.add_argument("--workers", type=int, default=None)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--checkpoint", default=None)
    s.add_argument("--out", default=None, help="write the champion decklist here")
    # deck constraints and search options (formerly tools/deckbuild_plus.py)
    s.add_argument("--force", action="append", default=[], metavar="NAME:N",
                   help="every deck holds at least N copies of NAME "
                        "(repeatable; default: nothing forced). "
                        "'A|B|C:N' = at least N copies of any one of them")
    s.add_argument("--min-songs", type=int, default=0,
                   help="floor on song copies (default 0 = none)")
    s.add_argument("--min-one-drops", type=int, default=0,
                   help="floor on 1-cost character/location/item copies "
                        "(default 0 = none)")
    s.add_argument("--max-uninkable", type=int, default=12,
                   help="ceiling on copies of uninkable cards (default 12 = "
                        "20%% of a deck; 60 = no cap). Forced copies always "
                        "count in full; beats a --min-songs floor if they clash")
    s.add_argument("--seed-deck", action="append", default=[], metavar="FILE",
                   help="decklist injected into generation 0, repaired to the "
                        "constraints, plus 2 light mutants if there is room "
                        "(repeatable)")
    s.add_argument("--robust-target", type=float, default=0.55,
                   help="target win rate for --robust-lambda (default 0.55)")
    s.add_argument("--robust-lambda", type=float, default=0.0,
                   help="fitness = mean - L x mean(max(0, target - win rate vs "
                        "each opponent)); pushes toward no losing matchup. "
                        "0 = plain mean over the field (default)")
    s.set_defaults(func=cmd_deckbuild)
