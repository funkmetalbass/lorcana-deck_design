"""Helpers several effect families use: a card's keep-value, the pile under a
permanent, moving a character to a location and picking the best one,
returning your own cards.
"""
from ..entries import entries_for
from ..dispatch import note_returned


def _card_value(g, p, c):
    """Rough keep-value of a card for dig choices: castable characters and
    expensive cards are worth more; prefer to ink what we can't use soon."""
    ink = g.players[p].ink_total
    v = c.cost
    if c.cost > ink + 2:
        v -= 3                  # far off the curve -> better as ink
    if c.is_character:
        v += 1
    return v


def _move_char_to(g, ch, loc, why=""):
    g.last_move_from = ch.location
    ch.location = loc.uid
    g.emit(f"schema: {ch.card.base_name} moves to {loc.card.base_name} (free)"
           + (f" {why}" if why else ""))
    abilities.on_move(g, ch, loc)


def _best_location(g, p, exclude=None, classification=None):
    locs = [l for l in g.my_locs(p) if l.uid != exclude
            and (classification is None
                 or classification in l.card.classifications)]
    if not locs:
        return None
    def k(l):
        fresh = bool(entries_for(l.card.name, "on_move_here")) and not any(
            isinstance(u, tuple) and len(u) == 3 and u[0] == "once"
            and u[2] == l.uid for u in (getattr(g, "use_counts", {}) or {}))
        return (fresh, g.loc_lore(l), g.eff_loc_willpower(l))
    return max(locs, key=k)


def _under_pile(obj):
    """The list of facedown cards under a permanent. Characters keep Boost
    cards in .boosted; items and locations use .under."""
    pile = getattr(obj, "boosted", None)
    if pile is None:
        pile = getattr(obj, "under", None)
    return pile


def _return_own(g, p, ch):
    g.chars.pop(ch.uid, None)
    g.players[p].hand.append(ch.card)
    g.players[p].discard.extend(list(ch.under) + list(ch.boosted))
    g.emit(f"schema: returns own {ch.card.base_name} to hand")
    note_returned(g, ch)


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
