"""Triggered abilities: the dispatch_* functions the engine and abilities.py
call when something happens (a card is played, quests, challenges, is
banished, moves, sings, draws, discards, a turn starts or ends), the note_*
functions that record events for later triggers, and the "you may" ids
exposed to search.
"""
from .entries import entries_for
from .gate import _all_perms, _E, _on
from .core import (
    _card_matches, _char_matches, _matches, _obj_is_char, _once_key, _run,
    apply_effect, check_condition, has_classification,
)
from .activated import (
    _granted_here_entries, _pay_activation_cost, activated_entries,
    consume_granted, granted_entries, granted_here_usable, static_granted,
)
from .statics import item_has_ward


def _ink_facedown(g, q, card):
    """Put a card into player q's inkwell facedown and exerted."""
    pl = g.players[q]
    pl.ink_cards.append(card)
    pl.ink_total += 1
    g.card_inked(q)


_TARGETED = {
    "exert_chosen": lambda g, p, eff: any(
        not c.exerted and _char_matches(g, c, eff.get("filter"))
        and not abilities.has_ward(g, c) for c in g.opp_chars(p)),
    "banish_chosen": lambda g, p, eff: any(
        _char_matches(g, c, eff.get("filter"))
        and not abilities.has_ward(g, c) for c in g.opp_chars(p)),
    "banish_item": lambda g, p, eff: any(not item_has_ward(g, i)
                                         for i in g.opp_items(p)),
    "banish_item_then_ink": lambda g, p, eff: any(not item_has_ward(g, i)
                                                  for i in g.opp_items(p)),
    "banish_own_item_then": lambda g, p, eff: bool(g.items[p]),
    "banish_location": lambda g, p, eff: bool(list(g.opp_locs(p))),
    "ink_chosen": lambda g, p, eff: any(
        _char_matches(g, c, eff.get("filter"))
        and not abilities.has_ward(g, c) for c in g.opp_chars(p)),
    "deal_damage": lambda g, p, eff: any(
        not abilities.has_ward(g, c) for c in g.chars.values()),
    "stat_mod": lambda g, p, eff: bool(list(g.opp_chars(p))),
    "grant_keyword_opposing": lambda g, p, eff: bool(list(g.opp_chars(p))),
    "return_from_discard_then": lambda g, p, eff: any(
        _card_matches(c, eff.get("filter")) for c in g.players[p].discard),
    "move_self_free": lambda g, p, eff: bool(list(g.my_locs(p))),
    "roxanne_move": lambda g, p, eff: bool(list(g.my_locs(p)))
        and len(list(g.my_chars(p))) >= 1,
    "ink_from_hand": lambda g, p, eff: bool(g.players[p].hand),
    "heal_chosen": lambda g, p, eff: any(c.damage for c in g.my_chars(p)),
    "discard_type_then_draw": lambda g, p, eff: any(
        _card_matches(c, eff.get("filter")) for c in g.players[p].hand),
    "put_top_into_inkwell": lambda g, p, eff: bool(g.players[p].deck),
    "look_top_hand_ink": lambda g, p, eff: bool(g.players[p].deck),
    "look_top_ink_and_place": lambda g, p, eff: bool(g.players[p].deck),
    "return_from_inkwell": lambda g, p, eff: bool(g.players[p].ink_cards),
    "cycle_hand": lambda g, p, eff: bool(g.players[p].hand),
    "put_under_from_ally": lambda g, p, eff: any(
        c.under or c.boosted for c in g.my_chars(p)),
    "top_under_chosen": lambda g, p, eff: bool(g.players[p].deck),
    "put_under_from_discard": lambda g, p, eff: any(
        _card_matches(c, eff.get("filter")) for c in g.players[p].discard),
    # the card itself is still in hand here: hand - 1 + the top card
    "swap_hand_inkwell": lambda g, p, eff:
        len(g.players[p].hand) >= eff.get("min_ink", 3),
}


def _optional_live(g, p, e, ctx):
    try:
        if not check_condition(g, p, ctx, e.get("condition")):
            return False
    except Exception:          # condition needs context we don't have yet
        return True
    eff = e.get("effect") or {}
    t = eff.get("type")
    if t == "return_to_hand":
        zones = eff.get("zones") or ["character"]
        side = g.opponents(p) if eff.get("side", "opposing") == "opposing" else [p]
        filt = eff.get("filter")
        return any(
            ("character" in zones and any(_char_matches(g, c, filt)
                                          and not abilities.has_ward(g, c)
                                          for c in g.my_chars(o)))
            or ("item" in zones and any(_card_matches(i.card, filt)
                                        for i in g.items[o]))
            or ("location" in zones and any(_card_matches(l.card, filt)
                                            for l in g.my_locs(o)))
            for o in side)
    if t == "sequence":
        return True
    fn = _TARGETED.get(t)
    return fn(g, p, eff) if fn else True


def optional_play_ids(g, p, card):
    """may_ids of live optional on_play entries for a card about to be
    played (no permanent exists yet, so conditions see char=None)."""
    ctx = {"card": card, "char": None, "source": None}
    return [e["may_id"] for e in entries_for(card.name, "on_play")
            if e.get("may_id") and _optional_live(g, p, e, ctx)]


def optional_quest_ids(g, ch):
    ctx = {"card": ch.card, "char": ch}
    return [e["may_id"] for e in entries_for(ch.card.name, "on_quest")
            if e.get("may_id") and _optional_live(g, ch.owner, e, ctx)]


def optional_turn_end_ids(g, p):
    """may_id@uid for each live optional end-of-turn entry on p's
    permanents. Conditions are exact here: the board will not change
    between passing and the end-of-turn step."""
    out = []
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ctx = {"card": src.card, "char": src if _obj_is_char(src) else None,
               "source": src}
        for e in entries_for(src.card.name, "on_turn_end"):
            if e.get("may_id") and _optional_live(g, p, e, ctx):
                out.append(f"{e['may_id']}@{src.uid}")
    return out


