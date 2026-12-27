"""Static (continuous) abilities, read by the engine and the derived-stat
functions rather than triggered: stat and keyword auras, cost changes and
alternate costs, challenge and quest restrictions, damage protection, shift
rules, inkwell rules.
"""
from ..memo import memoized
from .entries import entries_for
from .gate import _all_perms, _names_static, _on, _SE, _statics
from .core import (
    _card_matches, _char_matches, _live, _matches, _obj_is_char,
    check_condition, has_classification, has_singer, static_holders,
    static_opp_chars, static_opp_locs,
)
from .activated import activated_entries


def alt_cost_available(g, p, card):
    """Is an alternate 'put a card from your discard on the bottom to play
    this for free' cost payable right now (Hand-in-the-Box)?"""
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "play_free_via_bottom":
            continue
        pool = [c for c in g.players[p].discard
                if _card_matches(c, eff.get("filter"))]
        if len(pool) >= eff.get("count", 1):
            return eff
    return item_alt_cost_available(g, p, card)


def pay_alt_cost(g, p, card, eff):
    if eff.get("type") != "play_free_via_bottom":
        return pay_item_alt_cost(g, p, card, eff)
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    for c in pool[:eff.get("count", 1)]:
        pl.discard.remove(c)
        pl.deck.insert(0, c)
    g.emit(f"schema: bottoms {eff.get('count', 1)} card(s) to play "
           f"{card.name} free")


def static_free_discount(g, p, card):
    """Conditional self-discounts on playing this card, expressed as static
    entries so the existing play_cost / static_discount path handles them.

    "play_free_if" waives the whole cost; "play_cost_reduction" takes a fixed
    amount off (Christopher Robin UNDERDOG). Returns the total ink discount.
    """
    total = cost_reduction_class(g, p, card)
    ctx = {"card": card, "char": None}
    # reductions granted by your permanents to cards with a name
    for src in list(static_holders(g).chars[p]) \
            + list(static_holders(g).items[p]) \
            + list(static_holders(g).locs[p]):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "team_cost_reduction" \
                    and card.base_name == eff.get("name"):
                total += eff.get("amount", 1)
    for e in entries_for(card.name, "static"):
        t = e.get("effect", {}).get("type")
        if t not in ("play_free_if", "play_cost_reduction"):
            continue
        if not check_condition(g, p, ctx, e.get("condition")):
            continue
        if t == "play_free_if":
            total += card.cost
            continue
        amount = e["effect"].get("amount", 1)
        per = e["effect"].get("per")
        if per == "classification_in_discard":
            want = e["effect"].get("classification")
            amount *= sum(1 for c in g.players[p].discard
                          if want in c.classifications)
        elif per == "your_characters":           # Jumba Jookiba
            amount *= len(list(g.my_chars(p)))
        elif per == "exerted_characters":        # Eeyore - In the Way
            amount *= sum(1 for c in g.chars.values() if c.exerted)
        elif per == "inkwell_cards":             # Gramma Tala
            amount *= g.players[p].ink_total
        elif per == "card_type_in_discard":
            want = {"card_type": e["effect"].get("card_type")}
            amount *= sum(1 for c in g.players[p].discard
                          if _card_matches(c, want))
        elif per:
            amount *= cost_per(g, p, per, e["effect"])
        total += amount
    return min(total, card.cost)


def modal_options(g, p, card_name, trigger="on_play"):
    """Legal mode indices for a card's modal ability, or None if it has none.

    Only modes that could actually do something are offered: an unusable mode
    is not a real decision and would only dilute the search.
    """
    for e in entries_for(card_name, trigger):
        eff = e.get("effect") or {}
        opts = eff.get("options")
        if not opts:
            continue
        # "choose both instead" is not a decision, so do not branch on it
        if eff.get("both_if") is not None \
                and check_condition(g, p, {}, eff["both_if"]):
            return [0]
        live = [i for i, o in enumerate(opts)
                if check_condition(g, p, {}, o.get("condition"))
                and _option_actionable(g, p, o)]
        return live or [0]
    return None


def _option_actionable(g, p, o):
    """Could this option affect anything right now?"""
    if o.get("type") not in ("banish_chosen", "exert_chosen", "deal_damage"):
        return True
    return abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, o.get("filter")),
        notify=False) is not None


def global_no_rush(g):
    """Is a 'all characters lose Rush and can't gain Rush' static in play
    (Flash - Efficient Clerk)? Applies to both sides."""
    for c in static_holders(g).all_chars:
        for e in entries_for(c.card.name, "static"):
            if e.get("effect", {}).get("type") == "global_lose_rush":
                return True
    return False


def stone_by_day_suppressed(g, ch):
    """Angela - Night Warrior ETERNAL NIGHT: your Gargoyle characters lose
    the Stone by Day ability."""
    if not has_classification(g, ch, "Gargoyle"):
        return False
    for c in static_holders(g).chars[ch.owner]:
        for e in entries_for(c.card.name, "static"):
            if e.get("effect", {}).get("type") == "suppress_stone_by_day":
                return True
    return False


def opposing_aura_stat(g, ch, stat):
    """Stat change applied to this character by an OPPOSING permanent
    (Don Karnage - Debonair Pirate SO SUAVE: while exerted, each opposing
    damaged character gets -1 Lore)."""
    total = 0
    srcs = static_opp_chars(g, ch.owner)
    if _on(g, "exerted_char_here"):       # Ursula's Garden (a location)
        srcs = list(srcs) + list(static_opp_locs(g, ch.owner))
    for src in srcs:
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "opposing_aura_stat" \
                    or eff.get("stat") != stat:
                continue
            if not _char_matches(g, ch, eff.get("filter")):
                continue
            if check_condition(g, src.owner,
                               {"card": src.card,
                                "char": src if _obj_is_char(src) else None,
                                "source": src},
                               e.get("condition")):
                amt = eff.get("amount", 0)
                if eff.get("per") == "your_locations":   # Triton - Champion
                    amt *= len(list(g.my_locs(src.owner)))
                total += amt
    return total


