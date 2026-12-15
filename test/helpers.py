"""Shared harness for the forced-scenario tests in test/.

Every test file starts the same way:

    import os as _os, sys as _sys      # (the bootstrap header: repo root on
    ...                                #  sys.path, cwd = repo root)
    from helpers import *
    db, C, FILLER = cards("core")      # or "infinity" for Sets 1-8 cards

then builds games with fresh(), drops cards in with put()/put_loc()/put_item(),
acts with play()/quest()/challenge()/activate(), records results with
check(name, cond, info), and ends with done(), which prints
"PASS n  FAIL m" and exits 1 if anything failed (so tools/run_tests.py and
pytest see failures).

Sets 1-8 hooks: a real game only switches on the Sets 1-8 hooks its decks can
use (Game._lg_active). Cards put into a game by hand are registered the same
way (put, put_loc, put_item, play), so tests run the code path a real game
would. fresh(all_hooks=True) switches every hook on instead (the Sets 1-8 tests
use this). LORCANA_CHECK_CACHE=1 raises if a hook is skipped for a card that is
in the game.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, "tools") not in sys.path:
    sys.path.append(os.path.join(ROOT, "tools"))

from lorcana.cards import CardDB, parse_decklist  # noqa: E402
from lorcana.engine import Game, CharInPlay, LocInPlay, ItemInPlay  # noqa: E402
from lorcana import legacy as _legacy  # noqa: E402

__all__ = [
    "cards", "raw_cards", "check", "done", "fail", "T",
    "fresh", "put", "put_loc", "put_item", "ink",
    "plays", "acts", "play", "activate", "quest", "challenge",
    "can_challenge", "can_quest", "mine", "alive", "register",
    "Game", "CharInPlay", "LocInPlay", "ItemInPlay", "CardDB", "parse_decklist",
]

DB_PATHS = {
    "core": os.path.join("card_lists", "master_list-core.json"),
    "infinity": os.path.join("card_lists", "master_list-infinity.json"),
}
_DBS = {}
_RAW = {}
_STATE = {"which": None, "db": None, "filler": None}


# ---------------------------------------------------------------------
# Card list
# ---------------------------------------------------------------------
def _path(which):
    return os.path.join(ROOT, DB_PATHS.get(which, which))


def cards(which="infinity"):
    """Choose this file's card list ("core", "infinity", or a path).
    Returns (db, C, FILLER): the CardDB, a C(name) lookup (None for a name
    that isn't in the list), and FILLER, 30 copies of Tod - Clever Fox (the default
    deck for fresh())."""
    if which not in _DBS:
        _DBS[which] = CardDB(_path(which))
    db = _DBS[which]
    _STATE.update(which=which, db=db,
                  filler=[_lookup(db, "Tod - Clever Fox")] * 30)
    return db, C, _STATE["filler"]


def raw_cards(which=None):
    """The card list's raw JSON (name -> printed fields), e.g. for "Set"."""
    which = which or _STATE["which"] or "infinity"
    if which not in _RAW:
        with open(_path(which), encoding="utf-8") as f:
            _RAW[which] = json.load(f)
    return _RAW[which]


def _lookup(db, name):
    c = db.get(name)
    assert c is not None, name
    return c


def C(name):
    """The Card called `name` in this file's card list, or None if it isn't
    in it (some tests use C() to ask whether a card exists)."""
    if _STATE["db"] is None:
        cards()
    return _STATE["db"].get(name)


def _card(name):
    """Like C(), but fails loudly: for put()/play(), where a missing card is
    always a typo."""
    if _STATE["db"] is None:
        cards()
    return _lookup(_STATE["db"], name)


# ---------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------
PASS = [0]          # a list so `from helpers import *` users share it
FAIL = []


def check(name, cond, info=""):
    """Record one check. `info` is shown only when it fails."""
    if cond:
        PASS[0] += 1
    else:
        FAIL.append(f"{name} {info}".rstrip())


def fail(msg):
    """Record a failure that isn't a check (e.g. a test that raised)."""
    FAIL.append(msg)