def dispatch_ally_banishes_in_challenge(g, attacker, defender):
    """'Whenever one of your other characters banishes another character in
    a challenge' watchers (Shere Khan - Khan Industries CEO)."""
    p = attacker.owner
    for src in list(g.my_chars(p)) + list(g.items[p]):
        for e in entries_for(src.card.name, "on_ally_banishes_in_challenge"):
            if src.uid == attacker.uid and not e.get("include_self"):
                continue
            want = e.get("banisher_classification")
            if want and not has_classification(g, attacker, want):
                continue
            _run(g, p, {"card": src.card, "char": attacker, "source": src}, [e])
            if g.winner is not None:
                return


def dispatch_any_turn_end(g, p):
    """'At the end of each player's turn' triggers on EITHER player's
    permanents (Goliath - Clan Leader). The effect is controlled by the
    permanent's owner; ctx["turn_player"] is the player whose turn ended."""
    for owner in g.seat_order(p):
        for src in list(g.my_chars(owner)) + list(g.items[owner]) \
                + list(g.my_locs(owner)):
            ents = entries_for(src.card.name, "on_any_turn_end")
            if ents:
                _run(g, owner, {"card": src.card,
                                "char": src if _obj_is_char(src) else None,
                                "source": src, "turn_player": p}, ents)
                if g.winner is not None:
                    return


def dispatch_milled(g, p, card):
    """A card was put into your discard from your deck (The Torn Corner)."""
    ents = entries_for(card.name, "on_milled_self")
    if ents:
        _run(g, p, {"card": card, "char": None, "source": None}, ents)


def dispatch_self_mill(g, p, cards):
    """Cards went from p's deck to p's discard: per-card "when this card is
    put into your discard from your deck" (The Torn Corner) and per-event
    "whenever you put cards into your discard from your deck" watchers
    (Mamá Coco - Visiting the Park)."""
    for c in cards:
        dispatch_milled(g, p, c)
        if g.winner is not None:
            return
    for src in list(g.my_chars(p)):
        ents = entries_for(src.card.name, "on_self_mill")
        if ents:
            _run(g, p, {"card": src.card, "char": src, "source": src}, ents)


def dispatch_sing(g, p, singer, song, together=False):
    """'Whenever this character sings a song' (Miguel Rivera - Promising
    Musician, Héctor Rivera - Worldwide Sensation). Fired for single sings
    and for each singer in a Sing Together."""
    ents = entries_for(singer.card.name, "on_sing")
    if ents and singer.uid in g.chars:
        _run(g, p, {"card": singer.card, "char": singer, "source": singer,
                    "song": song, "together": together}, ents)
    dispatch_ally_sing(g, p, singer, song)   # Pepa / Isabela / Dolores


def sing_entry_ready(g, p, singer, together=False):
    """Would one of `singer`'s own 'whenever this character sings a song'
    entries fire if it sang now (use limit not reached, condition met)?

    The engine picks who sings; abilities.sing_trigger_ready uses this to
    prefer a singer with a trigger to spend (Miguel Rivera, Héctor Rivera -
    Worldwide Sensation, Ursula - Deceiver of All, ...)."""
    ents = entries_for(singer.card.name, "on_sing")
    if not ents:
        return False
    ctx = {"card": singer.card, "char": singer, "source": singer,
           "song": None, "together": together}
    used = getattr(g, "use_counts", None) or {}
    for e in ents:
        if "effect" not in e:
            continue
        limit = e.get("uses_per_turn") or (1 if e.get("once_per_turn") else 0)
        if limit and used.get(_once_key(e, ctx), 0) >= limit:
            continue
        if check_condition(g, p, ctx, e.get("condition")):
            return True
    return False


def dispatch_drop_removed(g, p, n):
    """'Whenever you remove an ink drop' (Madam Mim - Resourceful Trickster)."""
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = entries_for(src.card.name, "on_drop_removed")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src}, ents)
            if g.winner is not None:
                return


def dispatch_item_banished(g, it):
    """'When this item is banished' (Blinding / Prototype Chem Ball)."""
    ents = entries_for(it.card.name, "on_banish_item")
    if ents:
        _run(g, it.owner, {"card": it.card, "char": None, "source": None},
             ents)
    dispatch_any_item_banished(g, it)


def dispatch_play_item(g, p, obj):
    """'Whenever you play an item' watchers, and 'this or another item'
    (Ariel - Collector of Oddities, Spyglass Hat)."""
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = entries_for(src.card.name, "on_play_item")
        for e in ents:
            if src is obj and not e.get("include_self"):
                continue
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src, "played_obj": obj}, [e])
            if g.winner is not None:
                return


def dispatch_quest_here(g, ch):
    """'Whenever a <classification> character quests while here' on the
    location the quester is at (Institute of Technology BREAK TIME)."""
    loc = g.locs.get(ch.location) if ch.location is not None else None
    if loc is None:
        return
    for e in entries_for(loc.card.name, "on_quest_here"):
        want = e.get("quester_classification")
        if want and not has_classification(g, ch, want):
            continue
        _run(g, loc.owner, {"card": loc.card, "char": ch, "source": loc},
             [e])


def dispatch_exert(g, ch):
    """'Whenever this character exerts' (Tinker Bell - Return of the Giant
    Fairy). Fires when it quests, sings, casts, uses an [Exert] ability, or
    challenges -- in a challenge before damage is dealt."""
    ents = entries_for(ch.card.name, "on_exert")
    if ents and ch.uid in g.chars:
        _run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch}, ents)


def dispatch_cast(g, p, caster, spell):
    """'Whenever this character casts a spell', for the character that
    exerted to cast it."""
    ents = entries_for(caster.card.name, "on_cast")
    if ents:
        _run(g, p, {"card": caster.card, "char": caster, "source": caster,
                    "spell": spell}, ents)


