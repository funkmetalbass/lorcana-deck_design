"""Per-decision memo: derived values computed at most once while the game
state cannot change.

A *frozen window* is a stretch of code that only reads the game:
Game.legal_actions() and policies.greedy_policy() each run inside one
(`with frozen(g):`). Windows nest; the outermost one owns the memo, so the
greedy policy and the legal_actions() call it makes share one. Outside a
window `g._memo` is None and every @memoized function simply computes.

What may be memoized: a function of (g, obj) that reads the game state and
nothing else -- no RNG, no logging, no mutation -- and returns an immutable
value. Strength, Lore, keyword checks and the like.

Rules for code inside a window:
  * it must not change the game. A temporary change that is undone before
    the window reads on (the discard probe in legal_actions) must switch the
    memo off for its duration: `saved, g._memo = g._memo, None` ...
    `g._memo = saved`.
  * apply(), start(), begin_turn() and end_turn() are never called inside a
    window (they would change the state under the memo).

Entries are keyed by the object's uid and remember the object itself, so a
different object with the same uid (a hypothetical copy) is never served a
value computed for another.

Check mode (LORCANA_CHECK_CACHE=1): every memo hit is recomputed and
compared, and each outermost window fingerprints the game state on entry and
exit and raises CheckFailure if anything changed.
"""
import functools

from .checkmode import ENABLED as _CHECK, CheckFailure


def memoized(fn):
    """Cache fn(g, obj) for the current frozen window (see module doc)."""
    name = fn.__name__

    def wrapper(g, obj):
        memo = g._memo
        if memo is None:
            return fn(g, obj)
        key = (name, obj.uid)
        hit = memo.get(key)
        if hit is not None and hit[0] is obj:
            if _CHECK:
                fresh = fn(g, obj)
                if fresh != hit[1]:
                    raise CheckFailure(
                        f"memo for {name}({obj.card.name}) is stale: "
                        f"cached {hit[1]!r}, now {fresh!r}")
            return hit[1]
        value = fn(g, obj)
        memo[key] = (obj, value)
        return value

    return functools.update_wrapper(wrapper, fn)


class frozen:
    """`with frozen(g):` -- a read-only window with a memo (see module doc)."""
    __slots__ = ("g", "outer", "fp")

    def __init__(self, g):
        self.g = g

    def __enter__(self):
        g = self.g
        self.outer = g._memo is None
        if self.outer:
            g._memo = {}
            if _CHECK:
                self.fp = fingerprint(g)
        return g

    def __exit__(self, exc_type, exc, tb):
        if self.outer:
            g = self.g
            g._memo = None
            if _CHECK and exc_type is None and fingerprint(g) != self.fp:
                raise CheckFailure("the game state changed inside a frozen "
                                   "(read-only) window")
        return False


# Game attributes that are caches, not state.
_NOT_STATE = frozenset({"_memo", "_static_cache", "_own_cache", "log",
                        "_lg_active"})


def fingerprint(g):
    """A comparable snapshot of the whole game state (check mode only)."""
    return tuple((k, _fp(v, 0)) for k, v in sorted(vars(g).items())
                 if k not in _NOT_STATE) + (("log_len", len(g.log or ())),)


def _fp(v, depth):
    if depth > 12:
        return "..."
    t = type(v)
    if v is None or t in (int, float, str, bool, frozenset):
        return v
    if t.__name__ == "Card":
        return ("card", v.name)
    if t.__name__ == "Random":
        return ("rng", hash(v.getstate()))
    if isinstance(v, dict):
        return ("d", tuple((repr(k), _fp(x, depth + 1)) for k, x in v.items()))
    if isinstance(v, (list, tuple)):
        return ("l", tuple(_fp(x, depth + 1) for x in v))
    if isinstance(v, set):
        return ("s", tuple(sorted(repr(x) for x in v)))
    slots = getattr(t, "__slots__", None)
    if slots and not hasattr(v, "__dict__"):
        return (t.__name__,) + tuple(_fp(getattr(v, s, None), depth + 1)
                                     for s in slots)
    if hasattr(v, "__dict__"):
        return (t.__name__,) + tuple((k, _fp(x, depth + 1))
                                     for k, x in sorted(vars(v).items()))
    return repr(v)
