"""Shared scaffolding for the Sets 1-8 forced-scenario tests
(test_set1.py ... test_set8.py). Same style as test_set9.py: build a bare
Game, drop permanents straight into play, fire one action, check the board.
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
import json
import os
import sys

from lorcana.cards import CardDB
from lorcana.engine import Game, CharInPlay, LocInPlay, ItemInPlay

sys.path.insert(0, os.path.join(_ROOT, "tools"))
from list_unimplemented import is_covered  # noqa: E402

DBPATH = "card_lists/master_list-infinity.json"
db = CardDB(DBPATH)
raw = json.load(open(DBPATH))


def C(n):
    c = db.get(n)
    assert c is not None, n
    return c


FILLER = [C("Tod - Clever Fox")] * 30


class T:
    def __init__(self):
        self.passed = 0
        self.fail = []

    def check(self, name, cond, info=""):
        if cond:
            self.passed += 1
        else:
            self.fail.append(f"{name} {info}")

    def done(self):
        print(f"PASS {self.passed}  FAIL {len(self.fail)}")
        for f in self.fail:
            print("  FAIL:", f)
        raise SystemExit(1 if self.fail else 0)

    def set_covered(self, s):
        names = [n for n, r in raw.items() if r.get("Set") == str(s) and db.get(n)]
        missing = [n for n in names if not is_covered(db.get(n))]
        self.check(f"all Set {s} cards implemented", not missing, missing[:5])


def fresh(active=0):
    g = Game(FILLER, FILLER, seed=1)
    g._lg_active = None      # every Sets 1-8 hook on (cards are put, not dealt)
    g.turn = 10
    g.active = active
    for p in (0, 1):
        g.players[p].deck = list(FILLER[:20])
        g.players[p].hand = []
    return g


def put(g, name, owner, exerted=False, turn=1, damage=0):
    ch = CharInPlay(g.next_uid(), C(name), owner, turn, exerted)
    ch.damage = damage
    g.chars[ch.uid] = ch
    return ch


def put_loc(g, name, owner):
    l = LocInPlay(g.next_uid(), C(name), owner)
    g.locs[l.uid] = l
    return l


def put_item(g, name, owner):
    it = ItemInPlay(g.next_uid(), C(name), owner, 1)
    g.items[owner].append(it)
    return it


def ink(g, p, n, drops=0):
    g.players[p].ink_total = n
    g.players[p].ink_well = n
    g.players[p].ink_drops = drops


def acts(g, kind, *rest):
    return [a for a in g.legal_actions() if a[0] == kind
            and all(a[i + 1] == r for i, r in enumerate(rest))]


def play(g, name, p=0, pick=0):
    g.players[p].hand.append(C(name))
    a = acts(g, "play", name)
    assert a, f"{name} not playable"
    g.apply(a[pick])


def activate(g, obj):
    a = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == obj.uid]
    if a:
        g.apply(a[0])
    return bool(a)


def quest(g, ch):
    a = [x for x in g.legal_actions() if x[0] == "quest" and x[1] == ch.uid]
    if a:
        g.apply(a[0])
    return bool(a)


def challenge(g, atk, dfn):
    a = [x for x in g.legal_actions()
         if x[0] == "challenge" and x[1] == atk.uid and x[3] == dfn.uid]
    if a:
        g.apply(a[0])
    return bool(a)


def can_challenge(g, atk, dfn):
    return any(x[0] == "challenge" and x[1] == atk.uid and x[3] == dfn.uid
               for x in g.legal_actions())


def can_quest(g, ch):
    return any(x[0] == "quest" and x[1] == ch.uid for x in g.legal_actions())


def mine(g, base, p=0):
    return [c for c in g.my_chars(p) if c.card.base_name == base]


def alive(g, ch):
    return ch.uid in g.chars