def done():
    """Print the summary and exit: 0 if every check passed, else 1."""
    print(f"PASS {PASS[0]}  FAIL {len(FAIL)}")
    for f in FAIL:
        print("  FAIL:", f)
    raise SystemExit(1 if FAIL else 0)


class T:
    """The Sets 1-8 tests' interface: t = T(); t.check(...); t.done()."""
    check = staticmethod(check)
    done = staticmethod(done)

    def set_covered(self, s):
        from list_unimplemented import is_covered
        db, raw = _STATE["db"], raw_cards()
        names = [n for n, r in raw.items() if r.get("Set") == str(s) and db.get(n)]
        missing = [n for n in names if not is_covered(db.get(n))]
        check(f"all Set {s} cards implemented", not missing, missing[:5])


# ---------------------------------------------------------------------
# Building positions
# ---------------------------------------------------------------------
def register(g, *names):
    """Switch on the Sets 1-8 hooks these cards use, as having them in a
    deck would (no-op when every hook is already on)."""
    if g.__dict__.get("_lg_active") is not None:
        _legacy.register_names(g, list(names))


def fresh(*decks, n=2, active=0, stack=True, all_hooks=False, turn=10,
          seed=1, **game_kw):
    """A game at turn 10 with nothing in play.

    decks      one decklist per player (default: n x FILLER)
    stack      give each player the first 20 cards of their deck as the deck
               and an empty hand (False: leave Game's own setup alone)
    all_hooks  switch every Sets 1-8 hook on, whatever is in the decks
    game_kw    passed to Game (coconuts=..., lore_to_win=...)
    """
    if not decks:
        if _STATE["filler"] is None:
            cards()
        decks = [_STATE["filler"]] * n
    g = Game(*decks, seed=seed, **game_kw)
    if all_hooks:
        g._lg_active = None
    g.turn = turn
    g.active = active
    if stack:
        for p, d in enumerate(decks):
            g.players[p].deck = list(d[:20])
            g.players[p].hand = []
    return g


def put(g, name, owner, exerted=False, turn=1, damage=0):
    """Put a character into play (no on-play effects)."""
    ch = CharInPlay(g.next_uid(), _card(name), owner, turn, exerted)
    ch.damage = damage
    g.chars[ch.uid] = ch
    register(g, name)
    return ch


def put_loc(g, name, owner):
    loc = LocInPlay(g.next_uid(), _card(name), owner)
    g.locs[loc.uid] = loc
    register(g, name)
    return loc


def put_item(g, name, owner, turn=1):
    it = ItemInPlay(g.next_uid(), _card(name), owner, turn)
    g.items[owner].append(it)
    register(g, name)
    return it


def ink(g, p, n, drops=0):
    """Give player p n ready ink (and `drops` ink drops)."""
    g.players[p].ink_total = n
    g.players[p].ink_well = n
    g.players[p].ink_drops = drops


# ---------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------
def acts(g, kind, *rest):
    """Legal actions of `kind` whose next fields equal `rest`."""
    return [a for a in g.legal_actions() if a[0] == kind
            and all(a[i + 1] == r for i, r in enumerate(rest))]


def plays(g, name):
    return [a for a in g.legal_actions() if a[0] == "play" and a[1] == name]


def play(g, name, p=0, pick=0):
    """Add `name` to player p's hand and play it (the pick-th play action)."""
    g.players[p].hand.append(_card(name))
    register(g, name)
    a = plays(g, name)
    assert a, f"{name} not playable: {g.legal_actions()}"
    g.apply(a[pick])


def activate(g, obj):
    """Use obj's first activated ability if legal; True if it was."""
    a = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == obj.uid]
    if a:
        g.apply(a[0])
    return bool(a)


def quest(g, ch):
    """Quest with ch if legal; True if it did."""
    a = [x for x in g.legal_actions() if x[0] == "quest" and x[1] == ch.uid]
    if a:
        g.apply(a[0])
    return bool(a)


def challenge(g, atk, dfn):
    """Challenge dfn with atk if legal; True if it did."""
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
    """Player p's characters with this base name."""
    return [c for c in g.my_chars(p) if c.card.base_name == base]


def alive(g, ch):
    return ch.uid in g.chars
