"""The per-game gate for the Sets 1-8 hooks.

A game switches on only the hook keys (trigger, effect, condition and static
types) that cards in its decks can use, in Game._lg_active; _on(g, key) asks
whether a key is on. That keeps games without those cards as fast as before.
Cards put into a game by hand need register_names(g, names). With
LORCANA_CHECK_CACHE=1, _check_gate raises when a hook is skipped for a card
that is in the game.
"""
from ..checkmode import CheckFailure
from ..checkmode import ENABLED as _CHECK


_TRIG_IDX = None
_STYPE_IDX = None
_EMPTY = frozenset()


def _build_index():
    """Card names by trigger and by static effect type, from the merged
    registry. The hooks below run on hot paths (legal_actions, strength,
    every damage / draw / play), so they skip cards that can't match before
    asking schema.entries_for."""
    global _TRIG_IDX, _STYPE_IDX
    trig, stype = {}, {}
    for name, ents in S.registry().items():
        if not isinstance(ents, list):
            continue
        for e in ents:
            if not isinstance(e, dict) or not e.get("trigger"):
                continue
            trig.setdefault(e["trigger"], set()).add(name)
            if e["trigger"] == "static":
                t = (e.get("effect") or {}).get("type")
                stype.setdefault(t, set()).add(name)
    _TRIG_IDX = {k: frozenset(v) for k, v in trig.items()}
    _STYPE_IDX = {k: frozenset(v) for k, v in stype.items()}


_USES = None


def _collect(x, out):
    if isinstance(x, dict):
        t = x.get("type")
        if isinstance(t, str):
            out.add(t)
        tr = x.get("trigger")
        if isinstance(tr, str):
            out.add(tr)
        for v in x.values():
            _collect(v, out)
    elif isinstance(x, list):
        for v in x:
            _collect(v, out)


def active_keys(names):
    """Every trigger, effect type and condition type used by these cards'
    ability entries. A game's hooks for anything outside this set return
    their neutral value at once."""
    global _USES
    if _USES is None:
        _USES = {}
        for n, ents in S.registry().items():
            if isinstance(ents, list):
                out = set()
                _collect(ents, out)
                _USES[n] = out
    keys = set()
    for n in names:
        keys |= _USES.get(n, _EMPTY)
    return frozenset(keys)


def register_names(g, names):
    """Widen a game's active keys for cards put into play outside its decks
    (test scaffolding)."""
    g._lg_active = g._lg_active | active_keys(names)


def _on(g, key):
    act = g.__dict__.get("_lg_active")
    if act is None or key in act:
        return True
    if _CHECK:
        _check_gate(g, key)
    return False


def _game_card_names(g):
    """Every card name anywhere in the game: board (and cards under or
    boosted), hands, decks, discards and inkwells."""
    names = set()
    for objs in (g.chars.values(), g.locs.values(),
                 [i for q in g.items for i in g.items[q]]):
        for o in objs:
            names.add(o.card.name)
            names.update(c.name for c in getattr(o, "under", ()))
            names.update(c.name for c in getattr(o, "boosted", ()))
    for pl in g.players:
        for zone in (pl.hand, pl.deck, pl.discard, pl.ink_cards):
            names.update(c.name for c in zone)
    return names


def _check_gate(g, key):
    """Check mode (LORCANA_CHECK_CACHE=1): the gate just skipped `key`, so no
    card in the game may use it. Raises if one does -- usually a test that put
    a card into a game without legacy.register_names."""
    users = sorted(n for n in _game_card_names(g) if key in active_keys({n}))
    if users:
        raise CheckFailure(
            f"Sets 1-8 hook {key!r} was skipped by the per-game gate, but "
            f"{', '.join(users[:5])} {'is' if len(users) == 1 else 'are'} in "
            f"this game. Cards put into a game outside its decks need "
            f"legacy.register_names(g, names).")


def _names_with(trigger):
    if _TRIG_IDX is None:
        _build_index()
    return _TRIG_IDX.get(trigger, _EMPTY)


def _names_static(etype):
    if _STYPE_IDX is None:
        _build_index()
    return _STYPE_IDX.get(etype, _EMPTY)


def _E(name, trigger):
    """schema.entries_for, short-circuited for names with no such trigger."""
    if name not in _names_with(trigger):
        return ()
    return S.entries_for(name, trigger)


def _SE(name, etype):
    """The static entries of one effect type on a card: [(entry, eff)]."""
    if name not in _names_static(etype):
        return ()
    return [(e, e.get("effect", {})) for e in S.entries_for(name, "static")
            if e.get("effect", {}).get("type") == etype]


def _statics(g, objs, etype):
    """(src, entry, eff) for every static entry of type etype on objs."""
    if not _on(g, etype):
        return
    names = _names_static(etype)
    if not names:
        return
    for src in objs:
        if src.card.name not in names:
            continue
        for e in S.entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == etype:
                yield src, e, eff


def _all_perms(g, p):
    return list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p))


# Bound at the bottom: these modules import schema themselves.
from .. import schema as S  # noqa: E402