def dispatch_shifted_onto(g, p, old_card, obj):
    """'When you shift a character on top of this character' -- the ability
    on the card that was shifted onto; it acts on the merged character."""
    ents = entries_for(old_card.name, "on_shifted_onto")
    if ents:
        _run(g, p, {"card": old_card, "char": obj, "source": obj}, ents)


def dispatch_damage_removed(g, ch, n):
    """'Whenever you remove damage from one of your characters' watchers."""
    p = ch.owner
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = entries_for(src.card.name, "on_damage_removed")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": ch, "source": src, "healed": n}, ents)
            if g.winner is not None:
                return


def dispatch_opponent_quest(g, quester):
    """'Whenever an opposing character quests' watchers on the other side
    (Source of the Vine SIPHON)."""
    for opp in g.opponents(quester.owner):
        for src in list(g.my_chars(opp)) + list(g.items[opp]) + list(g.my_locs(opp)):
            ents = entries_for(src.card.name, "on_opponent_quest")
            if ents:
                _run(g, opp, {"card": src.card,
                              "char": quester, "source": src}, ents)
                if g.winner is not None:
                    return


def dispatch_location_challenged_banished(g, loc):
    """'Whenever a location is challenged and banished' watchers on either
    side (Fergus - Outpost Builder HOLD FAST)."""
    for owner in g.seat_order(g.active):
        for src in list(g.my_chars(owner)):
            ents = entries_for(src.card.name, "on_location_challenged_banished")
            if ents:
                _run(g, owner, {"card": src.card, "char": src, "source": src,
                                "loc": loc}, ents)


def dispatch_card_inked(g, p):
    """'Whenever a card is put into your inkwell' watchers (Scrooge McDuck -
    Miserly Ebenezer, Chief Tui - Weaving a Tale)."""
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = entries_for(src.card.name, "on_card_inked")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src}, ents)
            if g.winner is not None:
                return


def dispatch_any_item_banished(g, it):
    """'During your turn, whenever an item is banished' watchers on the
    active player's characters (Darkwing Duck - Darkwarrior)."""
    p = g.active
    for src in list(g.my_chars(p)):
        ents = entries_for(src.card.name, "on_any_item_banished")
        if ents:
            _run(g, p, {"card": src.card, "char": src, "source": src}, ents)


def dispatch_opposing_exerted(g, p, ch):
    """'During your turn, whenever an opposing character becomes exerted'
    (Grimorum Arcanorum). p is the active player."""
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = entries_for(src.card.name, "on_opposing_exerted")
        if ents:
            _run(g, p, {"card": src.card, "char": ch, "source": src}, ents)


def dispatch_opponent_second_draw(g, q):
    """'Whenever an opponent draws a card during their turn, if it's the
    second card they've drawn this turn' (Ink Amplifier); q is the drawer."""
    for p in g.opponents(q):
        for src in list(g.my_chars(p)) + list(g.items[p]):
            ents = entries_for(src.card.name, "on_opponent_second_draw")
            if ents:
                _run(g, p, {"card": src.card, "char": None, "source": src}, ents)


def dispatch_granted_here(g, p, ch, loc):
    ents = _granted_here_entries(loc)
    if not ents or not granted_here_usable(g, p, ch, loc):
        return
    eff = ents[0]["effect"]
    cost = eff.get("cost") or {}
    if cost.get("exert"):
        ch.exerted = True
        dispatch_exert(g, ch)
    if cost.get("ink"):
        g.pay_ink(p, cost["ink"])
    apply_effect(g, p, {"card": ch.card, "char": ch, "source": ch}, eff["effect"])


def dispatch_play(g, p, card, obj, params):
    ents = entries_for(card.name, "on_play")
    if ents:
        _run(g, p, {"card": card, "params": params, "source": obj,
                    "char": obj if card.is_character else None}, ents)
    if params and params.get("shift"):
        dispatch_shift(g, p, card, obj, params)
    if card.is_character:
        dispatch_play_character(g, p, card, obj)


def dispatch_play_character(g, p, card, obj):
    """'Whenever you play a character' watchers sitting on your own permanents
    (The Robot Queen). ctx["source"] is the watcher, so a banish_self cost
    knows what to banish; ctx["char"] is the character just played."""
    for src in list(g.items[p]) + list(g.my_chars(p)) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_play_character")
        if not ents:
            continue
        is_self = _obj_is_char(src) and obj is not None \
            and src.uid == obj.uid
        for e in ents:
            # "another character" watchers skip their own arrival; "this or
            # another" watchers (Violet Parr HEROIC SYNERGY) do not.
            if is_self and not e.get("include_self"):
                continue
            want = e.get("played_classification")
            if want and not (card.classifications & set(want)):
                continue
            pf = e.get("played_filter")         # generic (Sets 1-8 cards)
            if pf and (obj is None or not _matches(g, obj, pf)):
                continue
            minstr = e.get("played_min_strength")
            if minstr is not None:
                if obj is None or g.eff_strength(obj) < minstr:
                    continue
            if e.get("played_has_boost") and abilities.boost_cost(card) is None:
                continue
            pmc = e.get("played_max_cost")              # Stitch - Rock Star
            if pmc is not None and card.cost > pmc:
                continue
            _run(g, p, {"card": src.card, "char": obj, "source": src,
                        "played_obj": obj}, [e])
            if g.winner is not None:
                return


