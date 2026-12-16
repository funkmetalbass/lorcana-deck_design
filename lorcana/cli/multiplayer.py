"""CLI commands for 3-4 player games: `pod` and `coconut` (Format Coconut)."""
import os
import sys

from .. import coconut
from ..analysis import pod
from ..card_coverage import enforce_coverage
from ..cards import CardDB, parse_decklist
from ..runner import make_policy


POD_SIZES = (3, 4)        # `pod`: plain multiplayer games, 3 or 4 decks


POD_LORE = 20


COCONUT_SIZE = 4          # `coconut`: Format Coconut, always 4 decks


COCONUT_LORE = 25


def load_pod(args, coconut_mode):
    """Parse --decks and apply the coverage gate. Returns (decks, names,
    coconuts).

    coconut_mode=False (`pod`): 'Coconut:' lines are ignored -- no Coconut
    effects, no Coconut deck rules. coconut_mode=True (`coconut`): every deck
    needs a 'Coconut:' line and must pass the Coconut deck rules (unless
    --allow-illegal), and each player gets their Coconut's effect."""
    db = CardDB(args.db)
    decks, names, cocos, problems, ignored = [], [], [], [], []
    for path in args.decks:
        cards, errs, _warn = parse_decklist(path, db)
        for e in errs:
            print(f"ERROR in {path}: {e}"); sys.exit(1)
        cname = coconut.read_coconut_header(path)
        coco = None
        if coconut_mode:
            coco, note = coconut.coconut_for_deck(path, db) if cname else (None, None)
            if cname and coco is None:
                print(f"ERROR in {path}: {note}"); sys.exit(1)
            if note:
                print(f"NOTE: {note}.")
            if coco is None:
                problems.append(f"{path}: no 'Coconut: <card>' line")
            else:
                for e in coconut.validate_coconut_deck(cards, coco):
                    problems.append(f"{path}: {e}")
                if not coco.get("hook"):
                    print(f"NOTE: {coco['name']}'s Coconut effect isn't implemented "
                          f"yet; {path} plays without it.")
        elif cname:
            ignored.append(path)
        decks.append(cards); cocos.append(coco)
        names.append(os.path.splitext(os.path.basename(path))[0])
    if ignored:
        print("NOTE: `pod` ignores 'Coconut:' lines (no Coconut effects or deck "
              "rules); use `coconut` for Format Coconut games:\n  "
              + "\n  ".join(ignored))
    if problems:
        print("\nCOCONUT LEGALITY:")
        for p in problems:
            print("  " + p)
        if not args.allow_illegal:
            print("\nRe-run with --allow-illegal to simulate anyway.")
            sys.exit(2)
        print("--allow-illegal set: continuing.\n")
    enforce_coverage([(f"SEAT DECK {i}", n, d) for i, (n, d) in
                      enumerate(zip(args.decks, decks))],
                     override=args.allow_unimplemented)
    return decks, names, (cocos if coconut_mode else None)


def _run_multiplayer(args, coconut_mode):
    n = len(args.decks)
    if coconut_mode and n != COCONUT_SIZE:
        print(f"coconut is a {COCONUT_SIZE}-player game: give exactly "
              f"{COCONUT_SIZE} decks (got {n})."); sys.exit(1)
    if not coconut_mode and n not in POD_SIZES:
        print(f"pod takes 3 or 4 decks (got {n}); use `sim` for 2-player games "
              f"and `coconut` for Format Coconut."); sys.exit(1)
    lore = COCONUT_LORE if coconut_mode else POD_LORE
    decks, names, cocos = load_pod(args, coconut_mode)
    pols = args.policies or ["greedy"] * n
    if len(pols) != n:
        print("--policies needs one entry per deck"); sys.exit(1)
    policies = [make_policy(p, args.iters, seed=10 + i) for i, p in enumerate(pols)]
    label = "Format Coconut" if coconut_mode else "Multiplayer"
    print(f"{label}: {n} players, first to {lore} lore")
    if args.watch:
        log = []
        g = pod.run_pod(decks, policies, seed=args.seed, coconuts=cocos,
                        lore_to_win=lore, log=log)
        print("\n".join(log))
        print(f"\nSeats: " + ", ".join(f"P{i}={nm}" for i, nm in enumerate(names)))
        print(f"Winner: P{pod.pod_winner(g)}  lore {[pl.lore for pl in g.players]}  "
              f"turns {g.turn}  left the game: {g.eliminated}")
        return
    def prog(done, total, secs):
        if done % max(1, total // 20) == 0 or done == total:
            print(f"  {done}/{total} games  {secs:.0f}s", file=sys.stderr)
    res = pod.simulate_pod(decks, names, policies, args.games, seed=args.seed,
                           coconuts=cocos, lore_to_win=lore,
                           rotate=not args.no_rotate, progress=prog)
    print(pod.format_report(res))


def cmd_pod(args):
    """Plain multiplayer: 3 or 4 decks, all vs all, first to 20 lore."""
    _run_multiplayer(args, coconut_mode=False)


def cmd_coconut(args):
    """Format Coconut: 4 decks with Coconuts, all vs all, first to 25 lore."""
    _run_multiplayer(args, coconut_mode=True)



def register(sub):
    for name, hlp, decks_help, coco in (
            ("pod", "plain multiplayer: 3 or 4 decks, first to 20 lore",
             "3 or 4 deck files ('Coconut:' lines are ignored)", False),
            ("coconut", "Format Coconut: 4 decks, first to 25 lore",
             "exactly 4 deck files, each with a 'Coconut: <card>' line", True)):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("--decks", nargs="+", required=True, help=decks_help)
        s.add_argument("--policies", nargs="+", default=None,
                       choices=["random", "greedy", "mcts"],
                       help="one per deck (default: greedy for all)")
        s.add_argument("--games", type=int, default=50,
                       help="seeds; each is played in every seating unless --no-rotate")
        s.add_argument("--no-rotate", action="store_true")
        s.add_argument("--iters", type=int, default=100)
        s.add_argument("--seed", type=int, default=0)
        s.add_argument("--watch", action="store_true", help="print one game's log")
        if coco:
            s.add_argument("--allow-illegal", action="store_true",
                           help="simulate decks that break the Coconut deck rules")
        s.add_argument("--allow-unimplemented", action="store_true")
        s.set_defaults(func=cmd_coconut if coco else cmd_pod)
