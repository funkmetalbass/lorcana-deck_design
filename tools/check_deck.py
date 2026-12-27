#!/usr/bin/env python3
"""Check that decklists are Core-legal and meet copy requirements.

    python3 tools/check_deck.py --db card_lists/master_list-core.json \
        --require "Powerline - World's Greatest Rock Star:2" deck1.txt deck2.txt

"A|B|C:2" is an either/or floor: at least 2 copies of one of the names.

Fails (exit 1) if a deck has a card missing from --db, fewer than 60 cards,
more than 4 copies of a name, more than 2 inks, misses a --require floor, or holds
more than --max-uninkable copies of uninkable cards.
"""
import argparse
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lorcana.cards import CardDB, parse_decklist  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="card_lists/master_list-core.json")
    ap.add_argument("--require", action="append", default=[])
    ap.add_argument("--max-uninkable", type=int, default=None)
    ap.add_argument("decks", nargs="+")
    a = ap.parse_args()
    db = CardDB(a.db)
    req = {}
    for r in a.require:
        n, _, k = r.rpartition(":")
        req[n] = int(k)
    bad = 0
    for p in a.decks:
        cards, errs, _ = parse_decklist(p, db)
        cnt = Counter(c.name for c in cards)
        inks = set().union(*(c.ink_types for c in cards)) if cards else set()
        probs = list(errs)
        if len(cards) < 60:
            probs.append(f"{len(cards)} cards (<60)")
        probs += [f"{k}x {n} (>4)" for n, k in cnt.items() if k > 4]
        if len(inks) > 2:
            probs.append(f"{len(inks)} inks {sorted(inks)}")
        for n, k in req.items():
            have = max(cnt.get(x.strip(), 0) for x in n.split("|"))
            if have < k:
                probs.append(f"needs >= {k} {n.replace('|', ' OR ')}, has {have}")
        unink = sum(not c.inkable for c in cards)
        if a.max_uninkable is not None and unink > a.max_uninkable:
            probs.append(f"{unink} uninkable (> {a.max_uninkable})")
        status = "OK  " if not probs else "FAIL"
        print(f"{status} {p}: {len(cards)} cards, {unink} uninkable, {'/'.join(sorted(inks))}"
              + ("" if not probs else "\n      " + "\n      ".join(probs)))
        bad += bool(probs)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