def dispatch_activated(g, p, obj, index):
    """Run the index-th activated entry on obj's card."""
    ents = activated_entries(obj.card.name)
    if index >= len(ents):
        return
    entry = ents[index]
    ctx = {"card": obj.card, "char": obj if _obj_is_char(obj) else None,
           "source": obj}
    if not _pay_activation_cost(g, p, obj, entry, ctx):
        return
    limit = entry.get("uses_per_turn") or (1 if entry.get("once_per_turn")
                                           else 0)
    if limit:
        used = getattr(g, "use_counts", None)
        if used is None:
            used = g.use_counts = {}
        key = _once_key(entry, ctx)
        used[key] = used.get(key, 0) + 1
    if check_condition(g, p, ctx, entry.get("condition")):
        apply_effect(g, p, ctx, entry["effect"])
    for _ in range((entry.get("cost") or {}).get("under", 0)):
        if g.winner is None and _obj_is_char(obj):
            dispatch_under_to_discard(g, p)


def dispatch_under_to_discard(g, p):
    """'Whenever you put a card from under one of your characters into your
    discard' (Barley Lightfoot - Inspiring Paladin), once per card and after
    the ability that moved it. A stack that leaves play together isn't this."""
    for src in list(g.my_chars(p)):
        ents = entries_for(src.card.name, "on_under_to_discard")
        if ents:
            _run(g, p, {"card": src.card, "char": src, "source": src}, ents)


def dispatch_shift(g, p, card, obj, params):
    """'When you shift this character' triggers."""
    ents = entries_for(card.name, "on_shift")
    if ents:
        _run(g, p, {"card": card, "char": obj, "params": params}, ents)


def dispatch_action_damage(g, p, victim):
    """'Whenever one of your actions deals damage to an opposing character'
    watchers on your own characters (Merida - Formidable Archer STEADY AIM)."""
    for src in list(g.my_chars(p)):
        ents = entries_for(src.card.name, "on_action_damage")
        if ents:
            _run(g, p, {"card": src.card, "char": victim, "source": src}, ents)
        if g.winner is not None:
            return


def dispatch_play_type(g, p, card, obj=None):
    """'Whenever you play a location / an action / an item' watchers on your
    own permanents (Ellie Fredricksen, Aladdin - On the Edge of Adventure)."""
    if card.is_item and obj is not None:
        dispatch_play_item(g, p, obj)
        return
    trig = ("on_play_location" if card.is_location
            else "on_play_action" if card.is_action else None)
    if trig is None:
        return
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        for e in entries_for(src.card.name, trig):
            if e.get("played_has_boost") and abilities.boost_cost(card) is None:
                continue
            want = e.get("played_classification")
            if want and want not in card.classifications:
                continue
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src, "played_obj": obj,
                        "played_card": card}, [e])
            if g.winner is not None:
                return


def dispatch_challenged(g, defender, attacker):
    """'Whenever this character is challenged' (The Witch) and 'whenever one
    of your <classification> characters is challenged' (Peter Pan - Created
    by the Vine) watchers, on the defending side."""
    p = defender.owner
    ents = entries_for(defender.card.name, "on_challenged")
    if ents:
        _run(g, p, {"card": defender.card, "char": attacker,
                    "source": defender}, ents)
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_ally_challenged")
        for e in ents:
            want = e.get("defender_classification")
            if want and not (defender.card.classifications & set(want)):
                continue
            if e.get("defender_has_card_under") and not (
                    getattr(defender, "boosted", None)
                    or getattr(defender, "under", None)):
                continue
            _run(g, p, {"card": src.card, "char": attacker,
                        "source": src}, [e])
            if g.winner is not None:
                return


def dispatch_leave_play(g, ch):
    """'When this character leaves play' -- banished, bounced or decked."""
    ents = entries_for(ch.card.name, "on_leave_play")
    if ents:
        _run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch}, ents)


def dispatch_cheap_play(g, p, card, paid):
    """'Whenever you pay N Ink or less to play a card' watchers
    (Babyhead TIGHTEN THE BOLTS). "paid" is the ink actually spent, so a
    discount or a free play counts."""
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_cheap_play")
        for e in ents:
            cap = e.get("max_paid")
            if cap is not None and paid > cap:
                continue
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src}, [e])
            if g.winner is not None:
                return


def dispatch_discard(g, p, card):
    # Playing a card from inside discard_card is re-entrant: the played card
    # may itself discard something. Guard against recursion.
    if getattr(g, "_in_discard_trigger", False):
        return
    g._in_discard_trigger = True
    try:
        _dispatch_discard_inner(g, p, card)
    finally:
        g._in_discard_trigger = False


def _dispatch_discard_inner(g, p, card):
    """'When you discard this card' triggers, on the card just discarded
    (Mother Gothel - Evil as Ever). ctx["card"] is that card; there is no
    permanent, since it is in the discard pile."""
    ents = entries_for(card.name, "on_discard_self")
    if ents:
        _run(g, p, {"card": card, "char": None, "source": None}, ents)


def dispatch_turn_end(g, p):
    """'At the end of your turn' triggers on your permanents."""
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_turn_end")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src}, ents)
            if g.winner is not None:
                return
    dispatch_any_turn_end(g, p)


def dispatch_turn_start(g, p):
    """'At the start of your turn' triggers on your permanents."""
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_turn_start")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src}, ents)


def dispatch_own_song(g, p, song=None):
    """'Whenever you play a song' watchers on your own permanents
    (P.J. Pete - Caught Up in the Music). The mirror of
    dispatch_opponent_song."""
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_song_played")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src, "song": song}, ents)
            if g.winner is not None:
                return


def dispatch_opponent_song(g, p):
    """'Whenever an opponent plays a song' watchers on p's permanents."""
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_opponent_song")
        if ents:
            _run(g, p, {"card": src.card,
                        "char": src if _obj_is_char(src) else None,
                        "source": src}, ents)