def item_location_will_aura(g, loc):
    """Willpower your items give your locations of a classification
    (Hyperia City Express STYLISH CONVENIENCE: your Hyperia City locations
    get +2 Willpower)."""
    total = 0
    for it in static_holders(g).items[loc.owner]:
        for e in entries_for(it.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "location_will_aura":
                continue
            want = eff.get("classification")
            if want and want not in loc.card.classifications:
                continue
            total += eff.get("amount", 0)
    return total


def item_has_ward(g, it):
    """Leaning Tower of Cheese-a EXTRA CHEESY: while you have 4 items named
    Leaning Tower of Cheese-a in play, your items gain Ward."""
    if items_unchoosable(g, it.owner):      # Aurora - Lore Guardian
        return True
    for src in static_holders(g).items[it.owner]:
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "items_ward_if_count":
                continue
            n = sum(1 for i in g.items[it.owner]
                    if i.card.name == eff.get("name"))
            if n >= eff.get("count", 4):
                return True
    return False


def opposing_enters_damage(g, p, card):
    """Damage an entering character takes from an OPPOSING static (Lady
    Tremaine - Scornful Snob: opposing characters with Singer enter play
    with 1 damage)."""
    total = 0
    for src in static_opp_chars(g, p):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "opposing_enters_damage":
                continue
            if eff.get("singer") and card.kw("Singer") is None:
                continue
            total += eff.get("amount", 1)
    return total


def location_aura_keyword(g, ch, kw):
    """A keyword characters gain while at a location (The Beanstalk:
    Evasive)."""
    loc = g.locs.get(ch.location) if ch.location is not None else None
    if loc is None:
        return False
    return any(e.get("effect", {}).get("type") == "location_aura_keyword"
               and e["effect"].get("keyword", "").lower() == kw.lower()
               for e in entries_for(loc.card.name, "static"))


def protected_here(g, ch):
    """Characters can't be challenged while here (Khan Industries)."""
    loc = g.locs.get(ch.location) if ch.location is not None else None
    if loc is None:
        return False
    return any(e.get("effect", {}).get("type") == "protect_here"
               for e in entries_for(loc.card.name, "static"))


def drop_bonus_card(card):
    """Does this card care whether an ink drop paid for it? Used to offer a
    'pay with a drop' variant of its play action."""
    for e in entries_for(card.name, "on_play"):
        c = e.get("condition") or {}
        if c.get("type") == "paid_with_ink_drop":
            return True
        eff = e.get("effect") or {}
        if (eff.get("if") or {}).get("type") == "paid_with_ink_drop" \
                or (eff.get("count_if") or {}).get("type") == "paid_with_ink_drop" \
                or (eff.get("upgrade_if") or {}).get("type") == "paid_with_ink_drop":
            return True
    return False


def play_requirement_met(g, p, card):
    """'You can't play this character unless ...' (Clawhauser)."""
    for e in entries_for(card.name, "static"):
        if e.get("effect", {}).get("type") != "play_only_if":
            continue
        if not check_condition(g, p, {"card": card, "char": None},
                               e.get("condition")):
            return False
    return True


def accepts_any_shift(g, ch):
    """Morph - Little Imitator ADVANCED MIMICRY: you can shift any character
    on top of this character."""
    return any(e.get("effect", {}).get("type") == "shift_any_onto"
               for e in entries_for(ch.card.name, "static"))


def shift_onto_discount(g, base):
    """Belle - Always Reading DREAMING OF MORE: you pay 1 Ink less to shift a
    character on top of this character."""
    if base is None:
        return 0
    return sum(e["effect"].get("amount", 1)
               for e in entries_for(base.card.name, "static")
               if e.get("effect", {}).get("type") == "shift_onto_discount")


def alt_shift_available(g, p, card):
    """Maleficent & Diablo FOOLS!: 5 character cards in your discard."""
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") == "alt_shift_bottom_discard":
            n = sum(1 for c in g.players[p].discard
                    if _card_matches(c, eff.get("filter")))
            return n >= eff.get("count", 5)
    return False


def pay_alt_shift(g, p, card):
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "alt_shift_bottom_discard":
            continue
        pl = g.players[p]
        pool = sorted([c for c in pl.discard if _card_matches(c, eff.get("filter"))],
                      key=lambda c: c.cost)[:eff.get("count", 5)]
        for c in pool:
            pl.discard.remove(c)
            pl.deck.insert(0, c)
        g.emit(f"schema: bottoms {len(pool)} card(s) to shift {card.name} free")
        return


def allows_discard_play(g, p):
    """The Horned King CAULDRON'S POWER: while this character is exerted,
    you may play characters from your discard (they enter exerted)."""
    for c in g.my_chars(p):
        if not c.exerted:
            continue
        if any(e.get("effect", {}).get("type") == "play_from_discard_while_exerted"
               for e in entries_for(c.card.name, "static")):
            return True
    return False


def opponent_has_siphon(g, p):
    """Does p's opponent control a 'whenever an opposing character quests,
    ... unless their player pays' watcher (Source of the Vine)?"""
    for q in g.opponents(p):
        for src in list(g.my_chars(q)) + list(g.items[q]) + list(g.my_locs(q)):
            for e in entries_for(src.card.name, "on_opponent_quest"):
                if (e.get("effect") or {}).get("type") == "siphon":
                    return True
    return False


def top_card_faceup(g, p):
    """Does player p play with the top card of their deck faceup (an
    opposing Roz - Always Watching)?"""
    for src in static_opp_chars(g, p):
        for e in entries_for(src.card.name, "static"):
            if e.get("effect", {}).get("type") == "opp_top_faceup":
                return True
    return False


def can_quest_wet(g, ch):
    """This character can quest the turn he's played (Dash Parr - Lava
    Runner RECORD TIME)."""
    return static_self_keyword(g, ch, "quest_when_wet")


def blocks_quest_only(g, ch):
    """'This character can't quest unless ...' (Monterey Jack - Hypnotized
    by Cheese), or an opposing permanent forbids it (Mother Gothel -
    Selfish Manipulator)."""
    if opponents_cant_quest(g, ch):
        return True
    for e in entries_for(ch.card.name, "static"):
        if e.get("effect", {}).get("type") != "no_quest_unless":
            continue
        if not check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                               e.get("condition")):
            return True
    return False


def location_protected_from(g, loc, attacker):
    """Club Door COOL CATS ONLY: your locations can't be challenged by
    characters with cost N or less."""
    for it in static_holders(g).items[loc.owner]:
        for e in entries_for(it.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "locations_protected_from_cost" \
                    and attacker.card.cost <= eff.get("max_cost", 2):
                return True
    return False


def contained(g, ch):
    """Containment Unit GOT YOU NOW: this character can't challenge or quest
    while the item that chose it is in play."""
    for e in g.effects:
        if e["kind"] == "contained" and e["target"] == ch.uid:
            if any(i.uid == e.get("source_uid") for pl in range(g.n)
                   for i in g.items[pl]):
                return True
    return False


def conditional_shift(g, p, card):
    """A Shift cost that exists only under a condition (Anna - Soothing
    Sister: Shift 0 if a card left a player's discard this turn).
    Returns the cost, or None."""
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") == "conditional_shift" and check_condition(
                g, p, {"card": card, "char": None}, e.get("condition")):
            return eff.get("amount", 0)
    return None


