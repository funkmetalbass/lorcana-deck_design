"""Phase 2 skeleton: data-driven ability schema.

Abilities are DATA, not code:

    {"trigger": "on_quest",
     "condition": {"type": "your_other_classification_count",
                   "classification": "Toy", "min": 2},
     "effect": {"type": "draw", "amount": 1}}

Entries live in abilities_manual.json (hand-authored, reviewed) keyed by card
name; a future abilities_auto.json (emitted offline by a template parser, then
human-reviewed) merges beneath it -- manual always wins. The engine calls
dispatch_* at each trigger point; unknown cards simply have no entries.

Currently implemented (deliberately small -- grow as templates demand):
  triggers:   on_play, on_play_character, on_shift, on_quest, on_banish,
              on_action_damage, on_opposing_challenge,
              on_chosen_by_opponent, on_play_location, on_play_action,
              on_challenged, on_ally_challenged, on_leave_play,
              activated, static
  conditions: your_other_classification_count, you_have_named, opponent_ahead
  effects:    draw, gain_lore, cost_reduce, stat_mod, deal_damage,
              draw_then_discard, grant_keyword

Escape hatch: an entry {"impl": "python"} documents that the card's logic
lives in abilities.py (used by the coverage report; no dispatch happens).
"""
import json, os

# Submodules, lowest layer first; every name they define is re-exported here,
# so `schema.X` keeps working for the rest of the engine and the tests.
# @@schema-submodules@@
from .tables import (  # noqa: F401  (re-exported)
    _CONDITIONS, _EFFECTS, _register, condition, effect
)
from .entries import (  # noqa: F401  (re-exported; the caches stay in entries)
    AUTO_PATH, MANUAL_PATH, _EMPTY, _ENTRIES_CACHE, _HERE, _hand_implemented, entries_for, has_schema_entry, registry, registry_manual_names
)
from .core import (  # noqa: F401  (re-exported)
    _card_matches, _char_matches, _declined, _obj_is_char, _once_key,
    _opp_players, _resolve_target, _run, _run_inner, apply_effect,
    check_condition, granted_classifications, has_classification, has_singer,
    static_self_keyword_amount
)
from .activated import (  # noqa: F401  (re-exported)
    _granted_here_entries, _pay_activation_cost, activated_entries,
    can_activate, consume_granted, granted_entries, granted_here_usable
)
from .statics import (  # noqa: F401  (re-exported)
    _option_actionable, _team_no_ready, accepts_any_shift, all_cards_inkable,
    allows_discard_play, alt_cost_available, alt_shift_available,
    blocks_item_ready, blocks_opponent_play, blocks_quest_by_classification,
    blocks_quest_challenge, blocks_quest_only, can_quest_wet,
    cannot_be_challenged, challenge_limit, colocated_aura_keyword,
    colocated_aura_stat, conditional_shift, contained, drop_bonus_card,
    global_no_rush, item_granted_keyword, item_has_ward,
    item_location_will_aura, location_aura_keyword, location_aura_stat,
    location_free_move_for, location_protected_from, modal_options,
    move_discount, must_be_chosen, opponent_forces_exerted_ink,
    opponent_has_siphon, opposing_aura_stat, opposing_enters_damage,
    pay_alt_cost, pay_alt_shift, play_requirement_met, protected_here,
    shift_aliases, shift_onto_discount, shift_onto_names,
    static_enters_damage, static_enters_exerted, static_free_discount,
    static_location_keyword, static_location_lore, static_location_resist,
    static_no_ready, static_self_keyword, static_self_lore,
    static_self_resist, static_self_stat, stone_by_day_suppressed,
    strength_floor, takes_no_challenge_damage, takes_no_damage,
    team_static_keyword, team_static_keyword_amount, team_static_stat,
    top_card_faceup
)
from .dispatch import (  # noqa: F401  (re-exported)
    _TARGETED, _dispatch_discard_inner, _ink_facedown, _optional_live,
    dispatch_action_damage, dispatch_activated, dispatch_ally_banished,
    dispatch_ally_banishes_in_challenge, dispatch_ally_challenges,
    dispatch_ally_quest, dispatch_any_item_banished, dispatch_any_turn_end,
    dispatch_banish, dispatch_banished_here, dispatch_banishes_in_challenge,
    dispatch_card_inked, dispatch_card_under, dispatch_challenge_at_location,
    dispatch_challenge_damage_dealt, dispatch_challenged,
    dispatch_challenged_banished, dispatch_challenges, dispatch_cheap_play,
    dispatch_chosen_by_opponent, dispatch_damage_removed, dispatch_discard,
    dispatch_drop_removed, dispatch_granted_here, dispatch_item_banished,
    dispatch_leave_play, dispatch_location_banished,
    dispatch_location_challenged_banished, dispatch_milled, dispatch_move,
    dispatch_opponent_quest, dispatch_opponent_second_draw,
    dispatch_opponent_song, dispatch_opposing_challenge,
    dispatch_opposing_exerted, dispatch_own_song, dispatch_play,
    dispatch_play_character, dispatch_play_item, dispatch_play_type,
    dispatch_quest, dispatch_quest_here, dispatch_self_mill, dispatch_shift,
    dispatch_shifted_onto, dispatch_sing, dispatch_turn_end,
    dispatch_turn_start, note_card_under, note_move_discount_used,
    optional_play_ids, optional_quest_ids, optional_turn_end_ids
)
from .conditions import (  # noqa: F401  (re-exported)
    _any_card_under, _cards_under, _cond_actions_played_this_turn,
    _cond_all_of, _cond_another_location_free, _cond_any_card_under,
    _cond_any_of, _cond_banished_in_challenge, _cond_being_challenged,
    _cond_can_kill_with_damage, _cond_can_move_damage_here,
    _cond_cards_played_this_turn, _cond_challenged_this_turn,
    _cond_char_here, _cond_char_quested_this_turn,
    _cond_character_banished_this_turn, _cond_character_here,
    _cond_chars_played_this_turn_at_least,
    _cond_classification_banished_this_turn,
    _cond_classification_count_at_least, _cond_classification_in_play,
    _cond_classification_lacks_keyword, _cond_ctx_banished_in_challenge,
    _cond_damage_to_move, _cond_damage_would_banish,
    _cond_discard_count_at_least, _cond_discard_left_this_turn,
    _cond_discarded_this_turn, _cond_discards_this_turn_at_least,
    _cond_exerted_item, _cond_first_turn_on_the_draw,
    _cond_got_drop_this_turn, _cond_guitar_useful, _cond_hand_empty,
    _cond_hand_has, _cond_hand_size_at_least, _cond_hand_size_at_least2,
    _cond_has_boost_target, _cond_has_card_under, _cond_has_ink_drop,
    _cond_has_movable_char, _cond_has_same_name_pair, _cond_healed_this_turn,
    _cond_ink_total_at_least, _cond_inkwell_all_exerted,
    _cond_item_in_discard, _cond_items_in_play_at_least,
    _cond_keyword_character_here, _cond_loc_had_exerted_here,
    _cond_more_inkwell_than_opponent, _cond_named_all_in_play,
    _cond_named_banished_this_turn, _cond_named_character_in_play,
    _cond_named_exerted_in_play, _cond_named_in_discard,
    _cond_no_challenge_this_turn, _cond_no_named_character,
    _cond_not_played_via_shift, _cond_opponent_ahead,
    _cond_opponent_discard_has, _cond_opponent_has_exerted,
    _cond_opponent_has_item, _cond_opponent_has_more_lore,
    _cond_opponent_lore_at_most, _cond_opponent_more_cards,
    _cond_opponent_more_chars, _cond_opponent_more_inkwell,
    _cond_opponent_ready_characters, _cond_opponents_turn,
    _cond_opposing_bodyguard_or_item, _cond_opposing_char_present,
    _cond_opposing_classification_present, _cond_opposing_damaged_in_play,
    _cond_opposing_damaged_present, _cond_opposing_damaged_this_turn,
    _cond_opposing_evasive_present, _cond_opposing_exerted_present,
    _cond_opposing_matching_present, _cond_others_with_strength,
    _cond_paid_with_ink_drop, _cond_permanent_with_card_under,
    _cond_played_another_character, _cond_played_char_min_cost,
    _cond_played_class_this_turn, _cond_played_item_unique_name,
    _cond_played_via_shift, _cond_put_card_under_this_turn,
    _cond_sang_together, _cond_self_at_location,
    _cond_self_banished_in_challenge, _cond_self_damaged, _cond_self_exerted,
    _cond_self_exerted_src, _cond_self_undamaged, _cond_song_name_in_discard,
    _cond_song_played_this_turn, _cond_song_was_sung,
    _cond_you_discarded_this_turn, _cond_you_have_char_with_strength,
    _cond_you_have_char_with_willpower, _cond_you_have_classification,
    _cond_you_have_damaged_character, _cond_you_have_highest_cost_char,
    _cond_you_have_item_named, _cond_you_have_keyword,
    _cond_you_have_location, _cond_you_have_named,
    _cond_you_have_ready_dry_char, _cond_you_have_singer,
    _cond_your_other_character_count, _cond_your_other_classification_count,
    _cond_your_other_ink_count, _cond_your_turn, _flag_count, _guitar_target
)
from .effects.common import (  # noqa: F401  (re-exported)
    _best_location, _card_value, _move_char_to, _under_pile
)
from .effects.deck_hand import (  # noqa: F401  (re-exported)
    _distinct_inks, _eff_banished_to_hand, _eff_bottom_chosen,
    _eff_bottom_from_discard_or_banish_self, _eff_char_from_discard_to_top,
    _eff_cycle_hand, _eff_dig_reveal_to_hand, _eff_discard_hand_then_return,
    _eff_discard_or_banish_self_item, _eff_discard_to_bottom,
    _eff_discard_to_bottom_for_lore, _eff_discard_to_damage,
    _eff_discard_to_inkwell_each, _eff_discard_type_then,
    _eff_discard_type_then_draw, _eff_draw, _eff_draw2_discard_play_location,
    _eff_draw_if_name_match, _eff_draw_per_card_under,
    _eff_draw_per_damage_then_banish, _eff_draw_per_ink,
    _eff_draw_then_discard, _eff_draw_then_discard_random,
    _eff_each_player_draw, _eff_each_reveal_highest,
    _eff_each_shuffle_chars_from_discard, _eff_hand_reset_banish_item,
    _eff_hand_to_n, _eff_item_from_discard_by_detective, _eff_item_to_hand,
    _eff_look2_top_bottom, _eff_look4_one_top, _eff_look_at_top,
    _eff_look_take_each, _eff_look_top_hand_ink, _eff_look_top_ink_and_place,
    _eff_look_top_take_rest_discard, _eff_mill_self, _eff_most_cards_discard,
    _eff_name_and_reveal, _eff_opp_discard_all_type,
    _eff_opp_discard_to_bottom, _eff_opponent_discard,
    _eff_opponent_discard_or_drop, _eff_opponent_discard_per_card_under,
    _eff_reorder_top, _eff_reveal_and_play, _eff_reveal_hand,
    _eff_reveal_hand_discard_type, _eff_reveal_play_exerted,
    _eff_reveal_top_maybe_hand, _eff_reveal_top_play_or_discard,
    _eff_reveal_top_take_type, _eff_scar_draw, _eff_scry_one,
    _eff_scry_player, _eff_scry_to_discard, _eff_self_to_deck_top,
    _eff_shuffle_from_discard, _eff_shuffle_reveal_play,
    _eff_shuffle_self_draw, _eff_song_to_top, _eff_top_under_played,
    _eff_top_under_self, _eff_tutor_then
)
from .effects.damage import (  # noqa: F401  (re-exported)
    _eff_banish_all, _eff_banish_all_items, _eff_banish_all_locations,
    _eff_banish_chosen, _eff_banish_chosen_class, _eff_banish_item,
    _eff_banish_item_then_ink, _eff_banish_location,
    _eff_banish_own_item_then, _eff_banish_own_record_name,
    _eff_banish_own_then, _eff_banish_own_to_draw, _eff_banish_same_name,
    _eff_banish_self, _eff_banish_self_item_then, _eff_banish_target,
    _eff_banish_then_opp_reveal, _eff_banish_up_to_source_strength,
    _eff_banish_up_to_total_strength, _eff_casa_heal,
    _eff_damage_conditional, _eff_damage_counter_each_opposing,
    _eff_damage_each, _eff_damage_each_own_other,
    _eff_damage_more_if_damaged, _eff_deal_damage, _eff_deal_damage_multi,
    _eff_heal_chosen, _eff_heal_each_own, _eff_heal_many_for_lore,
    _eff_heal_self_or_chosen, _eff_heal_then, _eff_heal_then_discount,
    _eff_mirror_damage, _eff_move_damage, _eff_move_damage_to_opposing,
    _eff_move_damage_to_other_location, _eff_move_own_damage_to_opposing,
    _eff_opponent_banish_own, _eff_self_ping_draw
)
from .effects.ready_exert import (  # noqa: F401  (re-exported)
    _eff_enter_exerted_for, _eff_exert_all_inkwell, _eff_exert_all_opposing,
    _eff_exert_and_pump, _eff_exert_chosen, _eff_exert_many_no_ready,
    _eff_exert_no_ready, _eff_exert_own_except, _eff_exert_played_draw,
    _eff_no_ready_chosen, _eff_no_ready_exerted_opposing,
    _eff_opp_exerts_one, _eff_ready_chosen, _eff_ready_chosen_locked,
    _eff_ready_chosen_then_grant, _eff_ready_class_no_quest,
    _eff_ready_here_locked, _eff_ready_inkwell, _eff_ready_item,
    _eff_ready_limit, _eff_ready_others_no_quest, _eff_ready_self,
    _eff_ready_singers
)
from .effects.lore import (  # noqa: F401  (re-exported)
    _eff_drain_then_draw_per_lore, _eff_each_player_gain_lore,
    _eff_gain_lore, _eff_gain_lore_equal_strength,
    _eff_gain_lore_equal_to_exerted, _eff_gain_lore_healed,
    _eff_lore_from_discard_bottom, _eff_lore_to_char_with_under,
    _eff_opponent_lose_lore, _eff_opponent_lose_lore_per_damage
)
from .effects.inkwell import (  # noqa: F401  (re-exported)
    _eff_banished_card_to_inkwell, _eff_banished_to_inkwell,
    _eff_discard_to_inkwell, _eff_each_ink_two_chars,
    _eff_each_player_ink_top, _eff_gain_ink_drop, _eff_ink_all_cheap,
    _eff_ink_chosen, _eff_ink_from_hand, _eff_ink_own_chosen,
    _eff_look3_ink_top_bottom, _eff_permanent_to_inkwell,
    _eff_put_top_into_inkwell, _eff_under_to_inkwell
)
from .effects.zones import (  # noqa: F401  (re-exported)
    _eff_attach_to_location, _eff_cards_under_to_hand,
    _eff_free_move_to_location, _eff_move_other_here, _eff_move_self_free,
    _eff_move_self_to_location, _eff_move_two_to_location,
    _eff_put_top_under_boosted, _eff_put_top_under_self,
    _eff_put_top_under_source, _eff_return_banished_then_discard,
    _eff_return_cards_under, _eff_return_char_maybe_play,
    _eff_return_from_discard, _eff_return_from_discard_then,
    _eff_return_from_inkwell, _eff_return_loc_card,
    _eff_return_own_exerted_for_lore, _eff_return_own_then,
    _eff_return_self_to_hand, _eff_return_song_played, _eff_return_to_hand,
    _eff_return_to_hand_multi, _eff_return_two_if_cheap, _eff_roxanne_move,
    _return_permanent
)
from .effects.play import (  # noqa: F401  (re-exported)
    _eff_allow_play_from_discard, _eff_cost_reduce,
    _eff_cost_reduce_name_pair, _eff_on_milled_play_self,
    _eff_play_char_free, _eff_play_from_discard,
    _eff_play_from_discard_then_bottom, _eff_play_from_hand_free,
    _eff_play_location_free, _eff_play_same_name_free,
    _eff_play_self_from_discard, _eff_shift_discount,
    _eff_shift_from_discard
)
from .effects.stats import (  # noqa: F401  (re-exported)
    _eff_buff_all_yours, _eff_buff_chosen_turn, _eff_buff_your_filtered,
    _eff_buff_your_keyword_chars, _eff_cant_challenge, _eff_cant_hold_back,
    _eff_challenge_ready_chosen, _eff_debuff_all_opposing,
    _eff_debuff_no_sing, _eff_evasive_best_until, _eff_grant_keyword,
    _eff_grant_keyword_best, _eff_grant_keyword_opposing,
    _eff_grant_keyword_wet, _eff_grant_keywords_classification,
    _eff_grant_resist, _eff_grant_sing_bonus, _eff_grant_to_merged,
    _eff_grant_trigger_to_chosen, _eff_grant_triggered_ability,
    _eff_mass_grant, _eff_mass_grant_class, _eff_mass_grant_keyword,
    _eff_muntz_quest, _eff_no_challenge_chosen,
    _eff_no_challenge_damage_chosen, _eff_opp_no_actions,
    _eff_protect_chosen, _eff_pump_by_willpower, _eff_quest_lock,
    _eff_stat_mod, _eff_stat_mod_multi, _eff_support_with_willpower,
    _playable_now, _strongest_opp
)
from .effects.flow import (  # noqa: F401  (re-exported)
    _eff_choose_one, _eff_conditional, _eff_conditional_discard,
    _eff_sequence, _eff_then_if_moved
)
from .effects.named import (  # noqa: F401  (re-exported)
    _eff_badge, _eff_bambi, _eff_camilo, _eff_chem_ball, _eff_closet_door,
    _eff_colors_of_the_wind, _eff_compass, _eff_contain,
    _eff_darkwing_gadgeteer, _eff_feather, _eff_games_afoot,
    _eff_headless_horseman, _eff_kit_choice, _eff_laugh_canister,
    _eff_lets_get_dangerous, _eff_lilo_alien, _eff_morgana,
    _eff_mystical_summon, _eff_one_and_only, _eff_opponent_scatter,
    _eff_punch, _eff_quackerjack, _eff_roo_hop, _eff_siphon, _eff_snowman,
    _eff_staff_next, _eff_sudden_scare, _eff_this_is_business,
    _eff_voice_stealer, _eff_wipe_out, _opponent_wants_ink_top
)
# @@schema-submodules-end@@


