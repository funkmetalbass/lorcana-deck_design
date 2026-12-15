"""Card-list hygiene checks.

The engine keys abilities by exact card name. Anything that makes two names
for one card -- or two cards for one name -- silently drops abilities: the
deck resolves to the spelling with no schema entry and the gate reports the
card as unimplemented even though it is implemented.

Run against whichever card list your decks actually use.
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
import json, sys, collections, os

PATHS = [p for p in ("card_lists/master_list-infinity.json", "card_lists/master_list-core.json")
         if os.path.exists(p)]
AUTO = json.load(open("lorcana/abilities_auto.json"))
PASS, FAIL = 0, []


def check(name, cond, info=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} {info}")


def implemented(name):
    ents = AUTO.get(name)
    return bool(ents) and ents[0].get("impl") != "unimplemented"


for path in PATHS:
    db = json.load(open(path))
    groups = collections.defaultdict(list)
    for k in db:
        groups[k.lower()].append(k)
    dups = {k: v for k, v in groups.items() if len(v) > 1}

    check(f"{path}: no case-duplicate card names", not dups)
    for low, names in sorted(dups.items()):
        have = [n for n in names if implemented(n)]
        miss = [n for n in names if not implemented(n)]
        texts = {json.dumps(db[n].get("Description", "")) for n in names}
        tag = "SAME TEXT" if len(texts) == 1 else "DIFFERENT TEXT"
        print(f"   DUPLICATE ({tag}): {names}")
        if have and miss:
            print(f"      -> {have} has abilities, {miss} does NOT."
                  f" A deck naming the latter loses them silently.")


# a card the abilities file knows about but no card list does. The auto file
# covers the Infinity pool, so Core alone is checked only as part of the union.
ALL = set()
for path in PATHS:
    ALL |= set(json.load(open(path)))
orphans = [k for k in AUTO if k not in ALL]
check("every abilities entry names a real card", not orphans, orphans[:5])

print(f"PASS {PASS}  FAIL {len(FAIL)}")
for f in FAIL:
    print("  FAIL:", f)
raise SystemExit(1 if FAIL else 0)
