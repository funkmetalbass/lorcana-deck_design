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


# Static (continuous) effect types handled by the Sets 1-8 static hooks.
STATIC_TYPES = {"opponents_enter_exerted", "skip_draw", "challenge_ready_filtered", "opponents_need_lore",
                "shift_cost_reduction", "self_shift_discount_per",
                "global_cost_increase", "team_no_damage",
                "no_forced_discard_always", "opponents_cant_sing",
                "alt_exert_items", "alt_banish_item", "opponents_no_lore_gain", "location_unchallengeable_if",
                "free_play_named", "no_lore_loss", "no_forced_discard", "opposing_cant_challenge",
                "self_resist_per", "team_location_stat", "opposing_no_ready",
                "info_only", "discard_shift", "team_grant_trigger", "damage_lock",
                "others_cant_sing", "protect_other_locations",
                "items_unchoosable", "opposing_cant_quest", "opposing_aura_keyword",
                "challenge_protection", "extra_ink", "redirect_damage_to_self",
                "global_lose_keyword", "move_here_discount", "move_discount_all",
                "here_play_discount"}
