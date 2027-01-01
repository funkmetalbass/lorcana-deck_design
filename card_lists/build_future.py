#!/usr/bin/env python3
"""master_list-core.json + leaked_set15.json -> master_list-core-future.json

Re-run after editing leaked_set15.json or rebuilding the Core list:
  python3 card_lists/build_future.py

leaked_set15.json uses the raw Lorcast card shape plus two optional fields:
  guessed  fields that could not be read off the leak. The card gets
           "_PLACEHOLDER": true (the engine's flag for invented stats) and a
           "_Guessed" list naming them.
  note     free text, not copied to the output.
"""
import json
import os

import card_fixes
import downloadcardlist as dl

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "master_list-core.json")
LEAKS = os.path.join(HERE, "leaked_set15.json")
OUT = os.path.join(HERE, "master_list-core-future.json")
FIELD = {"name": "Character Version", "cost": "Cost Ink", "inkwell": "InkwellIcononCard",
         "strength": "Strength", "willpower": "Willpower", "lore": "Lore Value",
         "rarity": "Rarity", "collector_number": "Collector Number",
         "text": "Description"}


def main():
    with open(CORE, encoding="utf-8") as f:
        master = json.load(f)
    with open(LEAKS, encoding="utf-8") as f:
        leaks = json.load(f)
    corrections = card_fixes.load_corrections(os.path.join(HERE, "card_corrections.json"))
    cards, log = card_fixes.fix_set(leaks, corrections, set())
    for line in log:
        print(line)
    known = {k.lower() for k in master}
    guessed = 0
    for card in cards:
        key = card_fixes.card_key(card)
        if key.lower() in known:
            print(f"   {key}: already in the Core list, leak skipped")
            continue
        out = dl.to_engine(card)
        if card.get("guessed"):
            guessed += 1
            out["_PLACEHOLDER"] = True
            out["_Guessed"] = [FIELD[g] for g in card["guessed"]]
        master[key] = out
    dl.write_json(OUT, master)
    print(f"{os.path.relpath(OUT)}: {len(master)} cards "
          f"({len(cards)} leaked, {guessed} with guessed fields)")


if __name__ == "__main__":
    main()