def dispatch_move(g, ch, loc):
    """Movement watchers, fired from abilities.on_move.

    "on_move_self" sits on the moving character (Goofy - Set for Adventure);
    "on_move_here" sits on the destination location (Graveyard of Christmas
    Future, The Bitterwood).
    """
    p = ch.owner
    ents = entries_for(ch.card.name, "on_move_self")
    if ents:
        _run(g, p, {"card": ch.card, "char": ch, "source": ch, "loc": loc},
             ents)
    ents = entries_for(loc.card.name, "on_move_here")
    for e in ents:
        minstr = e.get("moved_min_strength")
        if minstr is not None and g.eff_strength(ch) < minstr:
            continue
        mcls = e.get("moved_classification")
        if mcls and not has_classification(g, ch, mcls):
            continue
        _run(g, p, {"card": loc.card, "char": ch, "source": loc, "loc": loc},
             [e])
        if g.winner is not None:
            return


def dispatch_challenge_at_location(g, attacker, defender):
    """Location watchers for challenges happening at that location:
    "whenever a character here challenges" (Beast's Castle - Winter Gardens)
    and "whenever a character is challenged while here" (Pizza Planet)."""
    for loc_uid, trig, who in ((getattr(attacker, "location", None),
                                "on_challenge_from_here", attacker),
                               (getattr(defender, "location", None),
                                "on_challenged_here", defender)):
        if loc_uid is None:
            continue
        loc = g.locs.get(loc_uid)
        if loc is None:
            continue
        ents = entries_for(loc.card.name, trig)
        if ents:
            _run(g, loc.owner,
                 {"card": loc.card, "char": who, "source": loc, "loc": loc},
                 ents)
            if g.winner is not None:
                return


def dispatch_banishes_in_challenge(g, attacker, defender):
    """'Whenever this character banishes another character in a challenge'
    (Raya - Headstrong)."""
    ents = list(entries_for(attacker.card.name, "on_banishes_in_challenge")) \
        + granted_entries(g, attacker, "on_banishes_in_challenge")
    if ents:
        _run(g, attacker.owner,
             {"card": attacker.card, "char": defender, "source": attacker},
             ents)
    dispatch_ally_banishes_in_challenge(g, attacker, defender)


def dispatch_challenged_banished(g, defender, attacker):
    """'When this character is challenged and banished' (Bellwether)."""
    ents = entries_for(defender.card.name, "on_challenged_banished")
    if ents:
        _run(g, defender.owner,
             {"card": defender.card, "char": attacker, "source": defender},
             ents)


def dispatch_opposing_challenge(g, attacker):
    """'Whenever an opposing character challenges' watchers, on the
    non-attacking side (Merida - Gifted Archer FIERCE PROTECTION)."""
    for p in g.opponents(attacker.owner):
        for src in list(g.my_chars(p)):
            ents = entries_for(src.card.name, "on_opposing_challenge")
            if not ents:
                continue
            _run(g, p, {"card": src.card, "char": attacker, "source": src}, ents)
            if g.winner is not None:
                return


def dispatch_chosen_by_opponent(g, ch):
    """'Whenever an opponent chooses this character for an action or ability'
    (Flynn Rider - High-Climbing Rogue WE CAN WORK THIS OUT).

    Hooked into abilities._best_opp_char, the single chokepoint every "chosen
    opposing character" effect goes through in both the hand-written Python
    abilities and the schema."""
    ents = entries_for(ch.card.name, "on_chosen_by_opponent")
    if ents:
        _run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch}, ents)


def dispatch_banish(g, ch, cause="damage"):
    """'When this character is banished' triggers. Called from
    abilities.on_banish, by which point the character is already off the
    board, so conditions read the post-banish state."""
    ents = list(entries_for(ch.card.name, "on_banish")) \
        + granted_entries(g, ch, "on_banish") \
        + static_granted(g, ch, "on_banish")  # Flotsam - Ursula's "Baby"
    if ents:
        _run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch,
                           "cause": cause}, ents)


def dispatch_ally_quest(g, quester):
    """'Whenever one of your <classification> characters quests' watchers on
    your own board. ctx["char"] is the quester, so effects can read it."""
    p = quester.owner
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        ents = entries_for(src.card.name, "on_ally_quest")
        for e in ents:
            want = e.get("quester_classification")
            if want and want not in quester.card.classifications:
                continue
            wink = e.get("quester_ink")
            if wink and wink not in quester.card.ink_types:
                continue
            minstr = e.get("quester_min_strength")
            if minstr is not None and g.eff_strength(quester) < minstr:
                continue
            qf = e.get("quester_filter")              # generic (Sets 1-8)
            if qf and not _matches(g, quester, qf):
                continue
            if not e.get("include_self") \
                    and getattr(src, "uid", None) == quester.uid:
                continue
            _run(g, p, {"card": src.card, "char": quester, "source": src},
                 [e])
            if g.winner is not None:
                return


def dispatch_quest(g, ch):
    ents = list(entries_for(ch.card.name, "on_quest")) \
        + granted_entries(g, ch, "on_quest")      # Wisdom of the Willow
    if ents:
        _run(g, ch.owner, {"card": ch.card, "char": ch}, ents)
    dispatch_quest_here(g, ch)
    dispatch_opponent_quest(g, ch)


def note_card_under(g, p, obj):
    """Record that a card was put under a permanent this turn. Read by
    put_card_under_this_turn; kept separate from the watcher dispatch so it
    also fires for non-Boost sources."""
    g.turn_flags.add(("under_this_turn", p))
    uid = getattr(obj, "uid", None)
    if uid is not None:
        g.turn_flags.add(("under_this_turn", uid))


def dispatch_banished_here(g, ch, cause=None):
    """'Whenever a character is banished while here' on the location the
    character was at (Motunui - Island Paradise)."""
    loc = g.locs.get(getattr(ch, "location", None))
    if loc is None:
        return
    ents = entries_for(loc.card.name, "on_banished_here")
    if ents:
        _run(g, loc.owner, {"card": loc.card, "char": ch, "source": loc,
                            "loc": loc, "cause": cause}, ents)


