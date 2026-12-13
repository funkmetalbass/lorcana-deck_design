"""Regenerate card_lists/unimplemented_cards.tsv.

A card counts as implemented by the same test `run.py coverage` uses: it is
hand-coded in abilities.py (HAND_IMPLEMENTED), has a schema-manual entry, has
a triggered schema-auto entry, or has no ability text left after printed
keywords are parsed out.

    python3 tools/list_unimplemented.py                       # rewrite the TSV
    python3 tools/list_unimplemented.py --db card_lists/master_list-core.json \
        --out /tmp/core_unimpl.tsv                            # core pool only
    python3 tools/list_unimplemented.py --decks meta_decks/*.txt --check
                                                              # exit 1 if any
                                                              # deck card is
                                                              # unimplemented
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lorcana.cards import CardDB, parse_decklist  # noqa: E402
from lorcana import abilities, schema  # noqa: E402

HEADER = ["Set", "Collector #", "Name", "Ink", "Type", "Unhandled text"]


def is_covered(card):
    if card.name in abilities.HAND_IMPLEMENTED:
        return True
    if card.name in schema.registry_manual_names():
        return True
    if schema.has_schema_entry(card.name) and any(
            e.get("trigger") for e in schema.registry().get(card.name, [])):
        return True
    return not card.residual


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="card_lists/master_list-infinity.json")
    ap.add_argument("--out", default="card_lists/unimplemented_cards.tsv")
    ap.add_argument("--decks", nargs="*", help="only report cards in these decklists")
    ap.add_argument("--check", action="store_true",
                    help="print and exit 1 if anything is unimplemented; write nothing")
    args = ap.parse_args()

    db = CardDB(args.db)
    raw = json.load(open(args.db))
    names = None
    if args.decks:
        names = set()
        for p in args.decks:
            cards, errs, _ = parse_decklist(p, db)
            for e in errs:
                print(f"{p}: {e}", file=sys.stderr)
            names |= {c.name for c in cards}

    rows = []
    for name, card in db.cards.items():
        if names is not None and name not in names:
            continue
        if is_covered(card):
            continue
        r = raw.get(name, {})
        rows.append([r.get("Set", ""), r.get("Collector Number", ""), name,
                     card.ink_type, card.card_type, card.residual])

    def _key(row):
        def num(x):
            try:
                return (0, int(x))
            except (TypeError, ValueError):
                return (1, str(x))
        return (num(row[0]), num(row[1]), row[2])
    rows.sort(key=_key)

    if args.check:
        for row in rows:
            print("\t".join(str(x) for x in row))
        print(f"{len(rows)} unimplemented", file=sys.stderr)
        sys.exit(1 if rows else 0)

    # plain tab-joined lines (no CSV quoting), matching the original file
    with open(args.out, "w") as f:
        for row in [HEADER] + rows:
            f.write("\t".join(str(x).replace("\t", " ") for x in row) + "\n")
    print(f"wrote {len(rows)} unimplemented cards to {args.out}")


if __name__ == "__main__":
    main()
