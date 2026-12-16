"""Compatibility module for code that still says `legacy.X`.

The Sets 1-8 effects, conditions and engine hooks that used to live here are
in the lorcana.schema package now, beside the rest of the ability code (see
schema/__init__.py for the layout). Nothing in this repo imports this module
any more; it stays so outside scripts keep working:

  - any name is looked up in lorcana.schema;
  - four functions were renamed in the move, because schema already had a
    different function with the same name; the old names map to the new ones.
"""
from . import schema as _schema
from .schema.gate import _EMPTY  # noqa: F401  (legacy's _EMPTY was a frozenset)

RENAMED = {
    "alt_cost_available": "item_alt_cost_available",   # Scrooge, Belle
    "pay_alt_cost": "pay_item_alt_cost",
    "move_discount": "location_move_discount",          # RLS Legacy, Map of Treasure Planet
    "dispatch_discard": "dispatch_discard_watchers",    # "whenever you / an opponent discards"
}


def __getattr__(name):
    try:
        return getattr(_schema, RENAMED.get(name, name))
    except AttributeError:
        raise AttributeError(f"module 'lorcana.legacy' has no attribute {name!r}") from None