def dispatch_ally_banished(g, ch, cause="damage"):
    """'Whenever one of your OTHER characters is banished' watchers
    (Donald Duck - Fred Honeywell WELL WISHES). ctx["char"] is the banished
    character, so effects can scale on what was under it."""
    p = ch.owner
    # engine.banish_char removes the character before dispatching, so a
    # watcher that includes itself has to be considered separately -- it is
    # no longer in g.my_chars.
    watchers = list(g.my_chars(p)) + list(g.items[p]) \
        + list(g.my_locs(p)) + [ch]              # Phantasmal River
    for src in watchers:
        ents = entries_for(src.card.name, "on_ally_banished")
        for e in ents:
            # "one of your OTHER characters" is the default; entries that say
            # "a <classification> character" may include the source itself.
            if src.uid == ch.uid and not e.get("include_self"):
                continue
            if src is ch and not e.get("include_self"):
                continue
            want = e.get("banished_classification")
            if want and want not in ch.card.classifications:
                continue
            bf = e.get("banished_filter")       # generic (Sets 1-8 cards)
            if bf and not _matches(g, ch, bf):
                continue
            # Minnie Mouse - Amethyst Champion: "other Amethyst characters"
            wink = e.get("banished_ink")
            if wink and wink not in ch.card.ink_types:
                continue
            mc = e.get("banished_max_cost")
            if mc is not None and ch.card.cost > mc:
                continue
            _run(g, p, {"card": src.card, "char": ch, "source": src,
                        "cause": cause}, [e])
            if g.winner is not None:
                return
    # "whenever an opposing character is banished", watched from the far side
    for opp in g.opponents(p):
        for src in list(g.my_chars(opp)) + list(g.items[opp]) + list(g.my_locs(opp)):
            ents = entries_for(src.card.name, "on_opposing_banished")
            for e in ents:
                want = e.get("banished_classification")
                if want and want not in ch.card.classifications:
                    continue
                bf = e.get("banished_filter")
                if bf and not _matches(g, ch, bf):
                    continue
                mc = e.get("banished_max_cost")
                if mc is not None and ch.card.cost > mc:
                    continue
                _run(g, opp, {"card": src.card, "char": ch, "source": src,
                              "cause": cause}, [e])
                if g.winner is not None:
                    return


def dispatch_location_banished(g, loc):
    """'When this location is banished' (Leviathan's Lair)."""
    ents = entries_for(loc.card.name, "on_banish")
    if ents:
        _run(g, loc.owner,
             {"card": loc.card, "loc": loc, "source": loc}, ents)
    dispatch_own_location_banished(g, loc)   # Triton - Young Prince


def note_move_discount_used(g, ch):
    used = getattr(g, "use_counts", None)
    if used is None:
        used = g.use_counts = {}
    key = ("move_disc", ch.uid)
    used[key] = used.get(key, 0) + 1


def dispatch_card_under(g, p, obj, via_boost):
    """'Whenever you put a card under this character' (Little John) and
    'whenever you use the Boost ability of a character' (Donald Duck - Fred
    Honeywell). Called from the single place cards go under a permanent."""
    ents = entries_for(obj.card.name, "on_card_under_self")
    if ents:
        _run(g, p, {"card": obj.card,
                    "char": obj if _obj_is_char(obj) else None,
                    "source": obj}, ents)
    # watchers that fire on any card going under one of your permanents,
    # not only on a Boost activation (Ares - God of War)
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
        for e in entries_for(src.card.name, "on_any_card_under"):
            if getattr(src, "uid", None) == getattr(obj, "uid", None) \
                    and not e.get("include_self"):
                continue
            if e.get("characters_only") and not _obj_is_char(obj):
                continue
            _run(g, p, {"card": src.card, "char": obj, "source": src}, [e])
            if g.winner is not None:
                return
    if not via_boost:
        return
    for src in list(g.my_chars(p)) + list(g.items[p]):
        if src.uid == obj.uid:
            continue
        ents = entries_for(src.card.name, "on_boost_used")
        if ents:
            _run(g, p, {"card": src.card, "char": obj, "source": src}, ents)


def dispatch_ally_challenges(g, attacker, defender):
    """'Whenever one of your characters challenges another character'
    watchers on your own board (Shere Khan - Menacing Predator, Queen of
    Hearts - Sensing Weakness, Goliath - Guardian of Castle Wyvern).

    ctx["char"] is the defender, so effects can read what was challenged.
    """
    p = attacker.owner
    for src in list(g.my_chars(p)):
        ents = entries_for(src.card.name, "on_ally_challenges")
        for e in ents:
            want = e.get("attacker_classification")
            if want and want not in attacker.card.classifications:
                continue
            af = e.get("attacker_filter")
            if af and not _matches(g, attacker, af):
                continue
            if e.get("include_self") is False and src.uid == attacker.uid:
                continue
            _run(g, p, {"card": src.card, "char": defender, "source": src,
                        "attacker": attacker}, [e])
            if g.winner is not None:
                return


def dispatch_challenges(g, attacker, defender=None):
    """'Whenever this character challenges another character'
    (Captain Hook - Conniving Pirate)."""
    ents = list(entries_for(attacker.card.name, "on_challenges")) \
        + granted_entries(g, attacker, "on_challenges")
    for e in ents:
        # "challenges a character with N Strength or less" gates on the
        # defender (Brom Bones - Burly Bully).
        cap = e.get("defender_max_strength")
        if cap is not None:
            if defender is None or g.eff_strength(defender) > cap:
                continue
        _run(g, attacker.owner,
             {"card": attacker.card, "char": attacker, "source": attacker,
              "defender": defender}, [e])
        consume_granted(g, e)
        if g.winner is not None:
            return


def dispatch_challenge_damage_dealt(g, attacker, defender, amount):
    """'Whenever this character deals damage to another character in a
    challenge' watchers on the attacker (Mulan - Elite Archer TRIPLE SHOT).
    ctx["char"] is the character that was hit; the amount is passed through
    so an effect can mirror it."""
    if amount <= 0:
        return
    ents = entries_for(attacker.card.name, "on_challenge_damage_dealt")
    if not ents:
        return
    _run(g, attacker.owner,
         {"card": attacker.card, "char": defender, "source": attacker,
          "damage_amount": amount}, ents)


