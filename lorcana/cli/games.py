"""CLI commands that play 2-player games: `sim`, `watch` and `play`."""
import random
import time

from .. import mcts
from ..card_coverage import enforce_coverage
from ..engine import Game
from ..policies import default_mulligan
from ..runner import fmt_action, load, make_policy, run_game, show_board


def cmd_sim(args):
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    enforce_coverage([("DECK A", args.deck_a, deckA),
                      ("DECK B", args.deck_b, deckB)],
                     override=getattr(args, "allow_unimplemented", False))
    polA = make_policy(args.a, args.iters, seed=1)
    polB = make_policy(args.b, args.iters, seed=2)
    wins = [0, 0]
    a_first = [0, 0]        # Deck A's wins on the play, on the draw
    lore_diff = 0
    turns = []
    t0 = time.time()
    for i in range(args.games):
        # alternate who goes first by swapping decks each game
        if i % 2 == 0:
            g = run_game(deckA, deckB, polA, polB, seed=args.seed + i)
            w = g.winner
            la, lb = g.players[0].lore, g.players[1].lore
        else:
            g = run_game(deckB, deckA, polB, polA, seed=args.seed + i)
            w = 1 - g.winner if g.winner is not None else None
            la, lb = g.players[1].lore, g.players[0].lore
        if w is not None:
            wins[w] += 1
            a_first[i % 2] += w == 0
        lore_diff += la - lb
        turns.append(g.turn)
    dt = time.time() - t0
    n = args.games
    print(f"\n{n} games in {dt:.1f}s ({dt/n:.2f}s/game)  |  Deck A policy: {args.a}, Deck B policy: {args.b}")
    print(f"Deck A wins: {wins[0]} ({100*wins[0]/n:.0f}%)   Deck B wins: {wins[1]} ({100*wins[1]/n:.0f}%)")
    on_play, on_draw = (n + 1) // 2, n // 2
    print(f"Deck A on the play (went first): {a_first[0]}/{on_play} "
          f"({100*a_first[0]/max(1, on_play):.0f}%)   "
          f"on the draw (went second): {a_first[1]}/{on_draw} "
          f"({100*a_first[1]/max(1, on_draw):.0f}%)")
    print(f"Avg lore diff (A-B): {lore_diff/n:+.1f}   Avg game length: {sum(turns)/n:.1f} half-turns")


def cmd_watch(args):
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    enforce_coverage([("DECK A", args.deck_a, deckA),
                      ("DECK B", args.deck_b, deckB)],
                     override=getattr(args, "allow_unimplemented", False))
    polA = make_policy(args.a, args.iters, seed=11)
    polB = make_policy(args.b, args.iters, seed=22)
    log = []
    g = run_game(deckA, deckB, polA, polB, seed=args.seed, log=log)
    print("\n".join(log))
    print(f"\nWINNER: {'Deck A' if g.winner == 0 else 'Deck B'}  "
          f"(lore {g.players[0].lore} - {g.players[1].lore}, {g.turn} half-turns)")


def cmd_play(args):
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    enforce_coverage([("DECK A", args.deck_a, deckA),
                      ("DECK B", args.deck_b, deckB)],
                     override=getattr(args, "allow_unimplemented", False))
    human = 0 if args.human.upper() == "A" else 1
    ai = 1 - human
    ai_pol = mcts.mcts_policy_factory(iterations=args.iters, seed=args.seed)
    g = Game(deckA, deckB, seed=args.seed, log=[])
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    rng = random.Random(args.seed)
    print("\nInteractive trainer. Commands: number = take action, 'hint' = MCTS advice,")
    print("'board' = redisplay, 'log' = recent events, 'quit' = exit.\n")
    while g.winner is None:
        if g.active == ai:
            a = ai_pol(g, rng)
            print(f"\n>>> AI: {fmt_action(g, a)}")
            g.apply(a)
            continue
        show_board(g, human)
        acts = g.legal_actions()
        print("\nYour options:")
        for i, a in enumerate(acts):
            print(f"  {i:2d}. {fmt_action(g, a)}")
        cmd = input("\n> ").strip().lower()
        if cmd == "quit":
            return
        if cmd == "board":
            continue
        if cmd == "log":
            print("\n".join(g.log[-25:])); continue
        if cmd == "hint":
            print(f"Thinking ({args.iters} iterations)...")
            _, ranked = mcts.search(g, iterations=args.iters, rng=rng, perspective=human)
            print("MCTS ranking (visits ~ confidence, value = est. win prob):")
            for a, vis, val in ranked[:8]:
                print(f"   {val:5.2f}  ({vis:4d} visits)  {fmt_action(g, a)}")
            continue
        try:
            g.apply(acts[int(cmd)])
        except (ValueError, IndexError):
            print("?")
    print(f"\nGAME OVER -- {'You win!' if g.winner == human else 'AI wins.'} "
          f"(lore {g.players[0].lore} - {g.players[1].lore})")



def register(sub):
    s = sub.add_parser("sim")
    s.add_argument("--allow-unimplemented", action="store_true",
                   help="run even if decks exceed the coverage gate "
                        "(results will be unreliable)")
    s.add_argument("--games", type=int, default=100)
    s.add_argument("--a", default="greedy", choices=["random", "greedy", "mcts"])
    s.add_argument("--b", default="greedy", choices=["random", "greedy", "mcts"])
    s.add_argument("--iters", type=int, default=150)
    s.add_argument("--seed", type=int, default=0)
    s.set_defaults(func=cmd_sim)

    s = sub.add_parser("watch")
    s.add_argument("--allow-unimplemented", action="store_true",
                   help="run even if decks exceed the coverage gate "
                        "(results will be unreliable)")
    s.add_argument("--a", default="greedy", choices=["random", "greedy", "mcts"])
    s.add_argument("--b", default="greedy", choices=["random", "greedy", "mcts"])
    s.add_argument("--iters", type=int, default=150)
    s.add_argument("--seed", type=int, default=1)
    s.set_defaults(func=cmd_watch)

    s = sub.add_parser("play")
    s.add_argument("--allow-unimplemented", action="store_true",
                   help="run even if decks exceed the coverage gate "
                        "(results will be unreliable)")
    s.add_argument("--human", default="A")
    s.add_argument("--iters", type=int, default=400)
    s.add_argument("--seed", type=int, default=None)
    s.set_defaults(func=cmd_play)