def opponent_forces_exerted_ink(g, p):
    """Is a card p puts into their inkwell forced to enter exerted (an
    opposing, exerted Daisy Duck - Paranormal Investigator)?"""
    for c in g.opp_chars(p):
        if c.exerted and any(e.get("effect", {}).get("type") == "opp_ink_enters_exerted"
                             for e in entries_for(c.card.name, "static")):
            return True
    return False


def item_granted_keyword(g, ch, kw):
    """A keyword granted to this character while a specific item stays in
    play (The Magic Feather NOW YOU CAN FLY!)."""
    for e in g.effects:
        if e["kind"] == "item_keyword" and e["target"] == ch.uid \
                and e.get("keyword") == kw:
            if any(i.uid == e.get("source_uid") for q in range(g.n) for i in g.items[q]):
                return True
    return False


def static_location_lore(g, loc):
    """Conditional Lore on a location (Paradise Falls QUITE A SIGHT)."""
    total = 0
    for e in entries_for(loc.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "static_location_lore":
            continue
        if not check_condition(g, loc.owner, {"card": loc.card, "loc": loc},
                               e.get("condition")):
            continue
        if eff.get("per") == "character_here":
            total += eff.get("amount", 0) * sum(
                1 for c in g.chars.values() if c.location == loc.uid)
        elif eff.get("per") == "cards_under":          # Phantasmal River
            total += eff.get("amount", 0) * len(loc.under)
        else:
            total += eff.get("amount", 0)
    return total


def static_location_keyword(g, loc, kw):
    """A keyword the location itself has right now.

    Two sources: the location's own static (Game Preserve), and an item
    attached to it while that item remains in play (Bunch Of Balloons).
    """
    for item_uid, loc_uid in list(getattr(g, "attachments", {}).items()):
        if loc_uid != loc.uid:
            continue
        item = next((i for pl in range(g.n) for i in g.items[pl]
                     if i.uid == item_uid), None)
        if item is None:
            # The item left play and the grant went with it. The entry is
            # left alone: this is a read (it may run in a frozen window, see
            # lorcana/memo.py), and uids are never reused, so a stale entry
            # can never match again.
            continue
        for e in entries_for(item.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "attached_location_keyword" \
                    and eff.get("keyword", "").lower() == kw.lower():
                return True
    for e in entries_for(loc.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "static_location_keyword":
            continue
        if eff.get("keyword", "").lower() != kw.lower():
            continue
        if check_condition(g, loc.owner, {"card": loc.card, "loc": loc},
                           e.get("condition")):
            return True
    return False


def location_free_move_for(g, loc, ch):
    """Does this character move to this location for free?
    (Pizza Planet: your Toy characters can move here for free.)"""
    for e in entries_for(loc.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "free_move_here":
            continue
        want = eff.get("classification")
        if want and want not in ch.card.classifications:
            continue
        if eff.get("name") and ch.card.base_name != eff["name"]:
            continue
        if eff.get("exerted_only") and not ch.exerted:   # Ring of Stones
            continue
        if ch.owner == loc.owner:
            return True
    return False


def static_enters_damage(card):
    """Damage a character enters play with (Zeus - Defiant God)."""
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") == "enters_with_damage":
            return eff.get("amount", 0)
    return 0


def static_enters_exerted(card):
    """Does this permanent enter play exerted? (Potato, Vine Pod)"""
    for e in entries_for(card.name, "static"):
        if e.get("effect", {}).get("type") == "enters_exerted":
            return True
    return False


def static_self_lore(g, ch):
    return static_self_stat(g, ch, "lore")


def static_self_stat(g, ch, stat):
    """Sum of conditional self-buffs on this character for one stat.

    "static_self_lore" is kept as an alias for stat == "lore" so entries
    already promoted into abilities_manual.json keep working.
    """
    total = 0
    aliases = {"static_self_stat"}
    if stat == "lore":
        aliases.add("static_self_lore")
    for e in entries_for(ch.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") not in aliases:
            continue
        if eff.get("type") == "static_self_stat" and eff.get("stat") != stat:
            continue
        if not check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                               e.get("condition")):
            continue
        if eff.get("per") == "cards_in_opponent_hands":
            total += eff.get("amount", 0) * sum(len(g.players[q].hand) for q in g.opponents(ch.owner))
        elif eff.get("per") == "cards_in_your_hand":      # Jafar - Keeper of Secrets
            total += eff.get("amount", 0) * len(g.players[ch.owner].hand)
        elif eff.get("per") == "other_singers":
            total += eff.get("amount", 0) * sum(
                1 for c in g.my_chars(ch.owner)
                if c.uid != ch.uid and has_singer(g, c))
        elif eff.get("per") == "distinct_items":
            total += eff.get("amount", 0) * len(
                {i.card.name for i in g.items[ch.owner]})
        elif eff.get("per") == "your_locations":
            total += eff.get("amount", 0) * len(list(g.my_locs(ch.owner)))
        elif eff.get("per") == "cards_under":
            total += eff.get("amount", 0) * (len(getattr(ch, "boosted", []))
                                             + len(getattr(ch, "under", [])))
        elif eff.get("per"):
            n = static_count(g, ch, eff["per"], eff)
            total += eff.get("amount", 0) * (n or 0)
        else:
            total += eff.get("amount", 0)
    return total


def strength_floor(g, ch):
    """Does a permanent you control stop this character's Strength being
    reduced below its printed value (Elisa Maza - Transformed Gargoyle)?"""
    for src in list(static_holders(g).chars[ch.owner]) \
            + list(static_holders(g).items[ch.owner]) \
            + list(static_holders(g).locs[ch.owner]):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "team_strength_floor":
                continue
            if check_condition(g, src.owner,
                               {"card": src.card,
                                "char": src if _obj_is_char(src) else None},
                               e.get("condition")):
                return True
    return False


def _team_no_ready(g, ch):
    """Mor'du ROOTED BY FEAR: your characters not named Mor'du can't ready
    at the start of your turn."""
    for src in static_holders(g).chars[ch.owner]:
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "team_no_ready_except" \
                    and ch.card.base_name != eff.get("name"):
                return True
    return False


def static_no_ready(g, ch):
    """Is this character prevented from readying right now?

    Distinct from the one-shot {"kind": "no_ready"} effect the engine already
    consumes at the ready step: this is a standing restriction re-evaluated
    every turn, so it must not be consumed.
    """
    if _team_no_ready(g, ch):
        return True
    for e in entries_for(ch.card.name, "static"):
        if e.get("effect", {}).get("type") != "static_no_ready":
            continue
        # Stone by Day ("can't ready with 3+ cards in hand") can be removed
        # from Gargoyles by Angela - Night Warrior ETERNAL NIGHT.
        if e.get("stone_by_day") and stone_by_day_suppressed(g, ch):
            continue
        if check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                           e.get("condition")):
            return True
    return False


def static_self_resist(g, ch):
    """Conditional Resist +N granted by a static entry (Omnidroid V.10)."""
    return static_self_stat(g, ch, "resist")


def shift_onto_names(card):
    """Extra base names this card may be shifted ONTO (Tod & Copper - Best of
    Friends shifts onto a character named Tod or Copper)."""
    out = []
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") == "shift_onto_names":
            out.extend(eff.get("names") or [])
    return out


def shift_aliases(card):
    """Extra base names this card counts as for Shift (Incrediboy SPOILER
    ALERT: 'also counts as being named Syndrome')."""
    out = []
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") == "shift_alias" and eff.get("name"):
            out.append(eff["name"])
    return out


def colocated_aura_stat(g, ch, stat):
    """Stat granted by a character standing at the same location
    (Carl Fredricksen & Russell OUTDOOR SKILLS). Applies to both sides --
    "all characters at that location" is not restricted to yours."""
    if ch.location is None:
        return 0
    total = 0
    for src in static_holders(g).all_chars:
        if src.location != ch.location:
            continue
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "colocated_aura_stat":
                continue
            if eff.get("stat") != stat:
                continue
            total += eff.get("amount", 0)
    return total


def colocated_aura_keyword(g, ch, kw):
    """Keyword granted by a character at the same location, both sides."""
    if ch.location is None:
        return False
    for src in static_holders(g).all_chars:
        if src.location != ch.location:
            continue
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "colocated_aura_keyword" \
                    and eff.get("keyword", "").lower() == kw.lower():
                return True
    return False


def location_aura_stat(g, ch, stat):
    """Stat bonus from the location this character is standing at
    (Hidden Cove REVITALIZING WATERS). Applies to either side's characters,
    matching the printed 'Characters get ... while here'."""
    if ch.location is None:
        return 0
    loc = g.locs.get(ch.location)
    if loc is None:
        return 0
    total = 0
    for e in entries_for(loc.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") == "location_aura_stat" and eff.get("stat") == stat:
            # Andy's Room: "while you have only 1 character here"
            if eff.get("only_if_alone") and sum(
                    1 for c in g.my_chars(loc.owner)
                    if c.location == loc.uid) != 1:
                continue
            if eff.get("own_only") and ch.owner != loc.owner:
                continue
            if eff.get("filter") and not _char_matches(g, ch, eff["filter"]):
                continue
            total += eff.get("amount", 0)
    return total


@memoized
def cannot_be_challenged(g, defender):
    """Is this character protected from being challenged by a permanent its
    controller has in play (Diablo - Stone Servant VILLAINOUS BOND), or by
    the location it is at (Khan Industries HIGH SECURITY)?"""
    if protected_here(g, defender):
        return True
    # Mother Will Protect You: "can't be challenged until ..."
    if (any(e["kind"] == "protected" and e["target"] == defender.uid
           for e in g.effects) if g.effects else False):
        return True
    # Boo - In Disguise: can't be challenged while you have an exerted Sulley
    for e in entries_for(defender.card.name, "static"):
        if e.get("effect", {}).get("type") == "self_protect_from_challenge" \
                and check_condition(g, defender.owner,
                                    {"card": defender.card, "char": defender},
                                    e.get("condition")):
            return True
    for src in list(static_holders(g).chars[defender.owner]) \
            + list(static_holders(g).items[defender.owner]):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "protect_from_challenge":
                continue
            want = eff.get("classification")
            if want and not has_classification(g, defender, want):
                continue
            if check_condition(g, src.owner,
                               {"card": src.card,
                                "char": src if _obj_is_char(src) else None},
                               e.get("condition")):
                return True
    return False


def must_be_chosen(g, p):
    """A character an opponent must target if able
    (John Smith - Undaunted Protector). Returns the character or None."""
    for src in static_opp_chars(g, p):
        for e in entries_for(src.card.name, "static"):
            if e.get("effect", {}).get("type") != "must_be_chosen":
                continue
            if check_condition(g, src.owner,
                               {"card": src.card, "char": src},
                               e.get("condition")):
                return src
    return None


def challenge_limit(g, p):
    """Cap on how many of your characters may challenge this turn
    (Prince Charming - Protector of the Realm). None = no cap. The static
    applies to both players, as printed."""
    for owner in range(g.n):
        for src in static_holders(g).chars[owner]:
            for e in entries_for(src.card.name, "static"):
                eff = e.get("effect", {})
                if eff.get("type") != "challenge_limit":
                    continue
                if check_condition(g, owner,
                                   {"card": src.card, "char": src},
                                   e.get("condition")):
                    return eff.get("count", 1)
    return None


def blocks_quest_by_classification(g, ch):
    """A permanent in play stopping characters of a classification from
    questing (Hans - Brazen Manipulator: King and Queen characters can't
    quest). Applies to both sides, as printed."""
    for src in list(static_holders(g).all_chars):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "classification_cant_quest":
                continue
            if ch.card.classifications & set(eff.get("any_of") or []):
                return True
    return False


def move_discount(g, ch):
    """Ink discount on moving this character to a location
    (Raksha - Fearless Mother). Limited uses are tracked like any other
    n-times-per-turn entry."""
    total = 0
    for e in entries_for(ch.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "move_cost_reduction":
            continue
        limit = e.get("uses_per_turn") or 1
        key = ("move_disc", ch.uid)
        used = getattr(g, "use_counts", None) or {}
        if used.get(key, 0) >= limit:
            continue
        total += eff.get("amount", 1)
    return total


def blocks_opponent_play(g, p, card):
    """Is player p forbidden from playing this card by an opposing static
    (Gizmoduck FAIL-SAFE) or timed effect (Toulouse - Rough and Tumble)?"""
    for e in g.effects:
        if e.get("kind") == "opp_no_actions" and e.get("owner") in g.opponents(p):
            if card.is_action or (card.is_item and e.get("items")):
                return True
    for src in list(static_opp_chars(g, p)):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "opponent_cant_play":
                continue
            ct = eff.get("card_type")
            if ct and not _card_matches(card, {"card_type": ct}):
                continue
            if card.cost < eff.get("min_cost", 0):
                continue
            if check_condition(g, src.owner,
                               {"card": src.card, "char": src},
                               e.get("condition")):
                return True
    return False


def blocks_item_ready(g, item, owner):
    """An opposing permanent stopping this player's items readying
    (Vincenzo Santorini - On the Run)."""
    for src in list(static_opp_chars(g, owner)):
        for e in entries_for(src.card.name, "static"):
            if e.get("effect", {}).get("type") == "opposing_items_cant_ready":
                return True
    if (any(e.get("kind") == "no_ready" and e.get("target") == item.uid
           for e in g.effects) if g.effects else False):                     # Heihei - NSTC
        g.effects = [e for e in g.effects
                     if not (e.get("kind") == "no_ready" and e.get("target") == item.uid)]
        return True
    return False


def takes_no_damage(g, ch):
    """Blanket immunity to being dealt damage (Chief Bogo MY JURISDICTION).
    Broader than takes_no_challenge_damage, and checked in deal_damage."""
    if team_no_damage(g, ch):           # Baloo - Ol' Iron Paws
        return True
    for e in entries_for(ch.card.name, "static"):
        if e.get("effect", {}).get("type") != "no_damage":
            continue
        if check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                           e.get("condition")):
            return True
    return False


def takes_no_challenge_damage(g, ch):
    """Immunity to challenge damage (Mulan - Standing Her Ground), or a timed
    grant (Pushing Boundaries)."""
    # "while challenging" only: the attacker of the current challenge
    cc = getattr(g, "challenge_ctx", None)
    if cc and cc[0] == ch.uid and (any(
            e["kind"] == "no_challenge_damage" and e["target"] == ch.uid
            for e in g.effects) if g.effects else False):
        return True
    for e in entries_for(ch.card.name, "static"):
        if e.get("effect", {}).get("type") != "no_challenge_damage":
            continue
        if check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                           e.get("condition")):
            return True
    return False


@memoized
def blocks_quest_challenge(g, ch):
    """Static restrictions on questing/challenging (Willie the Giant: can't
    do either unless you put a card under him this turn), and Containment
    Unit's lock."""
    if contained(g, ch):
        return True
    for e in entries_for(ch.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "no_quest_or_challenge_unless":
            continue
        if not check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                               e.get("condition")):
            return True
    return False


def team_static_keyword(g, ch, kw):
    """Is this keyword granted to this character by a permanent you control?
    Boolean form, for keywords with no numeric value."""
    return team_static_keyword_amount(g, ch, kw) is not None


def team_static_keyword_amount(g, ch, kw):
    """The summed value of a granted numeric keyword (Resist +N,
    Challenger +N), or None when nothing grants it.

    Returns a value rather than a bool because resist() and
    challenger_bonus() sum by amount -- a boolean grant would resolve to +0
    and the card would look implemented while doing nothing.

    Scans your locations as well as your characters, so a location can grant
    a keyword to your team (Beast's Castle - Overrun by the Vine).
    """
    total = None
    for src in list(static_holders(g).chars[ch.owner]) \
            + list(static_holders(g).locs[ch.owner]) \
            + list(static_holders(g).items[ch.owner]):
        if getattr(src, "uid", None) == ch.uid \
                and not any(e.get("effect", {}).get("include_self")
                            for e in entries_for(src.card.name, "static")):
            continue
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "team_keyword":
                continue
            if eff.get("keyword", "").lower() != kw.lower():
                continue
            want = eff.get("classification")
            if want and want not in ch.card.classifications:
                continue
            if eff.get("filter") and not _matches(g, ch, eff["filter"]):
                continue
            name = eff.get("name")
            if name and ch.card.base_name != name:
                continue
            ink = eff.get("ink")          # Daisy Duck - Sapphire Champion
            if ink and ink not in ch.card.ink_types:
                continue
            if eff.get("rush_only") and not abilities.has_rush(g, ch):
                continue
            if eff.get("exerted_only") and not ch.exerted:
                continue
            if check_condition(g, src.owner,
                               {"card": src.card, "char": src},
                               e.get("condition")):
                total = (total or 0) + eff.get("amount", 0)
    return total


def all_cards_inkable(g, p):
    """Does a permanent you control make every card in your hand inkable
    (Madam Mim - Hummingbird JUST HOW I LIKE IT)?"""
    for src in list(static_holders(g).chars[p]) \
            + list(static_holders(g).items[p]) \
            + list(static_holders(g).locs[p]):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "hand_all_inkable":
                continue
            if check_condition(g, p,
                               {"card": src.card,
                                "char": src if _obj_is_char(src) else None},
                               e.get("condition")):
                return True
    return False


def team_static_stat(g, ch, stat):
    """A stat bonus granted to your OTHER characters (Genie - Of the Lamp)."""
    total = 0
    # items count as sources too (Speaker Stack PUMP IT UP)
    for src in list(static_holders(g).chars[ch.owner]) \
            + list(static_holders(g).items[ch.owner]):
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "team_stat" or eff.get("stat") != stat:
                continue
            if src.uid == ch.uid and not eff.get("include_self"):
                continue
            if eff.get("singer") and not has_singer(g, ch):
                continue
            if eff.get("name") and ch.card.base_name != eff["name"]:
                continue
            if eff.get("support") and not abilities.has_support(g, ch):
                continue
            want = eff.get("classification")
            if want and not has_classification(g, ch, want):
                continue
            if eff.get("filter") and not _matches(g, ch, eff["filter"]):
                continue
            ink = eff.get("ink")
            if ink and ink not in str(ch.card.ink_type):
                continue
            minstr = eff.get("min_strength")
            if minstr is not None and g.eff_strength(ch) < minstr:
                continue
            if eff.get("at_location") and ch.location is None:
                continue
            if check_condition(g, src.owner,
                               {"card": src.card, "char": src},
                               e.get("condition")):
                total += eff.get("amount", 0)
    return total


def static_self_keyword(g, ch, kw):
    """Does a static entry grant this character the named keyword right now?
    (Ursula - Whisper of Vanessa gains Evasive while boosted.)"""
    for e in entries_for(ch.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "static_self_keyword":
            continue
        if eff.get("keyword", "").lower() != kw.lower():
            continue
        if check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                           e.get("condition")):
            return True
    return False


def static_location_resist(g, loc):
    """Sum of 'your locations gain Resist +N' from your characters in play."""
    total = 0
    owner = loc.owner
    for c in list(static_holders(g).chars[owner]) \
            + list(static_holders(g).items[owner]):   # + Vault Door
        for e in entries_for(c.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "static_location_resist":
                total += eff.get("amount", 0)
    return total


def static_count(g, ch, per, eff):
    """Extra 'per' multipliers for static_self_stat (schema.static_self_stat
    falls through to this). Returns None for an unknown 'per'."""
    p = ch.owner
    if per == "other_classification":
        return sum(1 for c in g.my_chars(p) if c.uid != ch.uid
                   and has_classification(g, c, eff.get("classification")))
    if per == "items_in_play":
        return len(g.items[p])
    if per == "other_characters":
        return sum(1 for c in g.my_chars(p) if c.uid != ch.uid)
    if per == "damage_on_self":
        return ch.damage
    if per == "cards_in_hand":
        return len(g.players[p].hand)
    if per == "opposing_damaged":
        return sum(1 for c in g.opp_chars(p) if c.damage > 0)
    if per == "locations_in_play":
        return len(list(g.my_locs(p)))
    if per == "cards_in_discard":                     # Namaari - SMR
        return len(g.players[p].discard)
    if per == "strongest_other":                      # Zeus - MLB
        return max((g.eff_strength(c) for c in g.chars.values()
                    if c.uid != ch.uid), default=0)
    if per == "names_in_discard":                     # The Seven Dwarfs - FF
        return len({c.base_name for c in g.players[p].discard
                    if c.is_character
                    and eff.get("classification") in c.classifications})
    if per == "other_named":
        return sum(1 for c in g.my_chars(p) if c.uid != ch.uid
                   and c.card.base_name == eff.get("name"))
    return None


def opponents_cant_quest(g, ch):
    """A permanent of an opponent stopping this character from questing
    (Mother Gothel - Selfish Manipulator, while exerted)."""
    if not (_on(g, "opposing_cant_quest")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, _all_perms(g, q), "opposing_cant_quest"):
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def opposing_aura_keyword(g, ch, kw):
    """A keyword an opponent's permanent forces onto this character
    (Captain Hook - Ruthless Pirate: Evasive characters gain Reckless)."""
    if not (_on(g, "opposing_aura_keyword")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, _all_perms(g, q), "opposing_aura_keyword"):
            if eff.get("keyword", "").lower() != kw:
                continue
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def blocks_challenge(g, attacker, defender):
    """Can't-challenge restrictions that depend on the attacker
    (Captain Hook - Thinking a Happy Thought: characters with cost 3 or less
    can't challenge this character; Gantu: ... your characters)."""
    if not (_on(g, "challenge_protection")):
        return False
    for src, e, eff in _statics(g, _all_perms(g, defender.owner),
                                "challenge_protection"):
        scope = eff.get("scope", "self")
        if scope == "self" and src is not defender:
            continue
        if scope == "others" and src is defender:
            continue
        if scope == "classification" and not has_classification(
                g, defender, eff.get("classification")):
            continue
        if scope == "filter" and not _matches(g, defender, eff.get("defender_filter")):
            continue
        if not _matches(g, attacker, eff.get("attacker_filter")):
            continue
        if _live(g, src, e):
            return True
    return False


def extra_ink_allowance(g, p):
    """Additional inkwell plays allowed this turn (Belle - Strange but
    Special)."""
    if not (_on(g, "extra_ink") or _on(g, "extra_ink_turn")):
        return 0
    n = (sum(e.get("amount", 1) for e in g.effects
            if e.get("kind") == "extra_ink" and e.get("owner") == p) if g.effects else 0)
    for src, e, eff in _statics(g, _all_perms(g, p), "extra_ink"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def can_ink_again(g, p):
    if not (_on(g, "extra_ink") or _on(g, "extra_ink_turn")):
        return False
    used = sum(1 for f in g.turn_flags
               if isinstance(f, tuple) and len(f) == 2 and f[0] == "inked_extra")
    return used < extra_ink_allowance(g, p)


def cost_reduction_class(g, p, card):
    """'You pay N less to play <classification> characters' from your
    permanents (Mickey Mouse - Wayward Sorcerer: Broom), plus location
    'if you have a character here' discounts."""
    if not (_on(g, "here_play_discount") or _on(g, "free_play_named") or _on(g, "team_cost_reduction")):
        return 0
    total = here_play_discount(g, p, card)
    for src, e, eff in _statics(g, _all_perms(g, p), "free_play_named"):
        if card.base_name == eff.get("name") and _live(g, src, e):
            return card.cost                       # Yokai - SS: Microbots
    for src, e, eff in _statics(g, _all_perms(g, p), "team_cost_reduction"):
        want = eff.get("classification")
        if not want or want not in card.classifications:
            continue
        if eff.get("card_type") == "character" and not card.is_character:
            continue
        if _live(g, src, e):
            total += eff.get("amount", 1)
    return total


def can_challenge_ready_filtered(g, attacker, defender):
    """Gizmoduck - Suited Up: can challenge ready damaged characters."""
    if not (_on(g, "challenge_ready_filtered")):
        return False
    for e, eff in _SE(attacker.card.name, "challenge_ready_filtered"):
        if _char_matches(g, defender, eff.get("filter")):
            return True
    return False


def extra_lore_needed(g, p):
    """How much more than usual p needs to win. "total": Donald Duck -
    Flustered Sorcerer (opponents need 25 lore), which doesn't stack;
    "additional": Megara - Double Agent (+5 each), which does."""
    if not (_on(g, "opponents_need_lore")):
        return 0
    total = extra = 0
    for q in g.opponents(p):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opponents_need_lore"):
            if eff.get("additional"):
                extra += eff["additional"]
            else:
                total = max(total, eff.get("total", 25) - g.lore_to_win)
    return total + extra


def shift_discount(g, p, card):
    """Yokai - Intellectual Schemer: 1 less to Shift; Belle - Mechanic
    Extraordinaire: 1 less per item card in your discard to Shift her."""
    if not (_on(g, "shift_cost_reduction") or _on(g, "self_shift_discount_per")):
        return 0
    n = 0
    for src, e, eff in _statics(g, list(g.my_chars(p)), "shift_cost_reduction"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    for e, eff in _SE(card.name, "self_shift_discount_per"):
        n += sum(1 for c in g.players[p].discard
                 if _card_matches(c, eff.get("filter")))
    return n


def cost_increase(g, p, card):
    """Gantu - Experienced Enforcer: each player pays 2 more for actions and
    items."""
    if not (_on(g, "global_cost_increase")):
        return 0
    n = 0
    for q in range(g.n):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "global_cost_increase"):
            if card.is_action or card.is_item:
                n += eff.get("amount", 2)
    return n


def team_no_damage(g, ch):
    """Baloo - Ol' Iron Paws: your characters with 7 Strength or more can't
    be dealt damage."""
    if not (_on(g, "team_no_damage")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(ch.owner)), "team_no_damage"):
        if _char_matches(g, ch, eff.get("filter")):
            return True
    return False


def discard_protected_always(g, q):
    """Kronk - Laid Back: effects can't make q discard."""
    if not (_on(g, "no_forced_discard_always")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(q)), "no_forced_discard_always"):
        return True
    return False


def global_no_sing(g, ch):
    if not (_on(g, "opponents_cant_sing") or _on(g, "no_sing_all")):
        return False
    if (any(e.get("kind") == "no_sing_global" for e in g.effects) if g.effects else False):
        return True
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opponents_cant_sing"):
            if _live(g, src, e):
                return True
    return False


def item_alt_cost_available(g, p, card):
    """Alternate free-play costs: exert N of your items (Scrooge McDuck -
    Resourceful Miser), or banish one of your items during your turn
    (Belle - Apprentice Inventor)."""
    if not (_on(g, "alt_exert_items") or _on(g, "alt_banish_item")):
        return None
    if card.name not in _names_static("alt_exert_items") \
            and card.name not in _names_static("alt_banish_item"):
        return None
    for e in entries_for(card.name, "static"):
        eff = e.get("effect", {})
        t = eff.get("type")
        if t == "alt_exert_items":
            if sum(1 for i in g.items[p] if not i.exerted) >= eff.get("count", 4):
                return eff
        elif t == "alt_banish_item":
            if g.active == p and any(i.exerted or not entries_for(i.card.name, "static")
                                     for i in g.items[p]):
                return eff
    return None


def pay_item_alt_cost(g, p, card, eff):
    t = eff.get("type")
    if t == "alt_exert_items":
        ready = sorted([i for i in g.items[p] if not i.exerted],
                       key=lambda i: bool(activated_entries(i.card.name)))
        for i in ready[:eff.get("count", 4)]:
            i.exerted = True
    elif t == "alt_banish_item":
        pool = [i for i in g.items[p]
                if i.exerted or not entries_for(i.card.name, "static")]
        if pool:
            g.banish_item(min(pool, key=lambda i: i.card.cost))


def forced_enter_exerted(g, p, card):
    """Opposing statics that make p's cards enter play exerted: Jiminy
    Cricket - Level-Headed and Wise (characters with Rush, while exerted),
    Figaro - Tuxedo Cat (items)."""
    if not (_on(g, "opponents_enter_exerted")):
        return False
    for q in g.opponents(p):
        for src, e, eff in _statics(g, _all_perms(g, q), "opponents_enter_exerted"):
            want = eff.get("card_type")
            if want == "item" and not card.is_item:
                continue
            if want == "character" and not card.is_character:
                continue
            if eff.get("keyword") and card.kw(eff["keyword"]) is None:
                continue
            if _live(g, src, e):
                return True
    return False


def skip_draw(g, p):
    """Arthur - Determined Squire: skip your turn's Draw step."""
    if not (_on(g, "skip_draw")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(p)), "skip_draw"):
        return True
    return False


def lore_gain_blocked(g, p):
    """Peter Pan - Never Land Prankster: while he's exerted, each opposing
    player can't gain lore unless one of their characters has challenged
    this turn."""
    if not (_on(g, "opponents_no_lore_gain")):
        return False
    if ("challenged", p) in g.turn_flags:
        return False
    for q in g.opponents(p):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opponents_no_lore_gain"):
            if _live(g, src, e):
                return True
    return False


def location_self_protected(g, loc):
    for e, eff in _SE(loc.card.name, "location_unchallengeable_if"):
        if True and \
                check_condition(g, loc.owner,
                                  {"card": loc.card, "source": loc, "loc": loc},
                                  e.get("condition")):
            return True
    return False


def lore_protected(g, q):
    """Koda - Talkative Cub: during opponents' turns, q can't lose lore."""
    if not (_on(g, "no_lore_loss")):
        return False
    if g.active == q:
        return False
    for src, e, eff in _statics(g, list(g.my_chars(q)), "no_lore_loss"):
        if _live(g, src, e):
            return True
    return False


def discard_protected(g, q):
    """Magica De Spell - Cruel Sorceress: during opponents' turns, effects
    can't make q discard."""
    if not (_on(g, "no_forced_discard")):
        return False
    if g.active == q:
        return False
    for src, e, eff in _statics(g, list(g.my_chars(q)), "no_forced_discard"):
        if _live(g, src, e):
            return True
    return False


def opposing_cant_challenge(g, ch):
    """Jafar - Tyrannical Hypnotist: opposing characters with cost 4 or less
    can't challenge."""
    if not (_on(g, "opposing_cant_challenge")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opposing_cant_challenge"):
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def self_resist_per(g, ch):
    """Snow White - Fair-Hearted: Resist +1 for each other Knight."""
    if not (_on(g, "self_resist_per")):
        return 0
    n = 0
    for e, eff in _SE(ch.card.name, "self_resist_per"):
        k = static_count(g, ch, eff.get("per"), eff) or 0
        n += eff.get("amount", 1) * k
    return n


def team_location_will(g, loc):
    """Fix-It Felix, Jr. - Niceland Steward: your locations get +2
    Willpower."""
    if not (_on(g, "team_location_stat")):
        return 0
    n = 0
    for src, e, eff in _statics(g, _all_perms(g, loc.owner), "team_location_stat"):
        if eff.get("stat") == "will" and _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def blocked_ready(g, ch):
    """Ready-step blocks: an opposing Genie - Main Attraction while exerted,
    or Elsa's Ice Palace's lock while that location is in play."""
    if not (_on(g, "opposing_no_ready") or _on(g, "lock_ready_while_source")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opposing_no_ready"):
            if _live(g, src, e):
                return True
    for e in g.effects:
        if e.get("kind") == "no_ready_while" and e["target"] == ch.uid \
                and e.get("src") in g.locs:
            return True
    return False


def cost_per(g, p, per, eff):
    """Extra 'per' multipliers for play_cost_reduction (schema falls through
    to this)."""
    if per == "opposing_exerted":                     # Olaf - Happy Passenger
        return sum(1 for c in g.opp_chars(p) if c.exerted)
    if per == "opposing_damage_total":                # Robin Hood - TC
        return sum(c.damage for c in g.opp_chars(p))
    if per == "own_damaged":                          # Gaston - Pure Paragon
        return sum(1 for c in g.my_chars(p) if c.damage > 0)
    if per == "named_items":                         # Donald Duck - CC
        return sum(1 for i in g.items[p] if i.card.base_name == eff.get("name"))
    if per == "own_classification":                  # Seeking the Half Crown
        return sum(1 for c in g.my_chars(p)
                   if has_classification(g, c, eff.get("classification")))
    if per == "your_items":                           # Sheriff - BB
        return len(g.items[p])
    if per == "opp_banished_in_challenge":            # Namaari - RD
        return sum(1 for f in g.turn_flags if isinstance(f, tuple)
                   and len(f) == 3 and f[0] == "chal_banished"
                   and f[1] != p)
    return 0


def discard_shift_spec(card):
    """The 'Shift: Discard ...' entry on a card, or None."""
    for e, eff in _SE(card.name, "discard_shift"):
        return eff
    return None


def _discard_shift_pool(g, p, card, spec):
    hand = list(g.players[p].hand)
    if card in hand:
        hand.remove(card)
    return [c for c in hand if _card_matches(c, spec.get("filter"))]


def discard_shift_onto(g, p, card, ch):
    """Can card be shifted onto ch by paying its discard cost now?"""
    spec = discard_shift_spec(card)
    if spec is None:
        return False
    names = spec.get("onto") or [card.base_name]
    if ch.card.base_name not in names and not accepts_any_shift(g, ch) \
            and card.base_name not in shift_aliases(ch.card):
        return False
    return len(_discard_shift_pool(g, p, card, spec)) >= spec.get("count", 1)


def pay_discard_shift(g, p, card):
    spec = discard_shift_spec(card)
    if spec is None:
        return
    pl = g.players[p]
    held = card in pl.hand
    if held:
        pl.hand.remove(card)
    for _ in range(spec.get("count", 1)):
        pool = [c for c in pl.hand if _card_matches(c, spec.get("filter"))]
        if not pool:
            break
        c = min(pool, key=lambda c: (c.cost, c.lore))
        pl.hand.remove(c)
        g.discard_card(p, c)
    if held:
        pl.hand.append(card)


def damage_locked(g):
    """Vision Slab TRAPPED!: damage counters can't be removed."""
    if not (_on(g, "damage_lock")):
        return False
    for p in range(g.n):
        for src, e, eff in _statics(g, list(g.items[p]), "damage_lock"):
            return True
    return False


def others_cant_sing(g, ch):
    """Ursula - Sea Witch Queen: other characters can't exert to sing."""
    if not (_on(g, "others_cant_sing")):
        return False
    for src, e, eff in _statics(g, list(g.chars.values()), "others_cant_sing"):
        if src is not ch and _live(g, src, e):
            return True
    return False


def location_unchallengeable(g, loc):
    """The Wall: while you have an exerted character here, your other
    locations can't be challenged; Galactic Council Chamber protects
    itself."""
    if not (_on(g, "location_unchallengeable_if") or _on(g, "protect_other_locations")):
        return False
    if location_self_protected(g, loc):
        return True
    for wall in g.my_locs(loc.owner):
        if wall is loc:
            continue
        for e, _eff in _SE(wall.card.name, "protect_other_locations"):
            if any(c.exerted and c.location == wall.uid
                            for c in g.my_chars(loc.owner)):
                return True
    return False


def items_unchoosable(g, p):
    """Aurora - Lore Guardian PRESERVER: opponents can't choose your items."""
    if not (_on(g, "items_unchoosable")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(p)), "items_unchoosable"):
        if _live(g, src, e):
            return True
    return False


def loses_keyword(g, ch, kw):
    """A keyword this character has lost (Captain Hook - Master Swordsman:
    Peter Pan loses Evasive; Maui - Soaring Demigod loses Reckless)."""
    if not (_on(g, "lose_keyword") or _on(g, "global_lose_keyword")):
        return False
    if (any(e["kind"] == "lose_" + kw and e["target"] == ch.uid
           for e in g.effects) if g.effects else False):
        return True
    for src, e, eff in _statics(g, list(g.chars.values()), "global_lose_keyword"):
        if eff.get("keyword") == kw and _matches(g, ch, eff.get("filter")) \
                and _live(g, src, e):
            return True
    return False


def location_move_discount(g, ch, loc):
    """Ink off moving ch to loc from statics other than the character's own
    (RLS Legacy: 2 less to move here if you have a character here; Map of
    Treasure Planet: 1 less to move your characters to a location)."""
    if not (_on(g, "move_here_discount") or _on(g, "move_discount_all")):
        return 0
    p = ch.owner
    n = 0
    for e, eff in _SE(loc.card.name, "move_here_discount"):
        if loc.owner == p \
                and any(c.location == loc.uid and c.uid != ch.uid
                        for c in g.my_chars(p)):
            n += eff.get("amount", 1)
    for src, e, eff in _statics(g, _all_perms(g, p), "move_discount_all"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def loc_challenge_bonus(g, attacker):
    """+Strength while challenging a location (Olympus Would Be That Way)."""
    return (sum(e["amount"] for e in g.effects
               if e["kind"] == "loc_challenge_str"
               and e.get("owner") == attacker.owner) if g.effects else 0)


def here_play_discount(g, p, card):
    """'If you have a <filter> character here, you pay N less to play
    <type>' on your locations (Pride Lands - Pride Rock, Belle's House)."""
    if not (_on(g, "here_play_discount")):
        return 0
    n = 0
    for loc in g.my_locs(p):
        for e, eff in _SE(loc.card.name, "here_play_discount"):
            if not _card_matches(card, {"card_type": eff.get("card_type")}):
                continue
            here = [c for c in g.my_chars(p) if c.location == loc.uid
                    and _matches(g, c, eff.get("filter"))]
            if eff.get("first_action_only") and any(
                    isinstance(f, tuple) and len(f) == 3
                    and f[0] == "played_action_n" and f[1] == p
                    for f in g.turn_flags):
                continue                                # Owl Island
            if eff.get("per_char"):
                n += eff.get("amount", 1) * len(here)
            elif here:
                n += eff.get("amount", 1)
    return n


def redirect_damage(g, ch, amount):
    """Beast - Selfless Protector SHIELD ANOTHER: damage another of your
    characters would be dealt goes onto him as damage counters instead
    (after the victim's Resist). Returns what the victim still takes."""
    if not (_on(g, "redirect_damage_to_self")):
        return amount
    for src, e, eff in _statics(g, list(g.my_chars(ch.owner)),
                                "redirect_damage_to_self"):
        if src.uid == ch.uid or not _live(g, src, e):
            continue
        n = max(0, amount - g.eff_resist(ch))
        if n:
            src.damage += n
            g.emit(f"{src.card.base_name} takes {n} damage for {ch.card.base_name}")
            g.check_banish(src)
        return 0
    return amount


# Bound at the bottom: these modules import schema themselves.
from .. import abilities  # noqa: E402