def note_ink(g, p):
    """Record an ink play: the first uses the normal once-per-turn ink,
    later ones use an extra allowance."""
    if "inked" in g.turn_flags:
        used = sum(1 for f in g.turn_flags if isinstance(f, tuple)
                   and len(f) == 2 and f[0] == "inked_extra")
        g.turn_flags.add(("inked_extra", used))


def dispatch_challenger_banished(g, attacker, defender):
    """'When this character challenges and is banished' (Prince Phillip -
    Dragonslayer). ctx["char"] is the challenged character."""
    if not (_on(g, "on_challenger_banished")):
        return
    ents = _E(attacker.card.name, "on_challenger_banished")
    if ents:
        _run(g, attacker.owner,
               {"card": attacker.card, "char": defender, "source": attacker},
               ents)


def dispatch_ally_sing(g, p, singer, song):
    """'Whenever one of your characters sings a song' watchers (Pepa
    Madrigal - Sensitive Sister, Isabela - In the Moment, Dolores - Within
    Earshot)."""
    if not (_on(g, "on_ally_sing")):
        return
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_ally_sing")
        if ents:
            _run(g, p, {"card": src.card, "char": singer, "source": src,
                          "song": song}, ents)


def note_rfd(g, p, card):
    """A card went from your discard to your hand by an effect; 'whenever
    you return a <X> card from your discard to your hand' watchers (Fix-It
    Felix, Jr. - Pint-Sized Hero)."""
    if not (_on(g, "on_rfd")):
        return
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_rfd")
        for e in ents:
            if not _card_matches(card, e.get("returned_filter")):
                continue
            _run(g, p, {"card": src.card, "char": src, "source": src,
                          "returned_card": card}, [e])


def pre_challenge(g, attacker, defender):
    """'Whenever a character of yours is challenged' effects that must apply
    before damage (Tiana - Restaurant Owner)."""
    if not (_on(g, "on_ally_challenged_pre") or _on(g, "challenges_this_turn_exactly")):
        return
    k = max([f[2] for f in g.turn_flags if isinstance(f, tuple) and len(f) == 3
             and f[0] == "chal_n" and f[1] == attacker.owner] or [0])
    g.turn_flags.add(("chal_n", attacker.owner, k + 1))     # Fa Zhou - War Hero
    q = defender.owner
    for src in list(g.my_chars(q)):
        ents = _E(src.card.name, "on_ally_challenged_pre")
        if ents:
            _run(g, q, {"card": src.card, "char": attacker, "source": src},
                   ents)


def after_action(g, p, card):
    for f in [f for f in g.turn_flags if isinstance(f, tuple) and len(f) == 2
              and f[0] == "vanish"]:
        g.turn_flags.discard(f)
        ch = g.chars.get(f[1])
        if ch is not None:
            g.emit(f"Vanish: {ch.card.base_name} is banished")
            g.banish_char(ch, cause="effect")
    if ("action_to_ink", p, card.name) in g.turn_flags:
        g.turn_flags.discard(("action_to_ink", p, card.name))
        pl = g.players[p]
        if card in pl.discard:
            pl.discard.remove(card)
            _ink_facedown(g, p, card)


def dispatch_card_played(g, p, card, obj=None):
    """'Whenever you play a card' (Genie - Wonderful Trickster); the card
    just played doesn't see itself."""
    if not (_on(g, "on_play_card") or _on(g, "on_opponent_play_character")):
        return
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_play_card")
        if ents and src is not obj:
            _run(g, p, {"card": src.card, "char": src, "source": src,
                          "played_card": card}, ents)
    if card.is_character and obj is not None:        # Queen of Hearts - UB
        for q in g.opponents(p):
            for src in list(g.my_chars(q)):
                ents = _E(src.card.name, "on_opponent_play_character")
                if ents:
                    _run(g, q, {"card": src.card, "char": obj, "source": src},
                           ents)


def start_of_turn_from_discard(g, p):
    """'At the start of your turn, if this card is in your discard' (Lilo -
    Escape Artist)."""
    if not (_on(g, "on_turn_start_in_discard")):
        return
    for card in list(g.players[p].discard):
        ents = _E(card.name, "on_turn_start_in_discard")
        if ents:
            _run(g, p, {"card": card, "char": None, "source": None}, ents)


def note_inked(g, p):
    if not (_on(g, "inked_this_turn_exactly") or _on(g, "inked_this_turn")):
        return
    g.turn_flags.add(("inked_n", p, _ink_count(g, p) + 1))


def _ink_count(g, p):
    return max([f[2] for f in g.turn_flags if isinstance(f, tuple)
                and len(f) == 3 and f[0] == "inked_n" and f[1] == p] or [0])


def dispatch_support_chosen(g, supporter, target):
    """'Whenever one of your characters is chosen for Support' (Prince
    Phillip - Gallant Defender). ctx["char"] is the supported one."""
    if not (_on(g, "on_support_chosen")):
        return
    p = target.owner
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_support_chosen")
        if ents:
            _run(g, p, {"card": src.card, "char": target, "source": src}, ents)


def dispatch_banishes_from_here(g, attacker, defender):
    """'Whenever a character banishes another character in a challenge while
    here' on the attacker's location (Thebes - The Big Olive)."""
    if not (_on(g, "on_banish_from_here")):
        return
    loc = g.locs.get(attacker.location) if attacker.location is not None else None
    if loc is None:
        return
    ents = _E(loc.card.name, "on_banish_from_here")
    if ents:
        _run(g, loc.owner, {"card": loc.card, "char": attacker, "source": loc},
               ents)


