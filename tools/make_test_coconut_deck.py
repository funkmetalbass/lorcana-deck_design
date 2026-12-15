"""Generate a simple, legal Format Coconut test deck from fully implemented
cards only.

These are sparring partners for simulator testing, not designed decks: a
greedy pick of efficient implemented cards on a fixed curve. Every card in the
output is fully handled by the engine, so a pod of them passes the coverage
gate.

Usage:
  python3 tools/make_test_coconut_deck.py --coconut robin_hood --inks Emerald Amber \
      --seed 1 --out test/decks/coconut-sparring/test_robin_hood.txt
"""
import argparse, os, random, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lorcana.cards import CardDB
from lorcana.cli import card_sources
from lorcana import coconut

# target number of cards at each cost (7 = 7 or more)
CURVE = {1: 6, 2: 11, 3: 12, 4: 11, 5: 8, 6: 6, 7: 6}


def value(c):
    """Rough efficiency: what a card gives for its cost."""
    if c.is_character:
        v = 2.2 * c.lore + 0.6 * (c.strength or 0) + 0.6 * (c.willpower or 0)
        v += 1.5 * len(c.keywords) + (1.0 if c.residual or c.text.strip() else 0)
    elif c.is_action:
        v = 2.5 + c.cost * 0.8
    elif c.is_location:
        v = 1.5 + c.cost * 0.6
    else:
        v = 1.5 + c.cost * 0.5
    return v / max(1, c.cost) + (0.8 if c.inkable else 0)


def build(db, coco, inks, seed=0, size=60):
    rng = random.Random(seed)
    inks = set(inks) | {coco["ink"]}
    banned = set(coconut.rules()["banned"])
    pool = []
    for c in db.cards.values():
        if not c.ink_types or not c.ink_types <= inks or c.name in banned:
            continue
        if c.placeholder or not card_sources(c)[1]:
            continue
        pool.append(c)
    by_cost = {k: [] for k in CURVE}
    for c in pool:
        by_cost[min(7, max(1, c.cost))].append(c)
    deck = []
    sig = db.get(coco["name"])
    if sig is not None and card_sources(sig)[1]:
        deck += [sig] * coco["copy_limits"].get(sig.name, 1)
    taken = {c.name for c in deck}
    for k, want in CURVE.items():
        cands = sorted(by_cost[k], key=lambda c: -(value(c) + rng.random() * 0.6))
        have = sum(1 for c in deck if min(7, max(1, c.cost)) == k)
        for c in cands:
            if have >= want:
                break
            if c.name in taken:
                continue
            deck.append(c); taken.add(c.name); have += 1
    # top up to size with the best remaining cards at any cost
    rest = sorted((c for c in pool if c.name not in taken),
                  key=lambda c: -(value(c) + rng.random() * 0.6))
    for c in rest:
        if len(deck) >= size:
            break
        deck.append(c); taken.add(c.name)
    return deck


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="card_lists/master_list-infinity.json")
    ap.add_argument("--coconut", required=True)
    ap.add_argument("--inks", nargs="+", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    db = CardDB(a.db)
    coco = coconut.find_coconut(a.coconut)
    if coco is None:
        sys.exit(f"unknown Coconut {a.coconut}")
    deck = build(db, coco, a.inks, a.seed)
    errs = coconut.validate_coconut_deck(deck, coco)
    if errs:
        sys.exit("generated deck is illegal: " + "; ".join(errs))
    counts = {}
    for c in deck:
        counts[c.name] = counts.get(c.name, 0) + 1
    with open(a.out, "w") as f:
        f.write(f"# Auto-generated test deck (tools/make_test_coconut_deck.py "
                f"--coconut {coco['id']} --inks {' '.join(a.inks)} --seed {a.seed}).\n"
                f"# Fully implemented cards only; a sparring partner, not a designed deck.\n")
        f.write(f"Coconut: {coco['name']}\n")
        for name, k in sorted(counts.items(), key=lambda kv: (db.get(kv[0]).cost, kv[0])):
            f.write(f"{k} {name}\n")
    print(f"wrote {a.out}: {len(deck)} cards, inks "
          f"{sorted(set().union(*(c.ink_types for c in deck)))}")


if __name__ == "__main__":
    main()
