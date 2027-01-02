"""Conditions: each @condition("type") function takes (g, p, ctx, cond) and
returns whether the condition holds (ctx may hold 'char', the acting
character, and 'card'). check_condition (core.py) looks the type up and runs
it.
"""
from .tables import condition
from .core import (
    _card_matches, _char_matches, _matches, _obj_is_char,
    cards_under as _cards_under, check_condition, has_classification,
    has_singer,
)
from .statics import item_has_ward
from .dispatch import _ink_count


@condition("your_other_classification_count")
def _cond_your_other_classification_count(g, p, ctx, cond):
    me = ctx.get("char")
    n = sum(1 for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and cond["classification"] in c.card.classifications)
    return n >= cond.get("min", 1)


@condition("your_other_character_count")
def _cond_your_other_character_count(g, p, ctx, cond):
    """Count characters you control other than the acting one (any
    classification). Powers OHANA-style 'if you have N or more other
    characters in play' triggers."""
    me = ctx.get("char")
    n = sum(1 for c in g.my_chars(p) if me is None or c.uid != me.uid)
    return n >= cond.get("min", 1)


@condition("you_have_named")
def _cond_you_have_named(g, p, ctx, cond):
    return any(c.card.base_name == cond["name"] for c in g.my_chars(p))


@condition("opponent_ahead")
def _cond_opponent_ahead(g, p, ctx, cond):
    return g.max_opp(p, "lore") > g.players[p].lore


@condition("cards_played_this_turn")
def _cond_cards_played_this_turn(g, p, ctx, cond):
    """You've played N or more cards this turn (Enigmatic Inkcaster)."""
    return g.cards_played[p] >= cond.get("count", 2)


@condition("named_banished_this_turn")
def _cond_named_banished_this_turn(g, p, ctx, cond):
    """A character with this base name was banished this turn, either side
    (Buzz's Arm MISSING PIECE)."""
    return ("banished_base", cond.get("name")) in g.turn_flags


@condition("inkwell_all_exerted")
def _cond_inkwell_all_exerted(g, p, ctx, cond):
    """All cards in your inkwell are exerted (Randall Boggs). ink_ready is the
    unexerted count, so this is simply having spent everything."""
    return g.players[p].ink_total > 0 and g.players[p].ink_well == 0


@condition("has_card_under")
def _cond_has_card_under(g, p, ctx, cond):
    """There is a card under this character, from Boost or from being shifted
    onto (Ursula - Whisper of Vanessa)."""
    ch = ctx.get("char")
    if ch is None:
        return False
    return bool(getattr(ch, "boosted", None) or getattr(ch, "under", None))


@condition("you_have_keyword")
def _cond_you_have_keyword(g, p, ctx, cond):
    """You control a character with the named keyword (Vixey)."""
    kw = cond.get("keyword", "evasive").lower()
    fn = {"evasive": abilities.has_evasive,
          "reckless": abilities.has_reckless,
          "ward": abilities.has_ward,
          "support": abilities.has_support}.get(kw)
    if fn is None:
        # Keywords with no helper (Singer, Bodyguard, Challenger, ...) are
        # read straight off the printed card. Returning False here instead
        # would make the card report [ok] and silently never fire.
        printed = {"singer": "Singer", "bodyguard": "Bodyguard",
                   "challenger": "Challenger", "rush": "Rush",
                   "resist": "Resist", "shift": "Shift"}.get(kw)
        if printed is None:
            return False
        return any(c.card.kw(printed) for c in g.my_chars(p))
    return any(fn(g, c) for c in g.my_chars(p))


@condition("damage_to_move")
def _cond_damage_to_move(g, p, ctx, cond):
    """The move_damage ability would actually do something: either one of your
    other characters is damaged, or this one is already at the dump threshold.
    Without this the ink-only activation is offered every turn and MCTS burns
    ink exploring a no-op."""
    me = ctx.get("char")
    if me is None:
        return False
    if any(c.uid != me.uid and c.damage > 0 for c in g.my_chars(p)):
        return True
    thresh = cond.get("dump_at")
    return thresh is not None and me.damage >= thresh \
        and any(True for _ in g.opp_chars(p))


@condition("damage_would_banish")
def _cond_damage_would_banish(g, p, ctx, cond):
    """N damage would finish off at least one opposing character.

    Used to gate one-shot removal whose cost is banishing its own source
    (The Robot Queen). Firing it on the first character played each game
    would usually waste the item, so it is held until it actually trades up.
    Resist is subtracted, since it reduces the damage that lands.
    """
    n = cond.get("amount", 1)
    for c in g.opp_chars(p):
        if abilities.has_ward(g, c):
            continue
        landed = max(0, n - g.eff_resist(c))
        if landed and g.eff_willpower(c) - c.damage <= landed:
            return True
    return False


@condition("you_have_classification")
def _cond_you_have_classification(g, p, ctx, cond):
    """You control a character with any of the named classifications.

    The banished character is already out of g.chars when on_banish fires
    (engine.banish_char deletes at :302 and dispatches at :308), so a card
    like Sleepy - Deep Sleeper, who is himself a Seven Dwarf, correctly does
    not satisfy his own condition.
    """
    want = cond.get("any_of") or [cond.get("name")]
    want = {w for w in want if w}
    me = ctx.get("char") if cond.get("exclude_self") else None
    # granted classifications count too (Chief Bogo DEPUTIZE)
    return any(any(has_classification(g, c, w) for w in want)
               for c in g.my_chars(p)
               if me is None or c.uid != getattr(me, "uid", None))


