"""Ability pieces added for the Sets 1-8 (Infinity) card pool.

Same contract as schema.py: effects take (g, p, ctx, eff), conditions take
(g, p, ctx, cond), and both are registered into schema's tables when this
module is imported (schema.py imports it at the bottom). The hook functions
near the end are called from engine.py / abilities.py / schema.py at the
points named in their docstrings; each one returns a neutral value when no
card in play uses it, so games without these cards play out unchanged.

Heuristic choices follow the rest of the engine: "chosen opposing" goes
through abilities._best_opp_char (Ward, on-chosen triggers), "chosen
character of yours" picks your best fit.
"""
from . import schema as S
from . import abilities as A
from .checkmode import ENABLED as _CHECK, CheckFailure
# @@legacy-moved@@
from .schema.effects.named import (  # noqa: F401,E402  (moved to schema/effects/named.py)
    _beyond_the_horizon, _desperate_plan, _kakamora_chief, _maurice,
    _we_know_the_way
)
from .schema.effects.flow import (  # noqa: F401,E402  (moved to schema/effects/flow.py)
    _if, _noop, _per_singer, _repeat, _rfd_then_if, _set_turn_flag
)
from .schema.effects.stats import (  # noqa: F401,E402  (moved to schema/effects/stats.py)
    _buff_banish_eot, _buff_here, _buff_own_bonus_if, _buff_per_damage,
    _buff_per_hand, _buff_per_other_chars, _buff_yours_filtered,
    _debuff_by_source_lore, _debuff_count, _debuff_grant, _debuff_multi,
    _debuff_per_named_items, _grant_activation, _loc_challenge_buff,
    _lose_keyword, _no_sing_all, _others_no_quest, _protect_all_own,
    _protect_chosen_own, _protect_source, _pump_by_chosen_strength,
    _stat_all, _stealth_mode, _tax_or_debuff
)
from .schema.effects.play import (  # noqa: F401,E402  (moved to schema/effects/play.py)
    _cost_reduce_per, _each_play_char_free, _play_from_inkwell,
    _play_item_free_hand_or_discard, _play_same_name_as_self,
    _play_self_from_discard_exerted, _replay_sung_song
)
from .schema.effects.zones import (  # noqa: F401,E402  (moved to schema/effects/zones.py)
    _bounce_discard_random, _bounce_play_cheaper, _bounce_self, _mim_bounce,
    _move_here_to_other, _move_n_to_location, _move_one_each_draw,
    _move_self_to_played, _opp_return_one, _return_all_exerted,
    _return_all_named, _return_all_opposing, _return_banished_char_to_hand,
    _return_banished_discard_random, _return_item_by_strength,
    _return_own_item_then
)
from .schema.effects.inkwell import (  # noqa: F401,E402  (moved to schema/effects/inkwell.py)
    CHAR_F, _action_to_inkwell, _banished_char_to_inkwell,
    _banished_item_to_inkwell, _banished_loc_to_inkwell,
    _discard_all_to_inkwell, _discard_char_to_inkwell, _each_ink_char,
    _extra_ink_turn, _ink_geyser, _ink_hand, _look2_ink_one_top, _mufasa_ink,
    _opponents_ink_top
)
from .schema.effects.lore import (  # noqa: F401,E402  (moved to schema/effects/lore.py)
    _drain_gain, _drain_if_ahead, _gain_lore_best_char,
    _gain_lore_by_attacker_strength, _gain_lore_count, _gain_lore_item_cost,
    _gain_lore_loc, _gain_lore_opp_damage, _gain_lore_opp_lore,
    _gain_lore_tiers, _lore_from_other_then_return, _lore_then_banish
)
from .schema.effects.ready_exert import (  # noqa: F401,E402  (moved to schema/effects/ready_exert.py)
    _exert_discard_lock, _exert_item_no_ready, _exert_item_then,
    _exert_or_banish_if, _exert_own_deal_strength, _exert_own_then,
    _exert_same_name, _exert_self, _exert_triggering_then,
    _lock_ready_while_source, _no_ready_multi, _opp_exert_one_no_ready,
    _ready_all_damage, _ready_at_location_lore, _ready_heal_other,
    _ready_here_others, _ready_self_locked, _ready_source_item,
    _ready_then_if, _ready_triggering, _ready_yours_filtered
)
from .schema.effects.damage import (  # noqa: F401,E402  (moved to schema/effects/damage.py)
    _banish_item_owner_lore, _banish_items_draw, _banish_loc_or_item,
    _banish_opposing_items, _banish_opposing_locations,
    _banish_own_items_then, _banish_source_loc_then, _banish_source_then,
    _damage_all_chars, _damage_by_moved, _damage_char_or_loc,
    _damage_char_or_loc_here, _damage_count, _damage_counter_all_others,
    _damage_damaged_char_or_loc, _damage_ready_other,
    _deal_damage_ctx_amount, _divebomb, _heal_each_filtered,
    _heal_each_ready, _heal_grant, _heal_location, _heal_multi,
    _heal_ready_locked, _heal_source, _heal_then_draw_per,
    _heal_then_lore_per, _heal_triggering, _move_damage_from_here,
    _opp_damage_own, _punisher, _put_damage_triggering, _self_damage_buff,
    _self_damage_grant, _self_damage_then
)
from .schema.effects.deck_hand import (  # noqa: F401,E402  (moved to schema/effects/deck_hand.py)
    _bottom_items_lore, _bottom_opp_discard_lore, _discard_char_for_lore,
    _discard_hand_draw, _discard_items_lore, _discard_or_banish_self,
    _discard_own_hand, _discard_to_top, _discard_two_or_action, _draw_count,
    _draw_discard_per_other, _draw_discard_play_class, _draw_per_here,
    _draw_then_bottom, _draw_then_top, _draw_to_match,
    _each_discard_hand_draw, _each_player_discard, _hand_to_bottom,
    _look_n_one_top, _look_play_rest_discard, _look_take_item_maybe_play,
    _name_and_reveal_ink, _opp_bottom_own_then_draw, _opp_reveal_top_char,
    _opponent_discard_hand, _opponents_discard_random, _opponents_draw,
    _opponents_mill, _reveal_chain, _reveal_top_play_free,
    _shuffle_char_draw, _shuffle_discard_into_deck, _shuffle_self_into_deck,
    _top_to_hand_or_bottom, _tutor_to_hand, _tutor_to_top
)
from .schema.effects.common import (  # noqa: F401,E402  (moved to schema/effects/common.py)
    _return_own
)
from .schema.conditions import (  # noqa: F401,E402  (moved to schema/conditions.py)
    _any_in_play, _attacker_damaged, _challenge_target_damaged,
    _challenge_target_matches, _challenges_this_turn_exactly,
    _char_here_matching, _chars_here_at_least, _damaged_char_here,
    _damaged_in_play_at_least, _exerted_char_here, _hand_has_type,
    _hand_shares_name_with_board, _inked_this_turn, _inked_this_turn_exactly,
    _last_challenge_target_damaged, _more_cards_than_opponents,
    _more_items_than_opponents, _moved_from_location, _no_other_quested,
    _not, _opponent_discard_count, _opponent_hand_empty,
    _opponent_lore_at_least, _opponent_target_present, _opposing_matching,
    _own_damaged_this_turn, _own_location_damaged, _own_matching,
    _played_not_song, _ready_item_present, _self_challenging, _self_reckless,
    _self_strength_at_least, _shifted_card_matches, _source_damaged,
    _strongest_char, _turn_flag
)
from .schema.dispatch import (  # noqa: F401,E402  (moved to schema/dispatch.py)
    _dispatch_damaged, _ink_count, after_action, dispatch_ally_sing,
    dispatch_banishes_from_here, dispatch_card_played,
    dispatch_challenged_banished_here, dispatch_challenger_banished,
    dispatch_damaged, dispatch_discard_watchers, dispatch_draw,
    dispatch_own_item_banished, dispatch_own_location_banished,
    dispatch_readied, dispatch_support_chosen, note_ink, note_inked,
    note_returned, note_rfd, pre_challenge, start_of_turn_from_discard
)
from .schema.statics import (  # noqa: F401,E402  (moved to schema/statics.py)
    _discard_shift_pool, blocked_ready, blocks_challenge,
    can_challenge_ready_filtered, can_ink_again, cost_increase, cost_per,
    cost_reduction_class, damage_locked, discard_protected,
    discard_protected_always, discard_shift_onto, discard_shift_spec,
    extra_ink_allowance, extra_lore_needed, forced_enter_exerted,
    global_no_sing, here_play_discount, item_alt_cost_available,
    items_unchoosable, loc_challenge_bonus, location_move_discount,
    location_self_protected, location_unchallengeable, lore_gain_blocked,
    lore_protected, loses_keyword, opponents_cant_quest,
    opposing_aura_keyword, opposing_cant_challenge, others_cant_sing,
    pay_discard_shift, pay_item_alt_cost, redirect_damage, self_resist_per,
    shift_discount, skip_draw, static_count, team_location_will,
    team_no_damage
)
from .schema.activated import (  # noqa: F401,E402  (moved to schema/activated.py)
    apply_granted_activation, granted_activations, static_granted
)
from .schema.core import (  # noqa: F401,E402  (moved to schema/core.py)
    EXTRA_KEYS, _EXTRA_SET, _has_kw, _live, _matches, _src, extra_matches
)
from .schema.gate import (  # noqa: F401,E402  (moved to schema/gate.py; its caches stay there)
    _E, _EMPTY, _SE, _all_perms, _build_index, _check_gate, _collect,
    _game_card_names, _names_static, _names_with, _on, _statics, active_keys,
    register_names
)

# Effects and conditions register through schema's @effect / @condition
# (schema/tables.py), which raise if a type is registered twice.
from .schema.tables import effect, condition  # noqa: E402


# ---------------------------------------------------------------------
# Effects
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Hooks (called from the engine)
# ---------------------------------------------------------------------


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


# Old names, still used by engine.py, abilities.py and schema (each of these
# has a schema.* namesake that does something different).
alt_cost_available = item_alt_cost_available
pay_alt_cost = pay_item_alt_cost
move_discount = location_move_discount
dispatch_discard = dispatch_discard_watchers
