"""Crash smoke for newly implemented cards: random two-ink decks drawn from
the given sets play greedy-vs-greedy (and a few MCTS) games. Any exception
is reported with the seed and decks so it can be replayed.

    python3 tools/smoke_sets.py --sets 1 --games 200
    python3 tools/smoke_sets.py --sets 1 2 3 --games 100 --mcts 4
"""
import argparse
import json
import os
import random
import sys
import traceback

sys.path.insert(0, os.getcwd())
from lorcana.cards import CardDB  # noqa: E402
from lorcana.cli import run_game, make_policy  # noqa: E402

INKS = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]


def build_deck(rng, pool, inks):
    cards = [c for c in pool
             if all(i in inks for i in str(c.ink_type).split(";") if i.strip())]
    if len(cards) < 15:
        return None
    picks = rng.sample(cards, min(15, len(cards)))
    deck = []
    while len(deck) < 60:
        for c in picks:
            deck.append(c)
            if len(deck) == 60:
                break
    return deck


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", nargs="+", required=True)
    ap.add_argument("--games", type=int, default=100)
    ap.add_argument("--mcts", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    path = "card_lists/master_list-infinity.json"
    db = CardDB(path)
    raw = json.load(open(path))
    pool = [db.get(n) for n, r in raw.items()
            if r.get("Set") in args.sets and db.get(n)]
    rng = random.Random(args.seed)
    bad = 0
    stuck = 0
    total = args.games + args.mcts
    for i in range(total):
        seed = args.seed * 100000 + i
        r = random.Random(seed)
        while True:
            a = build_deck(r, pool, r.sample(INKS, 2))
            b = build_deck(r, pool, r.sample(INKS, 2))
            if a and b:
                break
        kind = "mcts" if i >= args.games else "greedy"
        log = []
        try:
            g = run_game(a, b, make_policy(kind, 20, 1), make_policy(kind, 20, 2),
                     seed=seed, log=log)
            if g.winner is None:
                stuck += 1
            unk = [l for l in log if "schema: unknown" in l]
            if unk:
                bad += 1
                print(f"--- game {i} seed {seed}: {sorted(set(unk))[:5]}")
        except Exception:
            bad += 1
            print(f"--- game {i} seed {seed} ({kind}) crashed")
            print("A:", sorted({c.name for c in a}))
            print("B:", sorted({c.name for c in b}))
            traceback.print_exc()
            if bad >= 5:
                break
    print(f"smoke: {total} games, {bad} crashed, {stuck} hit the turn cap")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