# ---------------------------------------------------------------------
# Conditions. Each takes (g, p, ctx) -> bool. ctx may contain 'char'
# (the acting CharInPlay) and 'card'.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Effects. Each takes (g, p, ctx, eff).
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Additional effects (Phase 4). Each takes (g, p, ctx, eff).
# ctx may carry "banished_cost" from a banish_own_char activation cost.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Hyperia City (Set 14) and Core meta-deck support: ink drops, Stone by Day
# suppression, "each player's turn" triggers, discard-count payoffs, and
# the handful of new one-off effects the meta decks use. Choices that the
# printed card leaves to a player are made by documented heuristics, in the
# same spirit as the rest of this module.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# "You may" choices exposed to search. For each optional entry whose
# condition holds and which would actually do something, the engine adds a
# variant of the triggering action that declines it.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Set 14 (Hyperia City) full-set support, batch 2. Same conventions as the
# block above: heuristic choices are documented on each effect.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Set 13 (Attack of the Vine!) support.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Set 12 support.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Set 11 support.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Set 10 support.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Set 9 support.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Dispatchers, called from abilities.py trigger hooks
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Activated abilities (Phase 4).
#
# The engine already has the plumbing: abilities.activated_actions() puts
# ("activate", key, uid) tuples into the action space and engine.apply()
# routes "activate" to abilities.apply_activated(). Everything there was
# hand-written per card. These helpers let abilities_manual/auto express the
# same thing as data, so functional reprints stop needing new Python.
#
# Entry shape:
#   {"trigger": "activated",
#    "cost": {"exert": true, "ink": 1, "banish_self": false,
#             "banish_own_char": false, "discard": 0},
#    "effect": {...}}
#
# "exert" is opt-in. Some abilities cost only ink ("1 Ink -- ..." on Luisa
# Madrigal and Ling), and those neither require a ready body nor exert one,
# so they can be used more than once a turn while the ink lasts.
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Static (continuous) abilities: read by derived-stat functions, not
# dispatched at an event. Returns the numeric contribution or 0.
# ---------------------------------------------------------------------


from .. import abilities  # noqa: E402
from .. import legacy  # noqa: E402,F401  (registers Sets 1-8 effects)
