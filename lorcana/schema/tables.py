"""The effect and condition tables, and the decorators that fill them.

Every effect type maps to fn(g, p, ctx, eff) and every condition type to
fn(g, p, ctx) -> bool. Register with @effect("type") / @condition("type");
registering a type twice raises, so a later definition can never silently
replace an earlier one.
"""


_EFFECTS = {}       # effect type -> fn(g, p, ctx, eff)
_CONDITIONS = {}    # condition type -> fn(g, p, ctx) -> bool


def _register(table, kind, names, fn):
    for name in names:
        old = table.get(name)
        if old is not None and old is not fn:
            raise ValueError(f"schema {kind} {name!r} registered twice: "
                             f"{old.__module__}.{old.__qualname__} and "
                             f"{fn.__module__}.{fn.__qualname__}")
        table[name] = fn


def effect(*names):
    """Register the decorated function as the effect type(s) `names`."""
    def deco(fn):
        _register(_EFFECTS, "effect", names, fn)
        return fn
    return deco


def condition(*names):
    """Register the decorated function as the condition type(s) `names`."""
    def deco(fn):
        _register(_CONDITIONS, "condition", names, fn)
        return fn
    return deco
