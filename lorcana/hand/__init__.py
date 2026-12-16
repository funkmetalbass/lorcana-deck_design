"""Hand-coded card abilities (Python, not JSON), dispatched by card name.

The hooks in abilities.py (on_play, on_quest) run their generic code and, at
each numbered *stage*, the handlers registered for the card's name:

    for _h in _ON_PLAY[2].get(name, ()):
        if _h(g, p, card, obj, params, name) is STOP:
            return

A stage is a fixed point in the hook, between two pieces of generic code, so a
card's code runs exactly where it always did. A handler receives the hook's
arguments plus the values the hook computed before that stage (its signature
says which), and returns STOP where it ends the hook early.

Adding a card: write a handler in the module for its hook and register it
with @hand(hook, stage, card name, ...). Pick the stage by what must already
have happened (see the comments at each stage in abilities.py). Cards with a
handler count as hand-implemented: their auto-generated JSON entries are
ignored (abilities.HAND_IMPLEMENTED).

This package imports nothing from lorcana at import time; abilities.py
imports the handler modules at its bottom, which registers them.
"""


class _Stop:
    __slots__ = ()

    def __repr__(self):
        return "STOP"


STOP = _Stop()      # a handler's "the hook returns now"

HAND = {}           # hook -> {stage: {card name: [handler, ...]}}


def table(hook, stage):
    """The {card name: [handler, ...]} table of one hook stage."""
    return HAND.setdefault(hook, {}).setdefault(stage, {})


def hand(hook, stage, *names):
    """Register a handler for these card names at a hook stage. Handlers for
    one name and stage run in registration order."""
    def deco(fn):
        t = table(hook, stage)
        for n in names:
            t.setdefault(n, []).append(fn)
        return fn
    return deco


def registered_names():
    """Every card name with at least one handler."""
    return {n for stages in HAND.values() for t in stages.values() for n in t}
