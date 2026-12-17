"""CLI commands that study a deck: `analyze` and `gauntlet`."""
import os
import sys
import time

from ..analysis import analyze, gauntlet
from ..card_coverage import enforce_coverage
from ..cards import parse_decklist
from ..runner import load


def cmd_analyze(args):
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    enforce_coverage([("DECK A", args.deck_a, deckA),
                      ("DECK B", args.deck_b, deckB)],
                     override=getattr(args, "allow_unimplemented", False))
    if args.study == "A":
        deckU, deckO, lu, lo = deckA, deckB, "Deck A", "Deck B"
    else:
        deckU, deckO, lu, lo = deckB, deckA, "Deck B", "Deck A"
    print(f"Analyzing {lu} ({args.a}) vs {lo} ({args.b}), "
          f"{args.games} games at {args.iters} iters... this can take a while.")
    t0 = time.time()
    R = analyze.analyze_deck(db, deckU, deckO, args.a, args.b,
                             args.games, args.iters, args.seed,
                             label_u=lu, label_o=lo)
    report = analyze.format_report(R)
    print(report)
    if getattr(args, "out", None):
        with open(args.out, "w") as f:
            f.write(report + "\n")
        print(f"\n(report written to {args.out})")
    if args.suggest:
        # gather flagged cut candidates: negative-delta or low-utilization cards
        cands = []
        for name in R["unique"]:
            gp = R["games_when_played"][name]
            gu = R["games_when_unseen"][name]
            if gp and gu:
                d = (100.0*R["wins_when_played"][name]/gp) - (100.0*R["wins_when_unseen"][name]/gu)
                if d <= -8:
                    cands.append((d, name))
        cands.sort()
        names = [n for _, n in cands][:5]
        if names:
            print(analyze.suggest_swaps(db, deckU, deckO, args.a, args.b,
                                        max(60, args.games // 2), args.iters,
                                        args.seed + 9999, names, label_u=lu))
        else:
            print("\n--suggest: no cards tripped the cut threshold to A/B test.")
    print(f"\n(analysis took {time.time()-t0:.0f}s)")


def cmd_gauntlet(args):
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    field_paths = args.field
    if not field_paths:
        print("ERROR: --field requires at least one opponent decklist path")
        sys.exit(1)
    field_labels = [os.path.splitext(os.path.basename(p))[0] for p in field_paths]

    # Coverage gate: deck A plus every field deck must be implemented, or the
    # win rates are measuring cards that don't do what they say.
    checks = [("DECK A", args.deck_a, deckA)]
    for fp, fl in zip(field_paths, field_labels):
        fdeck, ferr, fwarn = parse_decklist(fp, db)
        for e in ferr:
            print("ERROR:", e); sys.exit(1)
        checks.append((f"FIELD {fl}", fp, fdeck))
    enforce_coverage(checks, override=getattr(args, "allow_unimplemented", False))

    # Resolve candidate cuts
    uniqueA = []
    seen = set()
    for c in deckA:
        if c.name not in seen:
            seen.add(c.name); uniqueA.append(c.name)

    if args.candidates_file:
        with open(args.candidates_file) as f:
            wanted = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
        candidates = [n for n in wanted if n in seen]
        missing = [n for n in wanted if n not in seen]
        for m in missing:
            print(f"WARNING: candidate '{m}' is not in Deck A; skipping")
    elif args.candidates == "all":
        candidates = uniqueA
    else:  # auto: reuse analyze drag-flags against the first field deck
        print("Selecting candidates via a quick analysis pass (auto mode)...")
        deckO0, _, _ = parse_decklist_path(field_paths[0], db)
        R = analyze.analyze_deck(db, deckA, deckO0, args.a, args.b,
                                 max(20, args.games // 4), args.iters, args.seed,
                                 progress=None)
        cands = []
        for name in R["unique"]:
            gp = R["games_when_played"][name]; gu = R["games_when_unseen"][name]
            if gp and gu:
                d = (R["wins_when_played"][name] / gp) - (R["wins_when_unseen"][name] / gu)
                if d <= -0.08:
                    cands.append((d, name))
        cands.sort()
        candidates = [n for _, n in cands][:args.max_candidates]
        if not candidates:
            print("No drag candidates found in auto mode; use --candidates all "
                  "or --candidates-file.")
            return
        print(f"Auto-selected {len(candidates)} candidate cuts: {candidates}")

    t0 = time.time()
    workers = args.workers if args.workers is not None else (os.cpu_count() or 1)
    print(f"\nRunning gauntlet: {len(candidates)} candidate(s) + baseline x "
          f"{len(field_paths)} opponent(s) x {args.games} games "
          f"= {(len(candidates)+1)*len(field_paths)*args.games} games on {workers} workers.")
    # Partial results are written to --out (or --partial-out) on every progress
    # tick, so a stalled or killed run still leaves usable standings on disk.
    partial_path = args.partial_out or args.out
    R = gauntlet.run_gauntlet(
        args.db, args.deck_a, field_paths, candidates,
        games=args.games, iters=args.iters, a_pol=args.a, b_pol=args.b,
        workers=workers, seed0=args.seed, progress=args.progress_every,
        checkpoint=args.checkpoint, resume=not args.no_resume,
        partial_out=partial_path, field_labels=field_labels,
        early_stop=args.early_stop, batch=args.es_batch,
        drop_alpha=args.es_alpha, margin=args.es_margin)
    report = gauntlet.format_gauntlet(R, field_labels)
    print(report)
    if args.out:
        with open(args.out, "w") as f:
            f.write(report + "\n")
        print(f"\n(report written to {args.out})")
    print(f"\n(gauntlet took {time.time()-t0:.0f}s on {workers} workers)")


def parse_decklist_path(path, db):
    return parse_decklist(path, db)



def register(sub):
    s = sub.add_parser("analyze")
    s.add_argument("--allow-unimplemented", action="store_true",
                   help="run even if decks exceed the coverage gate "
                        "(results will be unreliable)")
    s.add_argument("--study", default="A", choices=["A", "B"],
                   help="which deck to study (default A)")
    s.add_argument("--games", type=int, default=200)
    s.add_argument("--a", default="mcts", choices=["random", "greedy", "mcts"],
                   help="policy for the studied deck")
    s.add_argument("--b", default="mcts", choices=["random", "greedy", "mcts"],
                   help="policy for the opposing deck")
    s.add_argument("--iters", type=int, default=150)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--suggest", action="store_true",
                   help="A/B test trimming each flagged cut candidate")
    s.add_argument("--out", default=None,
                   help="also write the report to this file")
    s.set_defaults(func=cmd_analyze)

    s = sub.add_parser("gauntlet")
    s.add_argument("--allow-unimplemented", action="store_true",
                   help="run even if decks exceed the coverage gate "
                        "(results will be unreliable)")
    s.add_argument("--field", nargs="+", required=True,
                   help="one or more opponent decklist paths (DeckB1 DeckB2 ...)")
    s.add_argument("--candidates", default="auto", choices=["auto", "all"],
                   help="auto = analyze drag-flags (default); all = every Deck A card")
    s.add_argument("--candidates-file", default=None,
                   help="file of card names to test as cuts (overrides --candidates)")
    s.add_argument("--max-candidates", type=int, default=5,
                   help="cap for auto mode (default 5)")
    s.add_argument("--games", type=int, default=100)
    s.add_argument("--iters", type=int, default=100)
    s.add_argument("--a", default="mcts", choices=["random", "greedy", "mcts"])
    s.add_argument("--b", default="mcts", choices=["random", "greedy", "mcts"])
    s.add_argument("--workers", type=int, default=None,
                   help="parallel worker processes (default: CPU count; 1 = serial)")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", default=None)
    s.add_argument("--checkpoint", default=None,
                   help="path to a resumable checkpoint file; if it exists and "
                        "matches this run, completed games are skipped")
    s.add_argument("--no-resume", action="store_true",
                   help="ignore an existing checkpoint and start fresh "
                        "(overwrites it)")
    s.add_argument("--progress-every", type=int, default=1,
                   help="update the counter and rewrite partial results every N "
                        "games (default 1 = every game)")
    s.add_argument("--partial-out", default=None,
                   help="where to write live partial results (default: --out path)")
    s.add_argument("--early-stop", action="store_true",
                   help="play in rounds and stop testing a cut once confident "
                        "that cutting it hurts on average (off by default)")
    s.add_argument("--es-margin", type=float, default=gauntlet.ES.MARGIN,
                   help="drop a cut when confident its mean delta is below this "
                        "(default 0 = cutting hurts)")
    s.add_argument("--es-alpha", type=float, default=gauntlet.ES.DROP_ALPHA,
                   help="chance of ever dropping a cut that doesn't hurt "
                        "(Bonferroni; default 0.05)")
    s.add_argument("--es-batch", type=int, default=gauntlet.ES.BATCH,
                   help="games per opponent per round (default 10)")
    s.set_defaults(func=cmd_gauntlet)
