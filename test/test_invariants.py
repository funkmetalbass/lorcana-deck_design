"""Standing invariant guards.

These do not test any particular card. They walk the *generated* ability data
and the effect registry looking for two bug shapes this codebase keeps
producing:

  1. An effect that assumes a permanent type. LocInPlay and ItemInPlay do not
     have the same attributes as CharInPlay -- notably LocInPlay has .damage
     but not .boosted -- so an effect written against a character raises when
     it is handed a location.

  2. A check enforced on one code path but not another. Activated abilities
     resolve through dispatch_activated, which historically bypassed the
     per-turn limit that _run applied, so a "once during your turn" ability
     could be used repeatedly.

Both are cheap to check exhaustively, and both were live bugs when written.
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import helpers as _h
import json
from lorcana.cards import CardDB, parse_decklist
from lorcana.engine import Game, CharInPlay, ItemInPlay, LocInPlay
from lorcana import schema

db, C, FILLER = cards("infinity")
RAW = json.load(open("card_lists/master_list-infinity.json"))
AUTO = json.load(open("lorcana/abilities_auto.json"))
deckA, _, _ = parse_decklist("sample:A", db)
deckB, _, _ = parse_decklist("sample:B", db)


def fresh():
    g = _h.fresh(deckA, deckB, stack=False)
    for p in (0, 1):
        g.players[p].ink_total = g.players[p].ink_ready = 20
    return g


def _first(pred):
    return next(k for k, v in RAW.items() if pred(v))


CHAR = _first(lambda v: v.get("CardType") == "Character")
ITEM = _first(lambda v: v.get("CardType") == "Item")
LOCN = _first(lambda v: v.get("CardType") == "Location")


# =====================================================================
# Guard 1: every effect tolerates every permanent type
# =====================================================================
def _contexts(g):
    """One ctx per permanent type, each populated the way a dispatcher
    would populate it."""
    ch = CharInPlay(g.next_uid(), db.get(CHAR), 0, 1, False)
    g.chars[ch.uid] = ch
    it = ItemInPlay(g.next_uid(), db.get(ITEM), 0, 1)
    g.items[0].append(it)
    lo = LocInPlay(g.next_uid(), db.get(LOCN), 0)
    g.locs[lo.uid] = lo
    # a body on the far side, so targeted effects have something to find
    opp = CharInPlay(g.next_uid(), db.get(CHAR), 1, 1, False)
    g.chars[opp.uid] = opp
    # ctx["char"] is only ever a CharInPlay: schema._obj_is_char guarantees
    # it, and test_schema_phase39 pins that. So the contexts below are the
    # ones a dispatcher can actually build.
    return [
        ("character", {"card": ch.card, "char": ch, "source": ch}),
        ("item", {"card": it.card, "char": None, "source": it}),
        ("location", {"card": lo.card, "char": None, "source": lo,
                      "loc": lo}),
    ]


# Effects whose parameters are card-specific enough that a bare call is
# meaningless. They still get called; they just get a plausible payload.
SAMPLE_ARGS = {
    "choose_one": {"options": [{"type": "draw", "amount": 1}]},
    "sequence": {"effects": [{"type": "draw", "amount": 1}]},
    "then_if_moved": {"then": {"type": "draw", "amount": 1}},
    "enter_exerted_for": {"then": {"type": "draw", "amount": 1}},
    "banish_own_then": {"then": {"type": "draw", "amount": 1}},
    "move_other_here": {"then": {"type": "draw", "amount": 1}},
    "conditional_discard": {"condition": None},
    "damage_conditional": {"amount": 1, "upgrade_if": None},
    "discard_to_bottom_for_lore": {"then": {"type": "gain_lore",
                                            "amount": 1}},
}

broken = []
for name in sorted(schema._EFFECTS):
    for label, ctx in _contexts(fresh()):
        eff = {"type": name, "amount": 1, "count": 1, "total": 3, "max": 3}
        eff.update(SAMPLE_ARGS.get(name, {}))
        try:
            schema.apply_effect(fresh(), 0, dict(ctx), eff)
        except Exception as e:                      # noqa: BLE001
            broken.append((name, label, type(e).__name__, str(e)[:70]))

check("no effect raises on any permanent type", not broken)
for b in broken:
    print("   EFFECT RAISED: %-32s ctx=%-18s %s: %s" % b)


# =====================================================================
# Guard 2: per-turn activation limits are actually enforced
# =====================================================================
def _limit(entry):
    return entry.get("uses_per_turn") or (1 if entry.get("once_per_turn")
                                          else 0)


limited = [(name, i, e)
           for name, ents in AUTO.items()
           for i, e in enumerate(ents)
           if isinstance(e, dict) and e.get("trigger") == "activated"
           and _limit(e)]

unenforced = []
for name, idx, entry in limited:
    lim = _limit(entry)
    g = fresh()
    card = db.get(name)
    if card is None:
        continue
    if card.is_character:
        obj = CharInPlay(g.next_uid(), card, 0, 1, False)
        obj.turn_played = 0                      # dry, so exert costs are legal
        g.chars[obj.uid] = obj
    elif card.is_item:
        obj = ItemInPlay(g.next_uid(), card, 0, 1)
        g.items[0].append(obj)
    else:
        obj = LocInPlay(g.next_uid(), card, 0)
        g.locs[obj.uid] = obj
    # give it something to point at
    victim = CharInPlay(g.next_uid(), db.get(CHAR), 1, 1, False)
    g.chars[victim.uid] = victim

    ents = schema.activated_entries(name)
    if idx >= len(ents):
        continue
    e = ents[idx]
    used = 0
    for _ in range(lim + 2):
        if not schema.can_activate(g, 0, obj, e):
            break
        schema.dispatch_activated(g, 0, obj, idx)
        used += 1
        obj.exerted = False        # re-ready, so only the LIMIT stops us
        g.players[0].ink_ready = 20
    if used > lim:
        unenforced.append((name, lim, used))

check("every limited activation stops at its limit", not unenforced)
for u in unenforced:
    print("   LIMIT NOT ENFORCED: %-38s limit=%d used=%d" % u)
if not limited:
    print("   NOTE: no activated entry currently carries a per-turn limit, "
          "so guard 2 had nothing to check")


# =====================================================================
# Guard 3: no effect reaches into a permanent's card pile directly
#
# CharInPlay keeps Boost cards in .boosted; ItemInPlay and LocInPlay use
# .under. An effect that writes obj.boosted directly raises on a location.
# schema._under_pile() picks the right list, so nothing should bypass it.
# =====================================================================
import glob
offenders = []
for path in sorted(glob.glob("lorcana/schema/**/*.py", recursive=True)):
    with open(path, encoding="utf-8") as f:
        src = f.read()
    for line_no, line in enumerate(src.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#") or "_under_pile" in stripped:
            continue
        if ".boosted.append" in stripped or ".boosted.extend" in stripped \
                or ".boosted.remove" in stripped:
            offenders.append((path, line_no, stripped[:80]))
check("no effect writes .boosted directly", not offenders)
for o in offenders:
    print("   DIRECT .boosted WRITE: %s:%d  %s" % o)


# =====================================================================
# Guard 4: a permanent's card only changes through Game.set_card()
#
# Caches of the board (which permanents have static abilities) key on the
# board versions. Assigning obj.card directly would leave them stale;
# set_card() swaps the card and bumps the version.
# =====================================================================
import re as _re
card_writes = []
for path in sorted(glob.glob("lorcana/**/*.py", recursive=True)):
    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            st = line.strip()
            if st.startswith("#") or not _re.search(r"\.card\s*=[^=]", st):
                continue
            if st in ("self.card = card", "obj.card = card"):
                continue          # constructors, and set_card itself
            card_writes.append((path, line_no, st[:80]))
check("a permanent's card changes only through Game.set_card", not card_writes)
for w in card_writes:
    print("   DIRECT .card WRITE: %s:%d  %s" % w)


# =====================================================================
# Guard 5: the hand-implemented card list stays consistent
#
# HAND_IMPLEMENTED = cards with a handler in lorcana/hand/ + HAND_ELSEWHERE.
# A card that gets a handler should leave HAND_ELSEWHERE, and every name must
# be a real card (a typo would silently implement nothing).
# =====================================================================
from lorcana import abilities as _abilities
from lorcana.hand import registered_names as _hand_names
_both = sorted(_abilities.HAND_ELSEWHERE & _hand_names())
check("no HAND_ELSEWHERE card also has a lorcana/hand handler", not _both, _both)
_unknown = sorted(n for n in _abilities.HAND_IMPLEMENTED if db.get(n) is None)
check("every hand-implemented name is a real card", not _unknown, _unknown)


# =====================================================================
# Guard 6: the rules never import the engine
#
# Layers: lorcana/state.py (the objects in play) <- the rules (abilities,
# schema, hand, memo; they call each other, since e.g. Strength depends on
# statics whose conditions read Strength) <- the engine (engine.py and the
# modules Game is built from). A rules module importing the engine would
# bring back the import cycle; they take the game as an argument instead.
# =====================================================================
import ast as _ast
_ENGINE = ("lorcana.engine", "lorcana.game")      # the engine layer
_RULES = (["lorcana/state.py", "lorcana/abilities.py", "lorcana/memo.py",
           "lorcana/checkmode.py", "lorcana/keywords.py", "lorcana/cards.py"]
          + sorted(glob.glob("lorcana/schema/**/*.py", recursive=True))
          + sorted(glob.glob("lorcana/hand/**/*.py", recursive=True))
          + sorted(glob.glob("lorcana/rules/**/*.py", recursive=True)))
_bad = []
for _path in _RULES:
    _pkg = _path[:-3].replace("/", ".").split(".")
    if _pkg[-1] == "__init__":
        _pkg = _pkg[:-1]
    else:
        _pkg = _pkg[:-1]                           # the module's package
    with open(_path, encoding="utf-8") as _f:
        _tree = _ast.parse(_f.read())
    for _n in _ast.walk(_tree):
        _full = []
        if isinstance(_n, _ast.ImportFrom):
            _base = _pkg[:len(_pkg) - (_n.level - 1)] if _n.level else []
            _mod = ".".join(_base + ((_n.module or "").split(".") if _n.module else []))
            _full.append(_mod)
            _full += [f"{_mod}.{a.name}" for a in _n.names]   # submodules
        elif isinstance(_n, _ast.Import):
            _full += [a.name for a in _n.names]
        for _m in _full:
            if any(_m == e or _m.startswith(e + ".") for e in _ENGINE):
                _bad.append(f"{_path}:{_n.lineno} imports {_m}")
                break
check("no rules module imports the engine", not _bad, _bad)

done()