@condition("first_turn_on_the_draw")
def _cond_first_turn_on_the_draw(g, p, ctx, cond):
    """It is your first turn and you were not the first player.

    g.turn is a global half-turn counter incremented once per player turn,
    and player 0 always starts (engine.Game sets active = 0 and start() does
    not flip it), so seat p's first turn is turn p + 1 (turn 2 for the
    second player of a 2-player game).
    """
    return p != g.first and g.turn == (p - g.first) % g.n + 1


@condition("self_undamaged")
def _cond_self_undamaged(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and ch.damage == 0


@condition("classification_in_play")
def _cond_classification_in_play(g, p, ctx, cond):
    """A character with this classification is in play, on either side
    (Incrediboy NERDING OUT says 'is in play', not 'you have')."""
    want = set(cond.get("any_of") or [cond.get("name")]) - {None}
    return any(c.card.classifications & want for c in g.chars.values())


@condition("played_via_shift")
def _cond_played_via_shift(g, p, ctx, cond):
    """This character was played by shifting onto another (Omnidroid V.9)."""
    return bool((ctx.get("params") or {}).get("shift"))


@condition("hand_size_at_least")
def _cond_hand_size_at_least(g, p, ctx, cond):
    """You have N or more cards in hand (Demona STONE BY DAY)."""
    return len(g.players[p].hand) >= cond.get("count", 1)


@condition("discarded_this_turn")
def _cond_discarded_this_turn(g, p, ctx, cond):
    """You discarded a card this turn (Discarded Armor FOUND EQUIPMENT).
    engine.discard_card already keeps this count for Milo."""
    return g.turn_discards.get(p, 0) > 0


@condition("opposing_damaged_present")
def _cond_opposing_damaged_present(g, p, ctx, cond):
    """There is a choosable damaged opposing character. Gates abilities whose
    cost is paid up front (Lord MacGuffin enters exerted) so the cost is never
    paid for nothing."""
    return abilities._best_opp_char(
        g, p, cond=lambda gg, c: c.damage > 0, notify=False) is not None


@condition("opponent_has_more_lore")
def _cond_opponent_has_more_lore(g, p, ctx, cond):
    return g.max_opp(p, "lore") > g.players[p].lore


@condition("opposing_damaged_in_play")
def _cond_opposing_damaged_in_play(g, p, ctx, cond):
    """An opposing damaged character is in play. Unlike
    opposing_damaged_present this does not care about Ward, because it is a
    static check rather than a choice (The Queen - Evil Ruler)."""
    return any(c.damage > 0 for c in g.opp_chars(p))


@condition("discards_this_turn_at_least")
def _cond_discards_this_turn_at_least(g, p, ctx, cond):
    """N or more cards were put into your discard this turn (Helga
    Sinclair). engine.turn_discards already counts banishes and discards."""
    return g.turn_discards.get(p, 0) >= cond.get("count", 1)


@condition("played_another_character")
def _cond_played_another_character(g, p, ctx, cond):
    """You played another character this turn (Donald Duck - Distracted
    Traveler). The engine records this flag after each character resolves."""
    return ("played_char", p) in g.turn_flags


@condition("named_character_in_play")
def _cond_named_character_in_play(g, p, ctx, cond):
    return any(c.card.base_name == cond.get("name") for c in g.my_chars(p))


@condition("opponents_turn")
def _cond_opponents_turn(g, p, ctx, cond):
    """It is not your turn (Yao - Snow Warrior)."""
    return g.active != p


@condition("character_here")
def _cond_character_here(g, p, ctx, cond):
    """You have a character at this location (Paradise Falls)."""
    loc = ctx.get("loc")
    if loc is None:
        return False
    return any(c.location == loc.uid for c in g.my_chars(p))


@condition("permanent_with_card_under")
def _cond_permanent_with_card_under(g, p, ctx, cond):
    """You control a character or location with a card under it
    (Flintheart Glomgold TRY ME)."""
    for c in g.my_chars(p):
        if getattr(c, "under", None) or getattr(c, "boosted", None):
            return True
    for l in g.my_locs(p):
        if getattr(l, "under", None) or getattr(l, "boosted", None):
            return True
    return False


@condition("self_at_location")
def _cond_self_at_location(g, p, ctx, cond):
    """This character is at a location (Shenzi I'LL HANDLE THIS)."""
    ch = ctx.get("char")
    return ch is not None and ch.location is not None


@condition("being_challenged")
def _cond_being_challenged(g, p, ctx, cond):
    """This character is the defender in the challenge being resolved
    (Enchantress TRUE FORM). engine._challenge sets challenge_ctx."""
    ch = ctx.get("char")
    cc = getattr(g, "challenge_ctx", None)
    return ch is not None and cc is not None and cc[1] == ch.uid


@condition("self_exerted")
def _cond_self_exerted(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and ch.exerted


@condition("self_damaged")
def _cond_self_damaged(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and ch.damage > 0


@condition("your_turn")
def _cond_your_turn(g, p, ctx, cond):
    return g.active == p


@condition("all_of")
def _cond_all_of(g, p, ctx, cond):
    """Every sub-condition must hold (Milo Thatch: your turn AND 2+ discards)."""
    return all(check_condition(g, p, ctx, c) for c in cond.get("all_of") or [])


@condition("classification_banished_this_turn")
def _cond_classification_banished_this_turn(g, p, ctx, cond):
    """A character with this classification was banished this turn
    (Wind-Up Frog ADDED TRACTION). engine.on_banish records the tags."""
    return ("banished_class", cond.get("name")) in g.turn_flags


@condition("you_have_character_with_strength")
def _cond_you_have_char_with_strength(g, p, ctx, cond):
    """You control a character with Strength >= N (Mulan - Ready for Battle
    FIGHTING SPIRIT)."""
    n = cond.get("strength", 1)
    return any(g.eff_strength(c) >= n for c in g.my_chars(p))


@condition("you_have_damaged_character")
def _cond_you_have_damaged_character(g, p, ctx, cond):
    return any(c.damage > 0 for c in g.my_chars(p))


@condition("others_with_strength")
def _cond_others_with_strength(g, p, ctx, cond):
    """N or more OTHER characters of yours with Strength >= X
    (Elisa Maza - Intrepid Investigator)."""
    me = ctx.get("char")
    n = sum(1 for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and g.eff_strength(c) >= cond.get("strength", 1))
    return n >= cond.get("count", 1)


@condition("keyword_character_here")
def _cond_keyword_character_here(g, p, ctx, cond):
    """A character with this keyword is at this location (Game Preserve)."""
    loc = ctx.get("loc")
    if loc is None:
        return False
    fn = {"evasive": abilities.has_evasive, "ward": abilities.has_ward,
          "reckless": abilities.has_reckless}.get(
              cond.get("keyword", "evasive").lower())
    if fn is None:
        return False
    return any(c.location == loc.uid and fn(g, c) for c in g.chars.values())


@condition("put_card_under_this_turn")
def _cond_put_card_under_this_turn(g, p, ctx, cond):
    """You put a card under something this turn. "self" scopes it to this
    character (Willie the Giant, Lady Tremaine); otherwise any of yours
    (Mulan - Standing Her Ground)."""
    if cond.get("scope") == "self":
        ch = ctx.get("char") or ctx.get("source")
        if ch is None:
            return False
        return ("under_this_turn", ch.uid) in g.turn_flags
    return ("under_this_turn", p) in g.turn_flags


@condition("character_banished_this_turn")
def _cond_character_banished_this_turn(g, p, ctx, cond):
    """Any character was banished this turn, either side
    (Mother Gothel - Underhanded Schemer)."""
    return ("banished_this_turn",) in g.turn_flags


@condition("opponent_more_inkwell")
def _cond_opponent_more_inkwell(g, p, ctx, cond):
    """An opponent has more cards in their inkwell than you
    (Heihei, Webby Vanderquack)."""
    return g.max_opp(p, "ink_total") > g.players[p].ink_total


@condition("song_played_this_turn")
def _cond_song_played_this_turn(g, p, ctx, cond):
    """You played a song this turn (Powerline - Musical Superstar)."""
    return ("song_played", p) in g.turn_flags


@condition("opponent_lore_at_most")
def _cond_opponent_lore_at_most(g, p, ctx, cond):
    return any(g.players[q].lore <= cond.get("amount", 0) for q in g.opponents(p))


@condition("opponent_ready_characters")
def _cond_opponent_ready_characters(g, p, ctx, cond):
    """The opponent has N or more ready (unexerted) characters in play."""
    n = sum(1 for c in g.opp_chars(p) if not c.exerted)
    return n >= cond.get("count", 1)


@condition("banished_in_challenge_this_turn")
def _cond_banished_in_challenge(g, p, ctx, cond):
    """A character was banished in a challenge this turn. "opposing" scopes
    it to the other player's characters (Card Advantage, Chief)."""
    if cond.get("side") == "opposing":
        return any(("chal_banish", q) in g.turn_flags for q in g.opponents(p))
    return any(("chal_banish", who) in g.turn_flags for who in range(g.n))


@condition("can_move_damage_here")
def _cond_can_move_damage_here(g, p, ctx, cond):
    """This location has damage and there is somewhere to move it to.
    Without this the ability is offered every turn as a dead action."""
    src = ctx.get("loc") or ctx.get("source")
    if src is None or getattr(src, "damage", 0) <= 0:
        return False
    return any(l.uid != src.uid for l in g.locs.values())


@condition("hand_empty")
def _cond_hand_empty(g, p, ctx, cond):
    return not g.players[p].hand


@condition("no_named_character")
def _cond_no_named_character(g, p, ctx, cond):
    """You do NOT control a character with this name (Launchpad's 'unless')."""
    return not any(c.card.base_name == cond.get("name")
                   for c in g.my_chars(p))


@condition("has_ink_drop")
def _cond_has_ink_drop(g, p, ctx, cond):
    """You have N or more ink drops (Wasabi - Called into Battle)."""
    return g.players[p].ink_drops >= cond.get("min", 1)


@condition("discard_count_at_least")
def _cond_discard_count_at_least(g, p, ctx, cond):
    """You have N or more cards (optionally of a type) in your discard
    (Rivera Family Photo, Max Goof - Karaoke Star)."""
    filt = cond.get("filter")
    pile = g.players[p].discard
    n = len(pile) if not filt else sum(1 for c in pile
                                       if _card_matches(c, filt))
    return n >= cond.get("count", 1)


@condition("chars_played_this_turn_at_least")
def _cond_chars_played_this_turn_at_least(g, p, ctx, cond):
    """You played N or more characters this turn (Nick Wilde - Toy Drive
    Officer). The engine records one ("played_char_n", p, k) flag per play."""
    n = sum(1 for f in g.turn_flags
            if isinstance(f, tuple) and len(f) == 3
            and f[0] == "played_char_n" and f[1] == p)
    return n >= cond.get("count", 2)


@condition("your_other_ink_count")
def _cond_your_other_ink_count(g, p, ctx, cond):
    """You have N or more OTHER characters of an ink in play
    (Mickey Mouse - Amber Champion FRIENDLY CHORUS)."""
    me = ctx.get("char")
    ink = cond.get("ink")
    n = sum(1 for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and ink in str(c.card.ink_type))
    return n >= cond.get("min", 1)


@condition("you_have_item_named")
def _cond_you_have_item_named(g, p, ctx, cond):
    """You have an item with this name in play (The Torn Corner)."""
    return any(i.card.name == cond.get("name")
               or i.card.base_name == cond.get("name") for i in g.items[p])


@condition("classification_lacks_keyword")
def _cond_classification_lacks_keyword(g, p, ctx, cond):
    """Some character of yours with this classification does not yet have
    every listed keyword. Stops an activated grant (Demona - Imperious
    Spellcaster) from being offered when it would change nothing."""
    want = cond.get("classification")
    kws = cond.get("keywords") or []
    for c in g.my_chars(p):
        if want and not has_classification(g, c, want):
            continue
        for kw in kws:
            if not (any(e["kind"] == kw and e["target"] == c.uid
                       for e in g.effects) if g.effects else False):
                return True
    return False


@condition("guitar_useful")
def _cond_guitar_useful(g, p, ctx, cond):
    """A song in hand that some ready, dry character could sing only with
    the Ancestral Guitar bonus (+2 to its singing cost)."""
    songs = [c for c in g.players[p].hand if getattr(c, "is_song", False)]
    if not songs:
        return False
    return _guitar_target(g, p, cond.get("bonus", 2), songs) is not None


def _guitar_target(g, p, bonus, songs):
    best = None
    for ch in g.my_chars(p):
        if ch.exerted or not g.is_dry(ch):
            continue
        now = abilities.singer_value(g, ch)
        after = max(now, ch.card.cost + bonus)
        gain = [s for s in songs if now < s.cost <= after]
        if not gain:
            continue
        key = (max(s.cost for s in gain), -g.eff_lore(ch))
        if best is None or key > best[0]:
            best = (key, ch)
    return best[1] if best else None


@condition("has_movable_char")
def _cond_has_movable_char(g, p, ctx, cond):
    """You have a location and a character not already at it (Hyperia City
    Express EASY COMMUTE has something to do)."""
    locs = list(g.my_locs(p))
    return any(c.location != l.uid for l in locs for c in g.my_chars(p))


def _flag_count(g, tag, p):
    return sum(1 for f in g.turn_flags if isinstance(f, tuple)
               and len(f) == 3 and f[0] == tag and f[1] == p)


@condition("you_have_singer")
def _cond_you_have_singer(g, p, ctx, cond):
    me = ctx.get("char")
    return any(has_singer(g, c) for c in g.my_chars(p)
               if not (cond.get("other") and me is not None
                       and c.uid == me.uid))


@condition("opponent_discard_has")
def _cond_opponent_discard_has(g, p, ctx, cond):
    return any(_card_matches(c, cond.get("filter"))
               for q in g.opponents(p) for c in g.players[q].discard)


@condition("items_in_play_at_least")
def _cond_items_in_play_at_least(g, p, ctx, cond):
    return len(g.items[p]) >= cond.get("count", 1)


@condition("paid_with_ink_drop")
def _cond_paid_with_ink_drop(g, p, ctx, cond):
    """You removed an ink drop to play this card (Jousting Match, Intense
    Research, Wasabi - Future Thinker, Madam Mim - Resourceful Trickster)."""
    return bool((ctx.get("params") or {}).get("_drop_used"))


@condition("actions_played_this_turn")
def _cond_actions_played_this_turn(g, p, ctx, cond):
    n = _flag_count(g, "played_action_n", p)
    if cond.get("exactly") is not None:
        return n == cond["exactly"]
    return n >= cond.get("min", 1)


@condition("char_quested_this_turn")
def _cond_char_quested_this_turn(g, p, ctx, cond):
    return ("quested", p) in g.turn_flags


@condition("opposing_damaged_this_turn")
def _cond_opposing_damaged_this_turn(g, p, ctx, cond):
    return any(("char_damaged", q) in g.turn_flags for q in g.opponents(p))


@condition("got_drop_this_turn")
def _cond_got_drop_this_turn(g, p, ctx, cond):
    return ("got_drop", p) in g.turn_flags


@condition("self_banished_in_challenge")
def _cond_self_banished_in_challenge(g, p, ctx, cond):
    return ctx.get("cause") == "challenge"


@condition("song_name_in_discard")
def _cond_song_name_in_discard(g, p, ctx, cond):
    """The song being played shares a name with a card in your discard
    (Jukebox ON REPEAT). The song itself is not in the discard yet."""
    song = ctx.get("song")
    return song is not None and any(c.name == song.name
                                    for c in g.players[p].discard)


@condition("you_have_highest_cost_char")
def _cond_you_have_highest_cost_char(g, p, ctx, cond):
    if not g.chars:
        return False
    top = max(c.card.cost for c in g.chars.values())
    return any(c.card.cost == top for c in g.my_chars(p))


@condition("played_item_unique_name")
def _cond_played_item_unique_name(g, p, ctx, cond):
    """The item just played has a different name than each other item you
    have in play (Ariel - Collector of Oddities, Spyglass Hat)."""
    played = ctx.get("played_obj")
    if played is None:
        return False
    return not any(i.card.name == played.card.name and i is not played
                   for i in g.items[p])


@condition("can_kill_with_damage")
def _cond_can_kill_with_damage(g, p, ctx, cond):
    n = cond.get("amount", 1)
    return any(not abilities.has_ward(g, c)
               and c.damage + max(0, n - g.eff_resist(c)) >= g.eff_willpower(c)
               for c in g.opp_chars(p))


@condition("has_same_name_pair")
def _cond_has_same_name_pair(g, p, ctx, cond):
    names = [c.name for c in g.players[p].hand]
    return any(names.count(n) >= 2 for n in set(names))


@condition("opposing_evasive_present")
def _cond_opposing_evasive_present(g, p, ctx, cond):
    return any(g.has_evasive(c) for c in g.opp_chars(p))


@condition("another_location_free")
def _cond_another_location_free(g, p, ctx, cond):
    me = ctx.get("char") or ctx.get("source")
    if me is None or not _obj_is_char(me) or me.location is None:
        return False
    return any(l.uid != me.location for l in g.my_locs(p))


@condition("not_played_via_shift")
def _cond_not_played_via_shift(g, p, ctx, cond):
    return (ctx.get("params") or {}).get("shift") is None


@condition("opposing_char_present")
def _cond_opposing_char_present(g, p, ctx, cond):
    return any(not abilities.has_ward(g, c) for c in g.opp_chars(p))


@condition("named_exerted_in_play")
def _cond_named_exerted_in_play(g, p, ctx, cond):
    return any(c.exerted and c.card.base_name == cond.get("name")
               for c in g.my_chars(p))


@condition("ink_total_at_least")
def _cond_ink_total_at_least(g, p, ctx, cond):
    return g.players[p].ink_total >= cond.get("count", 5)


@condition("more_inkwell_than_opponent")
def _cond_more_inkwell_than_opponent(g, p, ctx, cond):
    return g.players[p].ink_total > g.max_opp(p, "ink_total")


@condition("named_in_discard")
def _cond_named_in_discard(g, p, ctx, cond):
    return any(c.base_name == cond.get("name")
               and (not cond.get("card_type") or _card_matches(c, {"card_type": cond["card_type"]}))
               for c in g.players[p].discard)


@condition("sang_together")
def _cond_sang_together(g, p, ctx, cond):
    return bool(ctx.get("together"))


@condition("source_exerted")
def _cond_self_exerted_src(g, p, ctx, cond):
    src = ctx.get("source")
    return src is not None and getattr(src, "exerted", False)


@condition("you_have_ready_dry_char")
def _cond_you_have_ready_dry_char(g, p, ctx, cond):
    return any(not c.exerted and g.is_dry(c) for c in g.my_chars(p))


@condition("opposing_classification_present")
def _cond_opposing_classification_present(g, p, ctx, cond):
    return any(has_classification(g, c, cond.get("classification"))
               and not abilities.has_ward(g, c) for c in g.opp_chars(p))


@condition("you_discarded_this_turn")
def _cond_you_discarded_this_turn(g, p, ctx, cond):
    """You discarded a card (from hand) this turn -- Maximus NO ESCAPE."""
    return ("discarded", p) in g.turn_flags


@condition("any_of")
def _cond_any_of(g, p, ctx, cond):
    return any(check_condition(g, p, ctx, c) for c in cond.get("any_of") or [])


@condition("healed_this_turn")
def _cond_healed_this_turn(g, p, ctx, cond):
    return ("healed", p) in g.turn_flags


@condition("you_have_char_with_willpower")
def _cond_you_have_char_with_willpower(g, p, ctx, cond):
    me = ctx.get("char") if cond.get("other") else None
    return any(g.eff_willpower(c) >= cond.get("min", 4) for c in g.my_chars(p)
               if me is None or c.uid != me.uid)


@condition("opponent_more_chars")
def _cond_opponent_more_chars(g, p, ctx, cond):
    return len(list(g.opp_chars(p))) > len(list(g.my_chars(p)))


@condition("played_class_this_turn")
def _cond_played_class_this_turn(g, p, ctx, cond):
    return ("played_class", p, cond.get("classification")) in g.turn_flags


@condition("song_was_sung")
def _cond_song_was_sung(g, p, ctx, cond):
    return bool(getattr(g, "singers", None))


@condition("classification_count_at_least")
def _cond_classification_count_at_least(g, p, ctx, cond):
    return sum(1 for c in g.my_chars(p)
               if has_classification(g, c, cond.get("classification"))) \
        >= cond.get("count", 1)


@condition("item_in_discard")
def _cond_item_in_discard(g, p, ctx, cond):
    src = ctx.get("source")
    return any(c.is_item and (src is None or c is not getattr(src, "card", None))
               for c in g.players[p].discard)


@condition("exerted_item")
def _cond_exerted_item(g, p, ctx, cond):
    return any(i.exerted for i in g.items[p])


@condition("no_challenge_this_turn")
def _cond_no_challenge_this_turn(g, p, ctx, cond):
    return ("challenged", p) not in g.turn_flags


@condition("challenged_this_turn")
def _cond_challenged_this_turn(g, p, ctx, cond):
    return ("challenged", p) in g.turn_flags


def _cond_hand_size_at_least2(g, p, ctx, cond):
    return len(g.players[p].hand) >= cond.get("count", 1)


@condition("discard_left_this_turn")
def _cond_discard_left_this_turn(g, p, ctx, cond):
    """A card left a player's discard this turn (either player's)."""
    return any(pl.discard_left for pl in g.players)


@condition("loc_had_exerted_here")
def _cond_loc_had_exerted_here(g, p, ctx, cond):
    loc = ctx.get("loc") or ctx.get("source")
    return bool(getattr(loc, "had_exerted_here", False))


@condition("has_boost_target")
def _cond_has_boost_target(g, p, ctx, cond):
    me = ctx.get("source")
    return any(abilities.boost_cost(o.card) is not None
               and getattr(o, "uid", None) != getattr(me, "uid", None)
               for o in list(g.my_chars(p)) + list(g.my_locs(p)))


@condition("opposing_exerted_present")
def _cond_opposing_exerted_present(g, p, ctx, cond):
    return any(c.exerted and not abilities.has_ward(g, c) for c in g.opp_chars(p))


@condition("opposing_bodyguard_or_item")
def _cond_opposing_bodyguard_or_item(g, p, ctx, cond):
    return any(g.has_bodyguard(c) and not abilities.has_ward(g, c)
               for c in g.opp_chars(p)) or any(
        not item_has_ward(g, i) for i in g.opp_items(p))


@condition("opponent_has_item")
def _cond_opponent_has_item(g, p, ctx, cond):
    return any(not item_has_ward(g, i) for i in g.opp_items(p))


def _any_card_under(g, p):
    return any(_cards_under(o) for o in list(g.my_chars(p)) + list(g.my_locs(p)))


@condition("any_card_under")
def _cond_any_card_under(g, p, ctx, cond):
    """You have a character or location in play with a card under them
    ("characters_only": Wilden Lightfoot)."""
    if cond.get("characters_only"):
        return any(_cards_under(c) for c in g.my_chars(p))
    return _any_card_under(g, p)


@condition("played_char_min_cost")
def _cond_played_char_min_cost(g, p, ctx, cond):
    return any(isinstance(f, tuple) and len(f) == 3 and f[0] == "played_char_cost"
               and f[1] == p and f[2] >= cond.get("min", 5) for f in g.turn_flags)


@condition("ctx_banished_in_challenge")
def _cond_ctx_banished_in_challenge(g, p, ctx, cond):
    return ctx.get("cause") == "challenge"


@condition("you_have_location")
def _cond_you_have_location(g, p, ctx, cond):
    return bool(list(g.my_locs(p)))


@condition("opposing_matching_present")
def _cond_opposing_matching_present(g, p, ctx, cond):
    return any(_char_matches(g, c, cond.get("filter"))
               and not abilities.has_ward(g, c) for c in g.opp_chars(p))


@condition("opponent_has_exerted")
def _cond_opponent_has_exerted(g, p, ctx, cond):
    return any(c.exerted for c in g.opp_chars(p))


@condition("named_all_in_play")
def _cond_named_all_in_play(g, p, ctx, cond):
    have = {c.card.base_name for c in g.my_chars(p)}
    return all(n in have for n in cond.get("names") or [])


@condition("opponent_more_cards")
def _cond_opponent_more_cards(g, p, ctx, cond):
    return g.max_opp(p, "hand_size") > len(g.players[p].hand)


@condition("char_here")
def _cond_char_here(g, p, ctx, cond):
    loc = ctx.get("source")
    return loc is not None and any(c.location == getattr(loc, "uid", None)
                                   for c in g.my_chars(p))


@condition("char_here_can_move")
def _cond_char_here_can_move(g, p, ctx, cond):
    """A character of yours here that may move, and another location of yours
    to move it to (Carl's House - Flying High)."""
    loc = ctx.get("source")
    here = getattr(loc, "uid", None)
    if loc is None or not any(l.uid != here for l in g.my_locs(p)):
        return False
    return any(c.location == here and A.can_move_to_locations(g, c)
               for c in g.my_chars(p))


@condition("hand_has")
def _cond_hand_has(g, p, ctx, cond):
    return any(_card_matches(c, cond.get("filter")) for c in g.players[p].hand)


@condition("hand_has_type")
def _hand_has_type(g, p, ctx, cond):
    return any(_card_matches(c, cond.get("filter")) for c in g.players[p].hand)


@condition("opposing_matching")
def _opposing_matching(g, p, ctx, cond):
    return any(_matches(g, c, cond.get("filter")) for c in g.opp_chars(p))


@condition("own_matching")
def _own_matching(g, p, ctx, cond):
    me = ctx.get("source") or ctx.get("char")
    n = sum(1 for c in g.my_chars(p)
            if _matches(g, c, cond.get("filter"))
            and not (cond.get("other") and me is not None
                     and c.uid == getattr(me, "uid", None)))
    return n >= cond.get("min", 1)


@condition("opponent_lore_at_least")
def _opponent_lore_at_least(g, p, ctx, cond):
    return any(g.players[q].lore >= cond.get("amount", 1) for q in g.opponents(p))


@condition("opponent_hand_empty")
def _opponent_hand_empty(g, p, ctx, cond):
    return any(not g.players[q].hand for q in g.opponents(p))


@condition("self_strength_at_least")
def _self_strength_at_least(g, p, ctx, cond):
    me = ctx.get("char")
    return me is not None and g.eff_strength(me) >= cond.get("count", 1)


@condition("challenge_target_damaged")
def _challenge_target_damaged(g, p, ctx, cond):
    """This character is challenging a damaged character right now (Raya -
    Leader of Heart)."""
    cc = getattr(g, "challenge_ctx", None)
    me = ctx.get("char")
    if not cc or me is None or cc[0] != me.uid:
        return False
    d = g.chars.get(cc[1])
    return d is not None and d.damage > 0


@condition("not")
def _not(g, p, ctx, cond):
    return not check_condition(g, p, ctx, cond.get("cond"))


@condition("challenge_target_matches")
def _challenge_target_matches(g, p, ctx, cond):
    """This character is challenging a matching character right now (Peter
    Pan - Pirate's Bane: a Pirate)."""
    cc = getattr(g, "challenge_ctx", None)
    me = ctx.get("char")
    if not cc or me is None or cc[0] != me.uid:
        return False
    d = g.chars.get(cc[1])
    return d is not None and _char_matches(g, d, cond.get("filter"))


@condition("own_location_damaged")
def _own_location_damaged(g, p, ctx, cond):
    return any(l.damage > 0 for l in g.my_locs(p))


@condition("opponent_target_present")
def _opponent_target_present(g, p, ctx, cond):
    """An opposing character, location or item exists to aim at."""
    kinds = cond.get("kinds", ["character"])
    if "character" in kinds and any(True for _ in g.opp_chars(p)):
        return True
    if "location" in kinds and any(True for _ in g.opp_locs(p)):
        return True
    if "item" in kinds and any(g.items[q] for q in g.opponents(p)):
        return True
    return False


@condition("turn_flag")
def _turn_flag(g, p, ctx, cond):
    me = ctx.get("source") or ctx.get("char")
    return ("lflag", cond.get("flag"), getattr(me, "uid", None)) in g.turn_flags


@condition("no_other_quested")
def _no_other_quested(g, p, ctx, cond):
    """No character other than this one has quested this turn (Isabela
    Madrigal - Golden Child)."""
    me = ctx.get("char")
    return not any(isinstance(f, tuple) and len(f) == 2 and f[0] == "quested_uid"
                   and (me is None or f[1] != me.uid) for f in g.turn_flags)


@condition("hand_shares_name_with_board")
def _hand_shares_name_with_board(g, p, ctx, cond):
    """A character card in hand shares a name with another of your
    characters in play (Hades - Double Dealer)."""
    me = ctx.get("source") or ctx.get("char")
    if ctx.get("banished_name"):       # re-checked after the cost was paid
        names = {ctx["banished_name"]}
    else:
        names = {c.card.base_name for c in g.my_chars(p)
                 if me is None or c.uid != getattr(me, "uid", None)}
    return any(c.is_character and c.base_name in names for c in g.players[p].hand)


@condition("exerted_char_here")
def _exerted_char_here(g, p, ctx, cond):
    loc = ctx.get("source")
    return any(c.exerted and c.location == getattr(loc, "uid", -1)
               for c in g.my_chars(p))


@condition("strongest_char")
def _strongest_char(g, p, ctx, cond):
    """You have a character with more Strength than each opposing character
    (Flynn Rider - Frenemy)."""
    mine_ = [g.eff_strength(c) for c in g.my_chars(p)]
    theirs = [g.eff_strength(c) for c in g.opp_chars(p)]
    return bool(mine_) and max(mine_) > max(theirs or [-1])


@condition("ready_item_present")
def _ready_item_present(g, p, ctx, cond):
    return any(not i.exerted for i in g.items[p])


@condition("more_items_than_opponents")
def _more_items_than_opponents(g, p, ctx, cond):
    n = len(g.items[p])
    return all(n > len(g.items[q]) for q in g.opponents(p))


@condition("self_reckless")
def _self_reckless(g, p, ctx, cond):
    me = ctx.get("char")
    return me is not None and A.has_reckless(g, me)


@condition("last_challenge_target_damaged")
def _last_challenge_target_damaged(g, p, ctx, cond):
    """The challenge that just happened was against a damaged character
    (snapshot taken as it began)."""
    lc = getattr(g, "last_challenge", None)
    return bool(lc and lc[2])


@condition("self_challenging")
def _self_challenging(g, p, ctx, cond):
    cc = getattr(g, "challenge_ctx", None)
    me = ctx.get("char")
    return bool(cc and me is not None and cc[0] == me.uid)


@condition("damaged_char_here")
def _damaged_char_here(g, p, ctx, cond):
    loc = ctx.get("source")
    return any(c.damage > 0 and c.location == getattr(loc, "uid", -1)
               for c in g.my_chars(p))


@condition("chars_here_at_least")
def _chars_here_at_least(g, p, ctx, cond):
    loc = ctx.get("source")
    return sum(1 for c in g.my_chars(p)
               if c.location == getattr(loc, "uid", -1)) >= cond.get("count", 1)


@condition("inked_this_turn_exactly")
def _inked_this_turn_exactly(g, p, ctx, cond):
    return _ink_count(g, p) == cond.get("count", 2)


@condition("moved_from_location")
def _moved_from_location(g, p, ctx, cond):
    return getattr(g, "last_move_from", None) is not None


@condition("char_here_matching")
def _char_here_matching(g, p, ctx, cond):
    loc = ctx.get("source")
    return any(c.location == getattr(loc, "uid", -1)
               and _char_matches(g, c, cond.get("filter"))
               for c in g.my_chars(p))


@condition("opponent_discard_count")
def _opponent_discard_count(g, p, ctx, cond):
    return any(len(g.players[q].discard) >= cond.get("count", 1)
               for q in g.opponents(p))


@condition("more_cards_than_opponents")
def _more_cards_than_opponents(g, p, ctx, cond):
    n = len(g.players[p].hand)
    return all(n > len(g.players[q].hand) for q in g.opponents(p))


@condition("attacker_damaged")
def _attacker_damaged(g, p, ctx, cond):
    a = ctx.get("attacker")
    return a is not None and a.damage > 0


@condition("played_not_song")
def _played_not_song(g, p, ctx, cond):
    c = ctx.get("played_card")
    return c is not None and not getattr(c, "is_song", False)


@condition("shifted_card_matches")
def _shifted_card_matches(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and _card_matches(ch.card, cond.get("filter"))


@condition("own_damaged_this_turn")
def _own_damaged_this_turn(g, p, ctx, cond):
    return ("char_damaged", p) in g.turn_flags


@condition("any_in_play")
def _any_in_play(g, p, ctx, cond):
    return any(_char_matches(g, c, cond.get("filter")) for c in g.chars.values())


@condition("challenges_this_turn_exactly")
def _challenges_this_turn_exactly(g, p, ctx, cond):
    n = max([f[2] for f in g.turn_flags if isinstance(f, tuple) and len(f) == 3
             and f[0] == "chal_n" and f[1] == p] or [0])
    return n == cond.get("count", 2)


@condition("source_damaged")
def _source_damaged(g, p, ctx, cond):
    src = ctx.get("source")
    return bool(getattr(src, "damage", 0))


@condition("damaged_in_play_at_least")
def _damaged_in_play_at_least(g, p, ctx, cond):
    return sum(1 for c in g.chars.values() if c.damage > 0) >= cond.get("count", 5)


@condition("inked_this_turn")
def _inked_this_turn(g, p, ctx, cond):
    return "inked" in g.turn_flags or _ink_count(g, p) > 0


@condition("cast_by")
def _cond_cast_by(g, p, ctx, cond):
    """A character with one of these classifications cast this spell (Reveal
    to Me)."""
    ch = g.chars.get((ctx.get("params") or {}).get("cast_by"))
    return ch is not None and any(has_classification(g, ch, c)
                                  for c in cond["classification_any"])


@condition("banished_own_class")
def _cond_banished_own_class(g, p, ctx, cond):
    """The character banished by banish_own_then had this classification
    (Lyle Tiberius Rourke - In It for Himself)."""
    card = ctx.get("banished_card")
    return card is not None and cond["classification"] in card.classifications


@condition("ctx_strength_at_least")
def _cond_ctx_strength_at_least(g, p, ctx, cond):
    """The character this trigger is about has N or more Strength (Trixie -
    Fully Armored Dinosaur). "Banishes in a challenge" triggers run just
    before the loser leaves play, so its buffs still count."""
    ch = ctx.get("char")
    return ch is not None and g.eff_strength(ch) >= cond.get("strength", 1)


@condition("card_in_discard")
def _cond_card_in_discard(g, p, ctx, cond):
    """A matching card is in your discard (Phoenix Gem)."""
    return any(_card_matches(c, cond.get("filter")) for c in g.players[p].discard)


@condition("inkwell_names_at_least")
def _cond_inkwell_names_at_least(g, p, ctx, cond):
    """N or more matching cards with different names in your inkwell (Hades -
    Dark Usurper)."""
    return len({c.base_name for c in g.players[p].ink_cards
                if _card_matches(c, cond.get("filter"))}) >= cond.get("count", 1)


# Bound at the bottom: these modules import schema themselves.
from .. import abilities  # noqa: E402
from .. import abilities as A  # noqa: E402