def dispatch_own_location_banished(g, loc):
    """'Whenever one of your locations is banished' (Triton - Young
    Prince)."""
    if not (_on(g, "on_own_location_banished")):
        return
    p = loc.owner
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_own_location_banished")
        if ents:
            _run(g, p, {"card": src.card, "char": src, "source": src,
                          "loc": loc}, ents)


def dispatch_own_item_banished(g, item):
    """'Whenever one of your items is banished' (Tinker Bell - Very Clever
    Fairy). ctx["item"] is the banished item."""
    if not (_on(g, "on_own_item_banished")):
        return
    p = item.owner
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = _E(src.card.name, "on_own_item_banished")
        if ents:
            _run(g, p, {"card": src.card,
                          "char": src if _obj_is_char(src) else None,
                          "source": src, "item": item}, ents)


def dispatch_challenged_banished_here(g, defender, attacker):
    """'Whenever a character is challenged and banished while here' on the
    defender's location (Kuzco's Palace). Also counts challenge banishes
    per owner for Namaari - Resolute Daughter."""
    if not (_on(g, "on_challenged_banished_here") or _on(g, "opp_banished_in_challenge")):
        return
    k = sum(1 for f in g.turn_flags if isinstance(f, tuple) and len(f) == 3
            and f[0] == "chal_banished" and f[1] == defender.owner)
    g.turn_flags.add(("chal_banished", defender.owner, k + 1))
    loc = g.locs.get(defender.location) if defender.location is not None else None
    if loc is None:
        return
    ents = _E(loc.card.name, "on_challenged_banished_here")
    if ents:
        _run(g, loc.owner, {"card": loc.card, "char": attacker, "source": loc},
               ents)


def dispatch_draw(g, p):
    """'Whenever you draw a card' watchers (Jafar - Striking Illusionist,
    Maleficent - Mistress of All Evil), once per card drawn."""
    if not (_on(g, "on_draw") or _on(g, "on_opponent_draw")):
        return
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = _E(src.card.name, "on_draw")
        if ents:
            _run(g, p, {"card": src.card,
                          "char": src if _obj_is_char(src) else None,
                          "source": src}, ents)
    for q in g.opponents(p):
        for src in list(g.my_chars(q)):
            ents = _E(src.card.name, "on_opponent_draw")
            if ents:
                _run(g, q, {"card": src.card, "char": src, "source": src},
                       ents)


def note_returned(g, ch):
    """A character went from play to its owner's hand. 'Whenever one of your
    other characters is returned to your hand from play' watchers (Merlin -
    Shapeshifter). Fired by the schema return effects."""
    if not (_on(g, "on_ally_returned") or _on(g, "on_opposing_returned")):
        return
    if _obj_is_char(ch):
        for src in list(g.my_chars(ch.owner)):
            if src.uid == ch.uid:
                continue
            ents = _E(src.card.name, "on_ally_returned")
            if ents:
                _run(g, ch.owner, {"card": src.card, "char": ch, "source": src},
                       ents)
    for q in g.opponents(ch.owner):          # Maleficent's Staff
        for src in _all_perms(g, q):
            ents = _E(src.card.name, "on_opposing_returned")
            if ents:
                _run(g, q, {"card": src.card,
                              "char": src if _obj_is_char(src) else None,
                              "source": src}, ents)


def dispatch_readied(g, chars):
    """'Whenever you ready this character' (Christopher Robin - Adventurer),
    fired for the characters the ready step readied."""
    if not (_on(g, "on_ready_self")):
        return
    for ch in chars:
        if ch.uid not in g.chars:
            continue
        ents = _E(ch.card.name, "on_ready_self")
        if ents:
            _run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch},
                   ents)


def dispatch_damaged(g, ch, amount=1):
    """'Whenever an opposing character is damaged' watchers (Beast -
    Relentless) and 'whenever this character is dealt damage' (Hydra).
    Called after damage lands, from deal_damage and from challenge damage."""
    if not (_on(g, "on_self_damaged") or _on(g, "on_opposing_damaged") or _on(g, "on_ally_damaged")):
        return
    depth = getattr(g, "_dmg_depth", 0)
    if depth > 12:                       # safety net for trigger loops
        return
    g._dmg_depth = depth + 1
    try:
        _dispatch_damaged(g, ch, amount)
    finally:
        g._dmg_depth = depth


def _dispatch_damaged(g, ch, amount):
    for src in list(g.my_chars(ch.owner)):
        ents = _E(src.card.name, "on_ally_damaged")
        for e in ents:
            if _char_matches(g, ch, e.get("damaged_filter")):
                _run(g, ch.owner, {"card": src.card, "char": ch, "source": src},
                       [e])
    ents = _E(ch.card.name, "on_self_damaged")
    if ents:
        _run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch,
                             "damage_amount": amount}, ents)
    for q in g.opponents(ch.owner):
        for src in list(g.my_chars(q)):
            ents = _E(src.card.name, "on_opposing_damaged")
            if ents:
                _run(g, q, {"card": src.card, "char": ch, "source": src},
                       ents)


def dispatch_discard_watchers(g, p, card):
    """'Whenever your opponent discards' watchers (Prince John - Greediest
    of All) and 'whenever you discard a card' (Sheriff of Nottingham), one
    call per card."""
    if not (_on(g, "on_you_discard") or _on(g, "on_opponent_discard")):
        return
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = _E(src.card.name, "on_you_discard")
        if ents:
            _run(g, p, {"card": src.card,
                          "char": src if _obj_is_char(src) else None,
                          "source": src}, ents)
    for q in g.opponents(p):
        for src in list(g.my_chars(q)) + list(g.items[q]):
            ents = _E(src.card.name, "on_opponent_discard")
            if ents:
                _run(g, q, {"card": src.card,
                              "char": src if _obj_is_char(src) else None,
                              "source": src}, ents)


# Bound at the bottom: these modules import schema themselves.
from .. import abilities  # noqa: E402
