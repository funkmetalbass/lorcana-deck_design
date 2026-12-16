"""Regression tests for cut/backfill legality (the 5th-copy bug).
Run: python3 test/test_swap_legality.py
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import os, sys
from collections import Counter
sys.path.insert(0, _ROOT)

from lorcana.cards import CardDB, parse_decklist
from lorcana.analysis.analyze import apply_cut, pick_filler, MAX_COPIES
from lorcana.analysis.gauntlet import _apply_cut


db, C, FILLER = cards("infinity")
deck, _, _ = parse_decklist("sample:A", db)


def illegal(d):
    return {n: k for n, k in Counter(c.name for c in d).items() if k > MAX_COPIES}


# every card in the deck, cut one at a time, must never yield >4 copies
uniq = sorted({c.name for c in deck})
bad_analyze, bad_gauntlet, size_bad = [], [], []
for cut in uniq:
    t1, _ = apply_cut(deck, cut)
    if illegal(t1):
        bad_analyze.append((cut, illegal(t1)))
    if len(t1) != len(deck):
        size_bad.append((cut, len(t1)))
    t2 = _apply_cut(deck, cut)
    if illegal(t2):
        bad_gauntlet.append((cut, illegal(t2)))

check("analyze.apply_cut never makes a 5th copy", not bad_analyze)
check("gauntlet._apply_cut never makes a 5th copy", not bad_gauntlet)
check("cut preserves deck size when a filler exists", not size_bad)

# the filler is never the cut card
t, note = apply_cut(deck, "Winterspell")
check("filler is not the cut card", "Winterspell" not in note)

# filler prefers the card with the fewest copies
counts = Counter(c.name for c in deck)
filler, _ = pick_filler(deck, "Winterspell")
eligible = [n for n, k in counts.items() if n != "Winterspell" and k < MAX_COPIES]
if eligible and filler is not None:
    fewest = min(counts[n] for n in eligible)
    check("filler tops up a lowest-count card", counts[filler.name] == fewest)

# determinism: same inputs -> same filler
f1, _ = pick_filler(deck, "Winterspell")
f2, _ = pick_filler(deck, "Winterspell")
check("filler choice is deterministic", f1.name == f2.name)

# edge case: every other card already at 4 copies -> no filler, 59-card deck
seen, uniq_cards = set(), []
for c in deck:
    if c.name not in seen:
        seen.add(c.name); uniq_cards.append(c)
allfour = []
for c in uniq_cards[:15]:
    allfour.extend([c] * 4)
check("test fixture is a legal 60", len(allfour) == 60 and not illegal(allfour))
t, note = apply_cut(allfour, uniq_cards[0].name)
check("no-legal-filler yields 59 cards", len(t) == 59)
check("no-legal-filler is still legal", not illegal(t))
check("no-legal-filler is reported in the note", "no legal filler" in note)

# cutting a card not in the deck is a no-op
t, note = apply_cut(deck, "This Card Does Not Exist")
check("cutting an absent card is a no-op", len(t) == len(deck))

done()
