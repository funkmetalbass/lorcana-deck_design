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

_REGISTRY = None


def _opp_players(g, p, ctx=None, default="each"):
    """The opponents an "opponent" effect of p's hits.

    With 2 players: the opponent. With more, read the source card's text:
    "each opponent"/"opponents" -> every living opponent; "chosen opponent",
    "chosen player" or "an opponent" -> one opponent (g.target_opponent, the
    leader; see its docstring). Otherwise `default` ("each" or "chosen").
    """
    if g.n == 2:
        return [1 - p]
    card = (ctx or {}).get("card")
    t = card.text.lower() if card is not None else ""
    if "each opponent" in t:
        mode = "each"
    elif "chosen opponent" in t or "chosen player" in t:
        mode = "chosen"
    else:
        mode = default
    if mode == "each":
        return g.opponents(p)
    q = g.target_opponent(p)
    return [q] if q is not None else []
_HERE = os.path.dirname(__file__)
MANUAL_PATH = os.path.join(_HERE, "abilities_manual.json")
AUTO_PATH = os.path.join(_HERE, "abilities_auto.json")   # not present yet


def registry():
    """Load and merge ability data. Manual entries override auto entries."""
    global _REGISTRY
    if _REGISTRY is None:
        merged = {}
        if os.path.exists(AUTO_PATH):
            with open(AUTO_PATH) as f:
                merged.update(json.load(f))
        if os.path.exists(MANUAL_PATH):
            with open(MANUAL_PATH) as f:
                merged.update(json.load(f))
        # "You may" entries (optional: true) get a stable id so the engine
        # can offer accept / decline as separate actions for MCTS to search.
        for name, ents in merged.items():
            if not isinstance(ents, list):
                continue
            for i, e in enumerate(ents):
                if isinstance(e, dict) and e.get("optional"):
                    e.setdefault("may_id", f"{name}#{i}")
        _REGISTRY = merged
    return _REGISTRY


_HAND = None


def _hand_implemented():
    global _HAND
    if _HAND is None:
        try:
            from .abilities import HAND_IMPLEMENTED
            _HAND = set(HAND_IMPLEMENTED)
        except Exception:
            _HAND = set()
    return _HAND


_ENTRIES_CACHE = {}
_EMPTY = ()


def entries_for(card_name, trigger):
    # A card implemented in Python must never also run schema entries, or its
    # effects would double-apply. Manual entries are exempt (they are authored
    # deliberately and are expected to be the single source for that card).
    #
    # Pure function of (card_name, trigger) over immutable JSON, so memoized:
    # this was rebuilding a list several million times per search. The returned
    # sequence is SHARED -- callers must treat it as read-only.
    key = (card_name, trigger)
    hit = _ENTRIES_CACHE.get(key)
    if hit is not None:
        return hit
    if card_name in _hand_implemented() and card_name not in registry_manual_names():
        out = _EMPTY
    else:
        ents = registry().get(card_name) or _EMPTY
        out = [e for e in ents
               if isinstance(e, dict) and e.get("trigger") == trigger] or _EMPTY
    _ENTRIES_CACHE[key] = out
    return out


_MANUAL_NAMES = None


def registry_manual_names():
    global _MANUAL_NAMES
    if _MANUAL_NAMES is None:
        names = set()
        if os.path.exists(MANUAL_PATH):
            try:
                with open(MANUAL_PATH) as f:
                    names = set(k for k in json.load(f).keys()
                                if not k.startswith("_"))
            except Exception:
                names = set()
        _MANUAL_NAMES = names
    return _MANUAL_NAMES


def has_schema_entry(card_name):
    ents = registry().get(card_name)
    return bool(ents)


# ---------------------------------------------------------------------
# Conditions. Each takes (g, p, ctx) -> bool. ctx may contain 'char'
# (the acting CharInPlay) and 'card'.
# ---------------------------------------------------------------------
def _cond_your_other_classification_count(g, p, ctx, cond):
    me = ctx.get("char")
    n = sum(1 for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and cond["classification"] in c.card.classifications)
    return n >= cond.get("min", 1)


def _cond_your_other_character_count(g, p, ctx, cond):
    """Count characters you control other than the acting one (any
    classification). Powers OHANA-style 'if you have N or more other
    characters in play' triggers."""
    me = ctx.get("char")
    n = sum(1 for c in g.my_chars(p) if me is None or c.uid != me.uid)
    return n >= cond.get("min", 1)


def _cond_you_have_named(g, p, ctx, cond):
    return any(c.card.base_name == cond["name"] for c in g.my_chars(p))


def _cond_opponent_ahead(g, p, ctx, cond):
    return g.max_opp(p, "lore") > g.players[p].lore


def _cond_cards_played_this_turn(g, p, ctx, cond):
    """You've played N or more cards this turn (Enigmatic Inkcaster)."""
    return g.cards_played[p] >= cond.get("count", 2)


def _cond_named_banished_this_turn(g, p, ctx, cond):
    """A character with this base name was banished this turn, either side
    (Buzz's Arm MISSING PIECE)."""
    return ("banished_base", cond.get("name")) in g.turn_flags


def _cond_inkwell_all_exerted(g, p, ctx, cond):
    """All cards in your inkwell are exerted (Randall Boggs). ink_ready is the
    unexerted count, so this is simply having spent everything."""
    return g.players[p].ink_total > 0 and g.players[p].ink_well == 0


def _cond_has_card_under(g, p, ctx, cond):
    """There is a card under this character, from Boost or from being shifted
    onto (Ursula - Whisper of Vanessa)."""
    ch = ctx.get("char")
    if ch is None:
        return False
    return bool(getattr(ch, "boosted", None) or getattr(ch, "under", None))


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


def _cond_first_turn_on_the_draw(g, p, ctx, cond):
    """It is your first turn and you were not the first player.

    g.turn is a global half-turn counter incremented once per player turn,
    and player 0 always starts (engine.Game sets active = 0 and start() does
    not flip it), so seat p's first turn is turn p + 1 (turn 2 for the
    second player of a 2-player game).
    """
    return p != 0 and g.turn == p + 1


def _cond_self_undamaged(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and ch.damage == 0


def _cond_classification_in_play(g, p, ctx, cond):
    """A character with this classification is in play, on either side
    (Incrediboy NERDING OUT says 'is in play', not 'you have')."""
    want = set(cond.get("any_of") or [cond.get("name")]) - {None}
    return any(c.card.classifications & want for c in g.chars.values())


def _cond_played_via_shift(g, p, ctx, cond):
    """This character was played by shifting onto another (Omnidroid V.9)."""
    return bool((ctx.get("params") or {}).get("shift"))


def _cond_hand_size_at_least(g, p, ctx, cond):
    """You have N or more cards in hand (Demona STONE BY DAY)."""
    return len(g.players[p].hand) >= cond.get("count", 1)


def _cond_discarded_this_turn(g, p, ctx, cond):
    """You discarded a card this turn (Discarded Armor FOUND EQUIPMENT).
    engine.discard_card already keeps this count for Milo."""
    return g.turn_discards.get(p, 0) > 0


def _cond_opposing_damaged_present(g, p, ctx, cond):
    """There is a choosable damaged opposing character. Gates abilities whose
    cost is paid up front (Lord MacGuffin enters exerted) so the cost is never
    paid for nothing."""
    from . import abilities
    return abilities._best_opp_char(
        g, p, cond=lambda gg, c: c.damage > 0, notify=False) is not None


def _cond_opponent_has_more_lore(g, p, ctx, cond):
    return g.max_opp(p, "lore") > g.players[p].lore


def _cond_opposing_damaged_in_play(g, p, ctx, cond):
    """An opposing damaged character is in play. Unlike
    opposing_damaged_present this does not care about Ward, because it is a
    static check rather than a choice (The Queen - Evil Ruler)."""
    return any(c.damage > 0 for c in g.opp_chars(p))


def _cond_discards_this_turn_at_least(g, p, ctx, cond):
    """N or more cards were put into your discard this turn (Helga
    Sinclair). engine.turn_discards already counts banishes and discards."""
    return g.turn_discards.get(p, 0) >= cond.get("count", 1)


def _cond_played_another_character(g, p, ctx, cond):
    """You played another character this turn (Donald Duck - Distracted
    Traveler). The engine records this flag after each character resolves."""
    return ("played_char", p) in g.turn_flags


def _cond_named_character_in_play(g, p, ctx, cond):
    return any(c.card.base_name == cond.get("name") for c in g.my_chars(p))


def _cond_opponents_turn(g, p, ctx, cond):
    """It is not your turn (Yao - Snow Warrior)."""
    return g.active != p


def _cond_character_here(g, p, ctx, cond):
    """You have a character at this location (Paradise Falls)."""
    loc = ctx.get("loc")
    if loc is None:
        return False
    return any(c.location == loc.uid for c in g.my_chars(p))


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


def _cond_self_at_location(g, p, ctx, cond):
    """This character is at a location (Shenzi I'LL HANDLE THIS)."""
    ch = ctx.get("char")
    return ch is not None and ch.location is not None


def _cond_being_challenged(g, p, ctx, cond):
    """This character is the defender in the challenge being resolved
    (Enchantress TRUE FORM). engine._challenge sets challenge_ctx."""
    ch = ctx.get("char")
    cc = getattr(g, "challenge_ctx", None)
    return ch is not None and cc is not None and cc[1] == ch.uid


def _cond_self_exerted(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and ch.exerted


def _cond_self_damaged(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and ch.damage > 0


def _cond_your_turn(g, p, ctx, cond):
    return g.active == p


def _cond_all_of(g, p, ctx, cond):
    """Every sub-condition must hold (Milo Thatch: your turn AND 2+ discards)."""
    return all(check_condition(g, p, ctx, c) for c in cond.get("all_of") or [])


def _cond_classification_banished_this_turn(g, p, ctx, cond):
    """A character with this classification was banished this turn
    (Wind-Up Frog ADDED TRACTION). engine.on_banish records the tags."""
    return ("banished_class", cond.get("name")) in g.turn_flags


def _cond_you_have_char_with_strength(g, p, ctx, cond):
    """You control a character with Strength >= N (Mulan - Ready for Battle
    FIGHTING SPIRIT)."""
    n = cond.get("strength", 1)
    return any(g.eff_strength(c) >= n for c in g.my_chars(p))


def _cond_you_have_damaged_character(g, p, ctx, cond):
    return any(c.damage > 0 for c in g.my_chars(p))


def _cond_others_with_strength(g, p, ctx, cond):
    """N or more OTHER characters of yours with Strength >= X
    (Elisa Maza - Intrepid Investigator)."""
    me = ctx.get("char")
    n = sum(1 for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and g.eff_strength(c) >= cond.get("strength", 1))
    return n >= cond.get("count", 1)


def _cond_keyword_character_here(g, p, ctx, cond):
    """A character with this keyword is at this location (Game Preserve)."""
    from . import abilities
    loc = ctx.get("loc")
    if loc is None:
        return False
    fn = {"evasive": abilities.has_evasive, "ward": abilities.has_ward,
          "reckless": abilities.has_reckless}.get(
              cond.get("keyword", "evasive").lower())
    if fn is None:
        return False
    return any(c.location == loc.uid and fn(g, c) for c in g.chars.values())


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


def _cond_character_banished_this_turn(g, p, ctx, cond):
    """Any character was banished this turn, either side
    (Mother Gothel - Underhanded Schemer)."""
    return ("banished_this_turn",) in g.turn_flags


def _cond_opponent_more_inkwell(g, p, ctx, cond):
    """An opponent has more cards in their inkwell than you
    (Heihei, Webby Vanderquack)."""
    return g.max_opp(p, "ink_total") > g.players[p].ink_total


def _cond_song_played_this_turn(g, p, ctx, cond):
    """You played a song this turn (Powerline - Musical Superstar)."""
    return ("song_played", p) in g.turn_flags


def _cond_opponent_lore_at_most(g, p, ctx, cond):
    return any(g.players[q].lore <= cond.get("amount", 0) for q in g.opponents(p))


def _cond_opponent_ready_characters(g, p, ctx, cond):
    """The opponent has N or more ready (unexerted) characters in play."""
    n = sum(1 for c in g.opp_chars(p) if not c.exerted)
    return n >= cond.get("count", 1)


def _cond_banished_in_challenge(g, p, ctx, cond):
    """A character was banished in a challenge this turn. "opposing" scopes
    it to the other player's characters (Card Advantage, Chief)."""
    if cond.get("side") == "opposing":
        return any(("chal_banish", q) in g.turn_flags for q in g.opponents(p))
    return any(("chal_banish", who) in g.turn_flags for who in range(g.n))


def _cond_can_move_damage_here(g, p, ctx, cond):
    """This location has damage and there is somewhere to move it to.
    Without this the ability is offered every turn as a dead action."""
    src = ctx.get("loc") or ctx.get("source")
    if src is None or getattr(src, "damage", 0) <= 0:
        return False
    return any(l.uid != src.uid for l in g.locs.values())


def _cond_hand_empty(g, p, ctx, cond):
    return not g.players[p].hand


def _cond_no_named_character(g, p, ctx, cond):
    """You do NOT control a character with this name (Launchpad's 'unless')."""
    return not any(c.card.base_name == cond.get("name")
                   for c in g.my_chars(p))


_CONDITIONS = {
    "can_move_damage_here": _cond_can_move_damage_here,
    "you_have_character_with_strength": _cond_you_have_char_with_strength,
    "hand_empty": _cond_hand_empty,
    "no_named_character": _cond_no_named_character,
    "banished_in_challenge_this_turn": _cond_banished_in_challenge,
    "opponent_lore_at_most": _cond_opponent_lore_at_most,
    "opponent_ready_characters": _cond_opponent_ready_characters,
    "song_played_this_turn": _cond_song_played_this_turn,
    "opponent_more_inkwell": _cond_opponent_more_inkwell,
    "character_banished_this_turn": _cond_character_banished_this_turn,
    "put_card_under_this_turn": _cond_put_card_under_this_turn,
    "keyword_character_here": _cond_keyword_character_here,
    "you_have_damaged_character": _cond_you_have_damaged_character,
    "others_with_strength": _cond_others_with_strength,
    "all_of": _cond_all_of,
    "classification_banished_this_turn": _cond_classification_banished_this_turn,
    "self_damaged": _cond_self_damaged,
    "your_turn": _cond_your_turn,
    "self_at_location": _cond_self_at_location,
    "being_challenged": _cond_being_challenged,
    "self_exerted": _cond_self_exerted,
    "character_here": _cond_character_here,
    "permanent_with_card_under": _cond_permanent_with_card_under,
    "opponent_has_more_lore": _cond_opponent_has_more_lore,
    "opposing_damaged_in_play": _cond_opposing_damaged_in_play,
    "discards_this_turn_at_least": _cond_discards_this_turn_at_least,
    "played_another_character": _cond_played_another_character,
    "named_character_in_play": _cond_named_character_in_play,
    "opponents_turn": _cond_opponents_turn,
    "discarded_this_turn": _cond_discarded_this_turn,
    "opposing_damaged_present": _cond_opposing_damaged_present,
    "hand_size_at_least": _cond_hand_size_at_least,
    "self_undamaged": _cond_self_undamaged,
    "classification_in_play": _cond_classification_in_play,
    "played_via_shift": _cond_played_via_shift,
    "you_have_classification": _cond_you_have_classification,
    "first_turn_on_the_draw": _cond_first_turn_on_the_draw,
    "damage_would_banish": _cond_damage_would_banish,
    "damage_to_move": _cond_damage_to_move,
    "inkwell_all_exerted": _cond_inkwell_all_exerted,
    "has_card_under": _cond_has_card_under,
    "you_have_keyword": _cond_you_have_keyword,
    "cards_played_this_turn": _cond_cards_played_this_turn,
    "named_banished_this_turn": _cond_named_banished_this_turn,
    "your_other_classification_count": _cond_your_other_classification_count,
    "your_other_character_count": _cond_your_other_character_count,
    "you_have_named": _cond_you_have_named,
    "opponent_ahead": _cond_opponent_ahead,
}


def check_condition(g, p, ctx, cond):
    if not cond:
        return True
    fn = _CONDITIONS.get(cond.get("type"))
    if fn is None:
        g.emit(f"schema: unknown condition {cond.get('type')} (skipped)")
        return False
    return fn(g, p, ctx, cond)


# ---------------------------------------------------------------------
# Effects. Each takes (g, p, ctx, eff).
# ---------------------------------------------------------------------
def _eff_draw(g, p, ctx, eff):
    """Draw N. "amount_if" + "if" swap in a larger amount when a condition
    holds (Everyone Knows Juanita: 3 instead of 2 with 10+ in discard)."""
    n = eff.get("amount", 1)
    if eff.get("if") is not None and check_condition(g, p, ctx, eff["if"]):
        n = eff.get("amount_if", n)
    g.draw(p, n)


def _eff_gain_lore(g, p, ctx, eff):
    g.gain_lore(p, eff.get("amount", 1), f"{ctx.get('card').base_name} (schema)")


def _eff_gain_lore_equal_to_exerted(g, p, ctx, eff):
    """Gain lore equal to another chosen exerted character's Lore.
    Heuristic choice: your own exerted character with the highest Lore,
    excluding the acting character itself."""
    me = ctx.get("char")
    cands = [c for c in g.my_chars(p)
             if c.exerted and (me is None or c.uid != me.uid)]
    if not cands:
        return
    tgt = max(cands, key=lambda c: g.eff_lore(c))
    amt = g.eff_lore(tgt)
    if amt > 0:
        g.gain_lore(p, amt, f"{ctx.get('card').base_name} (WHAT IS MY PATH?)")


def _eff_cost_reduce(g, p, ctx, eff):
    g.discounts.append({"owner": p, "amount": eff.get("amount", 1),
                        "filt": eff.get("filter", "character")})


def _resolve_target(g, p, ctx, spec):
    """Map a target spec string to a CharInPlay (or None)."""
    if spec in (None, "self"):
        # In a watcher, ctx["char"] is the card that triggered it and
        # ctx["source"] is the permanent whose ability this is. "self" means
        # the ability's owner, so prefer source when the two differ
        # (Basil - Tenacious Mouse buffs himself, not the Detective played).
        src = ctx.get("source")
        if src is not None and _obj_is_char(src):
            return src
        return ctx.get("char")
    if spec == "triggering":
        # "that character" in a watcher: the character the trigger is about
        # (ctx["char"]), never the ability's owner
        return ctx.get("char")
    if spec == "chosen_opposing":
        return abilities._best_opp_char(g, p)
    if spec == "strongest_opposing":
        # Strength debuffs: aim at their best attacker
        return abilities._best_opp_char(
            g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if spec == "chosen_character":
        # your strongest ready character (heuristic; buffs help attackers)
        mine = [c for c in g.my_chars(p)]
        if not mine:
            return None
        return max(mine, key=lambda c: (not c.exerted, g.eff_strength(c)))
    if spec == "best_quester":
        # your highest-Lore character (heuristic for evasion/protection grants,
        # which protect a quester rather than pump an attacker). Mirrors the
        # Gyro-Evac TAKE HER UP choice in abilities.py.
        mine = [c for c in g.my_chars(p)]
        if not mine:
            return None
        return max(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    return ctx.get("char")


def _eff_stat_mod(g, p, ctx, eff):
    """target: self | chosen_opposing | chosen_character;
    stat: str | lore; duration: eot | until_your_next."""
    target = _resolve_target(g, p, ctx, eff.get("target", "self"))
    if target is None:
        return
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    amount = eff.get("amount", 1)
    # Darkwing's Gas Device: -2 instead of -1 with Darkwing Duck in play
    if eff.get("if") is not None and check_condition(g, p, ctx, eff["if"]):
        amount = eff.get("amount_if", amount)
    if eff.get("per") == "songs_in_discard":
        # Though I Have to Say Goodbye: +1 per song card in your discard
        amount *= sum(1 for c in g.players[p].discard
                      if getattr(c, "is_song", False))
    g.effects.append({"kind": eff.get("stat", "str"), "target": target.uid,
                      "amount": amount, "until": until})
    g.emit(f"schema: {target.card.base_name} {amount:+d} "
           f"{eff.get('stat', 'str')}")


def _eff_deal_damage(g, p, ctx, eff):
    filt = eff.get("filter")
    # "another chosen character" must differ from one already hit by an
    # earlier clause of the same ability (Three Arrows).
    seen = set(ctx.get("damaged_uids") or set())
    excl = eff.get("exclude_previous")
    amount = eff.get("amount", 1)
    if amount == "source_strength":
        # Wasabi - Called into Battle TWIN BLADES: damage equal to this
        # character's Strength, to ANOTHER character than the one it hit.
        src = ctx.get("source")
        if src is None or not _obj_is_char(src):
            return
        amount = g.eff_strength(src)
        if ctx.get("char") is not None:
            seen.add(ctx["char"].uid)
        excl = True
    if filt or excl:
        def _ok(gg, c):
            if excl and c.uid in seen:
                return False
            return _char_matches(gg, c, filt) if filt else True
        tgt = abilities._best_opp_char(g, p, cond=_ok)
    else:
        tgt = _resolve_target(g, p, ctx, eff.get("target", "chosen_opposing"))
    if tgt is not None and amount > 0:
        ctx.setdefault("damaged_uids", set()).add(tgt.uid)
        g.deal_damage(tgt, amount,
                      apply_resist=not eff.get("ignore_resist", False))


def _eff_opponent_lose_lore(g, p, ctx, eff):
    for opp in _opp_players(g, p, ctx, "each"):
        if legacy.lore_protected(g, opp):         # Koda - Talkative Cub
            continue
        amt = min(eff.get("amount", 1), g.players[opp].lore)
        if amt:
            g.players[opp].lore -= amt
            g.emit(f"schema: P{opp} loses {amt} lore")


def _eff_draw_then_discard(g, p, ctx, eff):
    """'Draw N cards, then choose and discard M cards.' The discard is
    mandatory and part of the same effect, so it must not be skipped even
    when the draw whiffs on an empty deck. Heuristic choice: _worst_hand_card,
    the same picker Strike A Good Match and EYE FOR VALUE use."""
    g.draw(p, eff.get("draw", 2))
    for _ in range(eff.get("discard", 1)):
        if not g.players[p].hand:
            break
        d = abilities._worst_hand_card(g, p)
        g.players[p].hand.remove(d)
        g.discard_card(p, d)
        g.emit(f"{ctx.get('card').base_name} (schema) discards {d.name}")


def _eff_grant_keyword(g, p, ctx, eff):
    """Grant a keyword to a target for a duration. Prose-granted keywords are
    deliberately not parsed as printed (see ASSUMPTIONS), so they are modeled
    as timed entries in g.effects, which has_evasive() and friends consult.

    duration: eot | until_your_next (start of your next turn).
    """
    filt = eff.get("target_filter")
    if filt:
        # "chosen <classification> character" -- your own board, best quester
        pool = [c for c in g.my_chars(p)
                if filt.get("classification") in c.card.classifications]
        target = max(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c))) \
            if pool else None
    else:
        target = _resolve_target(g, p, ctx, eff.get("target", "self"))
    if target is None:
        return
    kw = eff.get("keyword", "evasive")
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    # Numeric keywords (Challenger +N, Resist +N) carry their value here;
    # challenger_bonus() and resist() sum g.effects entries by amount, so a
    # grant with amount 0 would be silently inert.
    g.effects.append({"kind": kw, "target": target.uid,
                      "amount": eff.get("amount", 0), "until": until})
    g.emit(f"schema: {target.card.base_name} gains {kw}"
           + (f" +{eff['amount']}" if eff.get("amount") else ""))


def _eff_opponent_discard(g, p, ctx, eff):
    for opp in _opp_players(g, p, ctx, "each"):
        if legacy.discard_protected(g, opp) \
                or legacy.discard_protected_always(g, opp):   # Magica, Kronk
            continue
        for _ in range(eff.get("amount", 1)):
            if g.players[opp].hand:
                c = abilities._worst_hand_card(g, opp)
                g.players[opp].hand.remove(c)
                g.discard_card(opp, c)
                g.emit(f"schema: P{opp} discards {c.name}")


# ---------------------------------------------------------------------
# Additional effects (Phase 4). Each takes (g, p, ctx, eff).
# ctx may carry "banished_cost" from a banish_own_char activation cost.
# ---------------------------------------------------------------------
def _card_matches(card, filt):
    """Match a Card object against a filter dict.

    "any_of" holds a list of sub-filters, any one of which is enough. My
    Adventure Book needs it: a non-character card OR a character named Kevin.
    """
    if not filt:
        return True
    if filt.get("any_of"):
        return any(_card_matches(card, f) for f in filt["any_of"])
    ct = filt.get("card_type")
    if ct == "character" and not card.is_character:
        return False
    if ct == "item" and not card.is_item:
        return False
    if ct == "action" and not card.is_action:
        return False
    if ct == "song" and not getattr(card, "is_song", False):
        return False
    if ct == "location" and not card.is_location:
        return False
    if ct == "non_character" and card.is_character:
        return False
    if filt.get("max_cost") is not None and card.cost > filt["max_cost"]:
        return False
    if filt.get("name") and card.base_name != filt["name"]:
        return False
    if filt.get("classification") \
            and filt["classification"] not in card.classifications:
        return False
    if filt.get("keyword") and card.kw(filt["keyword"]) is None:
        return False
    if filt.get("min_willpower") is not None \
            and (card.willpower or 0) < filt["min_willpower"]:
        return False
    if filt.get("non_song") and getattr(card, "is_song", False):
        return False
    return True


def _char_matches(g, ch, filt):
    """Match a CharInPlay against a filter dict."""
    if not filt:
        return True
    if filt.get("any_of"):
        return any(_char_matches(g, ch, f) for f in filt["any_of"])
    if filt.get("damaged") and ch.damage <= 0:
        return False
    if filt.get("max_strength") is not None \
            and g.eff_strength(ch) > filt["max_strength"]:
        return False
    if filt.get("min_strength") is not None \
            and g.eff_strength(ch) < filt["min_strength"]:
        return False
    if filt.get("max_cost") is not None and ch.card.cost > filt["max_cost"]:
        return False
    if filt.get("classification") \
            and filt["classification"] not in ch.card.classifications:
        return False
    if filt.get("singer") and not has_singer(g, ch):
        return False
    if filt.get("name") and ch.card.base_name != filt["name"]:
        return False
    if filt.get("has_boost") and abilities.boost_cost(ch.card) is None:
        return False
    return legacy.extra_matches(g, ch, filt)


def _eff_look_at_top(g, p, ctx, eff):
    """Look at the top N cards; put the best match into hand (or reveal it),
    put the rest on the bottom. Deck top is the END of the list."""
    pl = g.players[p]
    n = eff.get("count", 3)
    # Intense Research: look at 5 instead of 2 when an ink drop paid for it
    if eff.get("count_if") is not None \
            and check_condition(g, p, ctx, eff["count_if"]):
        n = eff.get("count_upgraded", n)
    if not pl.deck:
        return
    n = min(n, len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]        # index 0 == topmost
    filt = eff.get("filter")
    taken = None
    if eff.get("destination", "hand") == "hand":
        for _ in range(eff.get("take", 1)):   # "up to 3" (Never Too Far Apart)
            matches = [c for c in looked if _card_matches(c, filt)]
            if not matches:
                break
            # heuristic: take the most expensive legal hit (best card)
            taken = max(matches, key=lambda c: c.cost)
            looked.remove(taken)
            pl.hand.append(taken)
    # rest to the bottom of the deck (front of the list) in any order
    for c in reversed(looked):
        pl.deck.insert(0, c)
    g.emit(f"schema: looked at top {n}, "
           + (f"took {taken.name}" if taken else "took nothing"))


def _eff_banish_all(g, p, ctx, eff):
    """Banish every character on a side matching a filter."""
    side = eff.get("side", "opposing")
    filt = eff.get("filter")
    owners = {"opposing": g.opponents(p), "yours": [p], "all": g.seat_order(p)}[side]
    victims = [c for c in g.chars.values()
               if c.owner in owners and _char_matches(g, c, filt)]
    for c in victims:
        g.emit(f"schema: banishes {c.card.base_name}(P{c.owner})")
        g.banish_char(c, cause="effect")
        if g.winner is not None:
            return


def _eff_return_to_hand(g, p, ctx, eff):
    """Return a chosen character to its owner's hand.

    With zones=["character","item","location"] the choice widens to any
    permanent matching the filter (Vixey STEALING IN). Items and locations
    have no lore or strength to rank by, so cost is the tiebreak.
    """
    filt = eff.get("filter")
    side = eff.get("side", "opposing")
    zones = eff.get("zones")
    if zones and zones != ["character"]:
        return _return_permanent(g, p, eff, filt, side, zones)
    if side == "opposing":
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: _char_matches(gg, c, filt))
    else:
        pool = [c for c in g.my_chars(p) if _char_matches(g, c, filt)]
        tgt = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c))) \
            if pool else None
    if tgt is None:
        return
    g.chars.pop(tgt.uid, None)
    g.players[tgt.owner].hand.append(tgt.card)
    g.emit(f"schema: returns {tgt.card.base_name}(P{tgt.owner}) to hand")
    legacy.note_returned(g, tgt)


def _return_permanent(g, p, eff, filt, side, zones):
    owners = g.opponents(p) if side == "opposing" else [p]
    cands = []
    if "character" in zones:
        for o in owners:
            cands += [(c, "char") for c in g.my_chars(o)
                      if _char_matches(g, c, filt)
                      and not (o != p and abilities.has_ward(g, c))]
    if "item" in zones:
        for o in owners:
            cands += [(i, "item") for i in g.items[o]
                      if _card_matches(i.card, filt)
                      and not (o != p and item_has_ward(g, i))]
    if "location" in zones:
        for o in owners:
            cands += [(l, "loc") for l in g.my_locs(o)
                      if _card_matches(l.card, filt)]
    if not cands:
        return
    obj, kind = max(cands, key=lambda t: t[0].card.cost)
    owner = obj.owner
    if kind == "char":
        g.chars.pop(obj.uid, None)
    elif kind == "item":
        if obj in g.items[owner]:
            g.items[owner].remove(obj)
    else:
        g.locs.pop(obj.uid, None)
    g.players[owner].hand.append(obj.card)
    g.emit(f"schema: returns {obj.card.base_name}(P{owner}) to hand")
    legacy.note_returned(g, obj)
    if eff.get("then_owner_draws"):
        # Edna Mode - Fashion Designer: "its player draws a card"
        g.draw(owner, eff["then_owner_draws"])


def _eff_play_from_discard(g, p, ctx, eff):
    """Play a card from your discard for free."""
    pl = g.players[p]
    filt = eff.get("filter") or {"card_type": "character"}
    pool = [c for c in pl.discard if _card_matches(c, filt)]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    pl.discard.remove(pick)
    g.emit(f"schema: plays {pick.name} from discard (free)")
    g._play_card(p, pick, {}, free=True)


def _eff_play_from_hand_free(g, p, ctx, eff):
    """Play a card from hand for free, optionally capped by a cost ceiling.
    'max_cost_delta' is relative to ctx['banished_cost'] when present."""
    pl = g.players[p]
    filt = dict(eff.get("filter") or {"card_type": "character"})
    cap = eff.get("max_cost")
    if eff.get("max_cost_delta") is not None:
        base = ctx.get("banished_cost")
        if base is None:
            return
        cap = base + eff["max_cost_delta"]
    if cap is not None:
        filt["max_cost"] = cap if filt.get("max_cost") is None \
            else min(cap, filt["max_cost"])
    pool = [c for c in pl.hand if _card_matches(c, filt)]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    g.emit(f"schema: plays {pick.name} from hand (free)")
    g._play_card(p, pick, {}, free=True)



def _eff_mass_grant_keyword(g, p, ctx, eff):
    """Grant a keyword to every character on a side matching a filter
    (Potion of Malice MINDLESS RAGE)."""
    side = eff.get("side", "opposing")
    owners = {"opposing": g.opponents(p), "yours": [p], "all": g.seat_order(p)}[side]
    kw = eff.get("keyword", "reckless")
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    n = 0
    for c in list(g.chars.values()):
        if c.owner in owners and _char_matches(g, c, eff.get("filter")):
            g.effects.append({"kind": kw, "target": c.uid,
                              "amount": 0, "until": until})
            n += 1
    g.emit(f"schema: {n} character(s) gain {kw}")


def _eff_quest_lock(g, p, ctx, eff):
    """Up to N chosen characters can't quest until the start of your next
    turn (Strange Things). Modeled as a timed effect rather than a turn flag
    because the lock has to survive the opponent's turn."""
    n = eff.get("count", 1)
    until = "eot" if eff.get("duration") == "eot" else p
    picked = []
    for _ in range(n):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in [x.uid for x in picked]
            and _char_matches(gg, c, eff.get("filter")))
        if tgt is None:
            break                       # "up to": fewer targets is legal
        picked.append(tgt)
        g.effects.append({"kind": "no_quest", "target": tgt.uid,
                          "amount": 0, "until": until})
    if picked:
        g.emit("schema: quest-locks "
               + ", ".join(c.card.base_name for c in picked))


def _eff_banish_location(g, p, ctx, eff):
    """Banish chosen opposing location (Battering Ram BREAK THROUGH)."""
    locs = list(g.opp_locs(p))
    if not locs:
        return
    tgt = max(locs, key=lambda l: (g.loc_lore(l), l.card.cost))
    g.emit(f"schema: banishes location {tgt.card.base_name}")
    g.banish_loc(tgt)


def _eff_opponent_scatter(g, p, ctx, eff):
    """Chosen opponent picks 3 of their characters: one to hand, one to the
    bottom of their deck, one to the top (The Family Scattered).

    The opponent chooses, so the heuristic is theirs, not ours: they keep the
    best body (top of deck, drawn next turn), take the middle one back to
    hand, and bury the worst. With fewer than 3 characters, everything they
    have is scattered, cheapest destination first.
    """
    opp = g.target_opponent(p)
    if opp is None:
        return
    mine = list(g.my_chars(opp))
    if not mine:
        return
    ranked = sorted(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c),
                                         c.card.cost), reverse=True)
    picks = ranked[:3]
    dests = ["top", "hand", "bottom"][:len(picks)]
    for c, dest in zip(picks, dests):
        g.chars.pop(c.uid, None)
        if dest == "hand":
            g.players[opp].hand.append(c.card)
        elif dest == "top":
            g.players[opp].deck.append(c.card)      # top of deck == end
        else:
            g.players[opp].deck.insert(0, c.card)
        g.emit(f"schema: {c.card.base_name}(P{opp}) -> {dest}")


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
    return legacy.alt_cost_available(g, p, card)


def pay_alt_cost(g, p, card, eff):
    if eff.get("type") != "play_free_via_bottom":
        return legacy.pay_alt_cost(g, p, card, eff)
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
    total = legacy.cost_reduction_class(g, p, card)
    ctx = {"card": card, "char": None}
    # reductions granted by your permanents to cards with a name
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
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
            amount *= legacy.cost_per(g, p, per, e["effect"])
        total += amount
    return min(total, card.cost)



def _eff_draw_then_discard(g, p, ctx, eff):
    """Draw N, then choose and discard N (Violet Parr HEROIC SYNERGY).
    Drawing first matters: the new card is a legal discard."""
    from . import abilities
    n = eff.get("amount", 1)
    pl = g.players[p]
    g.draw(p, n)
    for _ in range(eff.get("discard", n)):
        if not pl.hand:
            break
        card = abilities._worst_hand_card(g, p)
        if card is None:
            break
        pl.hand.remove(card)
        g.discard_card(p, card)
        g.emit(f"schema: discards {card.name}")


def _eff_return_from_discard(g, p, ctx, eff):
    """Return a matching card from your discard to your hand."""
    pl = g.players[p]
    filt = eff.get("filter") or {}
    for _ in range(eff.get("count", 1)):      # "up to N" (Never Gonna Let You Cry)
        pool = [c for c in pl.discard if _card_matches(c, filt)]
        if not pool:
            return
        pick = max(pool, key=lambda c: c.cost)
        pl.discard.remove(pick)
        pl.hand.append(pick)
        g.emit(f"schema: returns {pick.name} from discard to hand")
        legacy.note_rfd(g, p, pick)               # Fix-It Felix - PSH


def _eff_return_cards_under(g, p, ctx, eff):
    """Return every card under this character to its owner's hand
    (Omnidroid - Ultimate Iteration RETURN ON INVESTMENT)."""
    ch = ctx.get("char")
    if ch is None or not ch.under:
        return
    n = len(ch.under)
    g.players[ch.owner].hand.extend(ch.under)
    ch.under = []
    g.emit(f"schema: returns {n} card(s) from under "
           f"{ch.card.base_name} to hand")


def _eff_sequence(g, p, ctx, eff):
    """Apply several effects as one indivisible resolution. Used for
    activated abilities whose text is more than one sentence, so the whole
    ability stays a single action with a single cost."""
    for inner in eff.get("effects") or []:
        apply_effect(g, p, ctx, inner)
        if g.winner is not None:
            return


def _eff_put_top_into_inkwell(g, p, ctx, eff):
    """Put the top card of your deck into your inkwell facedown and exerted.
    The inkwell is modelled as two counters, so an exerted card raises the
    total without raising what is ready this turn."""
    pl = g.players[p]
    if not pl.deck:
        return
    pl.ink_cards.append(pl.deck.pop())
    pl.ink_total += 1
    g.card_inked(p)
    g.emit("schema: puts the top card into the inkwell (exerted)")


def _eff_exert_all_inkwell(g, p, ctx, eff):
    """Exert every card in your inkwell (Sulley, Scream Canister)."""
    pl = g.players[p]
    if pl.ink_well:
        # Ink drops are counters, not cards: they are not exerted.
        g.emit(f"schema: exerts {pl.ink_well} inkwell card(s)")
        pl.ink_well = 0


def _eff_discard_to_bottom(g, p, ctx, eff):
    """Put cards from your discard on the bottom of your deck. "count" caps
    how many; omit it (or pass "all") to move every match. Returns nothing,
    but records whether it moved the full amount so a follow-on effect can be
    gated (Roller Bob only gets Rush if he actually moved 2)."""
    pl = g.players[p]
    filt = eff.get("filter")
    pool = [c for c in pl.discard if _card_matches(c, filt)]
    n = len(pool) if eff.get("count") in (None, "all") else eff["count"]
    if eff.get("require_full") and len(pool) < n:
        ctx["_moved_full"] = False
        return
    moved = pool[:n]
    for c in moved:
        pl.discard.remove(c)
        pl.deck.insert(0, c)          # bottom of deck is the front
    ctx["_moved_full"] = len(moved) >= n and n > 0
    if moved:
        g.emit(f"schema: puts {len(moved)} card(s) from discard "
               f"on the bottom of the deck")


def _eff_then_if_moved(g, p, ctx, eff):
    """Run an inner effect only if the preceding discard_to_bottom moved its
    full amount."""
    if ctx.get("_moved_full"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_discard_hand_then_return(g, p, ctx, eff):
    """Discard your hand, then return a card from your discard to your hand
    (Hercules - Young Rescuer HEROIC SACRIFICE). Only worth doing when the
    hand is small, so it is skipped above a threshold."""
    pl = g.players[p]
    if len(pl.hand) > eff.get("max_hand", 2):
        return
    n = len(pl.hand)
    pl.discard.extend(pl.hand)
    pl.hand.clear()
    g.emit(f"schema: discards {n} card(s) from hand")
    if pl.discard:
        pick = max(pl.discard, key=lambda c: c.cost)
        pl.discard.remove(pick)
        pl.hand.append(pick)
        g.emit(f"schema: returns {pick.name} to hand")


def _eff_opponent_banish_own(g, p, ctx, eff):
    """Each opponent chooses and banishes one of their own characters
    (Leviathan's Lair LOST TO THE DUNES). They choose, so they give up the
    least valuable body they control."""
    for opp in _opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(opp))
        if not pool:
            continue
        victim = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c),
                                          c.card.cost))
        g.emit(f"schema: P{opp} banishes {victim.card.base_name}")
        g.banish_char(victim, cause="effect")


def _eff_draw_per_card_under(g, p, ctx, eff):
    """Draw one card for each card that was under the character in ctx
    (Donald Duck - Fred Honeywell WELL WISHES)."""
    ch = ctx.get("char")
    if ch is None:
        return
    n = len(getattr(ch, "boosted", [])) + len(getattr(ch, "under", []))
    if n:
        g.draw(p, n)
        g.emit(f"schema: draws {n} for cards under "
               f"{ch.card.base_name}")


def _eff_move_other_here(g, p, ctx, eff):
    """Move one of your other characters to the location in ctx, for free
    (Goofy - Set for Adventure FAMILY VACATION)."""
    me = ctx.get("char")
    loc = ctx.get("loc")
    if loc is None:
        return
    pool = [c for c in g.my_chars(p)
            if c.location != loc.uid
            and (me is None or c.uid != me.uid)]
    if not pool:
        return
    buddy = max(pool, key=lambda c: g.eff_lore(c))
    buddy.location = loc.uid
    g.emit(f"schema: moves {buddy.card.base_name} to {loc.card.base_name}")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_put_top_under_source(g, p, ctx, eff):
    """Put the top card of your deck facedown under the source permanent
    (Graveyard of Christmas Future NEW ARRIVAL)."""
    src = ctx.get("source")
    pl = g.players[p]
    if src is None or not pl.deck:
        return
    store = getattr(src, "under", None)
    if store is None:
        store = getattr(src, "boosted", None)
    if store is None:
        return
    store.append(pl.deck.pop())
    g.emit(f"schema: puts a card under {src.card.base_name}")


def _eff_banish_chosen(g, p, ctx, eff):
    """Banish a chosen opposing character (Dragon Fire)."""
    from . import abilities
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.emit(f"schema: banishes {tgt.card.base_name}(P{tgt.owner})")
    g.banish_char(tgt, cause="effect")


def _eff_exert_all_opposing(g, p, ctx, eff):
    """Exert every opposing character matching a filter (Ghostly Tale).
    Mass and non-targeted, so it bypasses Ward on purpose."""
    n = 0
    for c in list(g.opp_chars(p)):
        if not c.exerted and _char_matches(g, c, eff.get("filter")):
            g.exert(c)
            n += 1
    g.emit(f"schema: exerts {n} opposing character(s)")


def _eff_draw_then_discard_random(g, p, ctx, eff):
    """Draw N, then discard one at random (Dangerous Plan). The engine has no
    randomness source here beyond the seeded rng, so the worst card is
    discarded -- a slightly favourable approximation, noted deliberately."""
    from . import abilities
    pl = g.players[p]
    g.draw(p, eff.get("amount", 1))
    for _ in range(eff.get("discard", 1)):
        if not pl.hand:
            break
        card = abilities._worst_hand_card(g, p)
        if card is None:
            break
        pl.hand.remove(card)
        g.discard_card(p, card)
        g.emit(f"schema: discards {card.name}")


def _eff_mill_self(g, p, ctx, eff):
    """Put the top N cards of your deck into your discard
    (Preston Whitmore PRICE OF PROGRESS)."""
    pl = g.players[p]
    n = min(eff.get("amount", 1), len(pl.deck))
    milled = []
    for _ in range(n):
        c = pl.deck.pop()
        pl.discard.append(c)
        milled.append(c)
    if n:
        g.emit(f"schema: mills {n} card(s)")
    if milled:
        dispatch_self_mill(g, p, milled)


def _eff_ready_chosen(g, p, ctx, eff):
    """Ready one of your exerted characters, optionally locking it out of
    questing for the rest of the turn (It's Gonna Be Great!)."""
    # dispatch_quest supplies only "char", so fall back to it: without this
    # "ready ANOTHER chosen character" would happily ready the quester.
    src = ctx.get("source") or ctx.get("char")
    pool = [c for c in g.my_chars(p) if c.exerted
            and _char_matches(g, c, eff.get("filter"))
            and not (eff.get("exclude_self") and src is not None
                     and c.uid == getattr(src, "uid", None))]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    tgt.exerted = False
    g.emit(f"schema: readies {tgt.card.base_name}")
    if eff.get("no_quest"):
        g.turn_flags.add(("no_quest", tgt.uid))


def _eff_ready_self(g, p, ctx, eff):
    """Ready this character (Little John READY TO RASSLE, Maui I GOT YOUR
    BACK, Shere Khan WILD RAGE). "no_quest" adds the usual rider that the
    character cannot quest for the rest of the turn."""
    ch = ctx.get("source") or ctx.get("char")
    if ch is None:
        return
    if getattr(ch, "exerted", False):
        ch.exerted = False
        g.emit(f"schema: readies {ch.card.base_name}")
    if eff.get("no_quest"):
        g.turn_flags.add(("no_quest", ch.uid))


def _eff_put_top_under_self(g, p, ctx, eff):
    """Put the top card of your deck facedown under the character carried in
    ctx (Donald Duck - Fred Honeywell SPIRIT OF GIVING)."""
    tgt = ctx.get("char")
    pl = g.players[p]
    if tgt is None or not pl.deck:
        return
    pile = _under_pile(tgt)
    if pile is None:
        return
    pile.append(pl.deck.pop())
    g.emit(f"schema: puts a card under {tgt.card.base_name}")


def _eff_opponent_discard_per_card_under(g, p, ctx, eff):
    """Each opponent discards one card for each card under this character
    (Goofy - Ghost of Jacob Marley GRAVE OUTCOME)."""
    ch = ctx.get("char") or ctx.get("source")
    if ch is None:
        return
    n = len(getattr(ch, "boosted", [])) + len(getattr(ch, "under", []))
    if n:
        apply_effect(g, p, ctx, {"type": "opponent_discard", "amount": n})


def _eff_move_self_to_location(g, p, ctx, eff):
    """Move this character to one of your locations for free
    (Colonel Hathi HUP, TWO, THREE, FOUR)."""
    ch = ctx.get("char")
    locs = list(g.my_locs(p))
    if ch is None or not locs:
        return
    loc = max(locs, key=lambda l: g.loc_lore(l))
    ch.location = loc.uid
    g.emit(f"schema: moves {ch.card.base_name} to {loc.card.base_name}")


def _eff_buff_all_yours(g, p, ctx, eff):
    """All your characters get +N to a stat this turn (So Be It!)."""
    n = 0
    for c in g.my_chars(p):
        g.effects.append({"kind": eff.get("stat", "str"), "target": c.uid,
                          "amount": eff.get("amount", 1), "until": "eot"})
        n += 1
    g.emit(f"schema: buffs {n} of your characters")


def _eff_debuff_all_opposing(g, p, ctx, eff):
    """Every opposing character gets -N to a stat (Trust In Me). A mass,
    non-targeted effect, so it bypasses Ward on purpose."""
    until = "eot" if eff.get("duration") == "eot" else p
    for c in g.opp_chars(p):
        g.effects.append({"kind": eff.get("stat", "str"), "target": c.uid,
                          "amount": -abs(eff.get("amount", 1)),
                          "until": until})


def _eff_banish_target(g, p, ctx, eff):
    """Banish the character carried in ctx (the challenger, for
    Kuzco NO TOUCHY!)."""
    tgt = ctx.get("char")
    if tgt is None or tgt.uid not in g.chars:
        return
    g.emit(f"schema: banishes {tgt.card.base_name}(P{tgt.owner})")
    g.banish_char(tgt, cause="effect")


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
    from . import abilities
    return abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, o.get("filter")),
        notify=False) is not None


def _eff_choose_one(g, p, ctx, eff):
    """Modal "choose one" (Baloo ROLL WITH IT, Tod - Playful Kit).

    Options are resolved by a fixed heuristic rather than by search: take the
    first option whose effect can actually do something, preferring the one
    that does not hand the opponent value. Symmetric options (each player
    draws / each player discards) are decided on hand sizes.
    """
    opts = eff.get("options") or []
    if not opts:
        return
    # "choose both instead" (Buzz Lightyear - Providing Cover): when the
    # upgrade condition holds this stops being a choice at all.
    if eff.get("both_if") is not None \
            and check_condition(g, p, ctx, eff["both_if"]):
        for o in opts:
            if check_condition(g, p, ctx, o.get("condition")):
                apply_effect(g, p, ctx, o)
                if g.winner is not None:
                    return
        g.emit("schema: chooses both modes")
        return
    # An option whose own condition fails is not a legal choice
    # (Firefly Swarm's second mode needs 2+ cards discarded this turn).
    opts = [o for o in opts
            if check_condition(g, p, ctx, o.get("condition"))]
    if not opts:
        return
    # Drop options that could not do anything: a targeted mode whose filter
    # matches no opposing character is a wasted choice, and picking it would
    # make the card look weaker than it is.
    def _actionable(o):
        if o.get("type") not in ("banish_chosen", "exert_chosen",
                                 "deal_damage"):
            return True
        from . import abilities
        return abilities._best_opp_char(
            g, p, cond=lambda gg, c: _char_matches(gg, c, o.get("filter")),
            notify=False) is not None
    live = [o for o in opts if _actionable(o)]
    if live:
        opts = live
    # If the player declared a mode when choosing the action, honour it --
    # that is the whole point of putting the choice in the action space.
    mode = (ctx.get("params") or {}).get("mode")
    if mode is not None:
        allopts = eff.get("options") or []
        if 0 <= mode < len(allopts):
            chosen = allopts[mode]
            if check_condition(g, p, ctx, chosen.get("condition")):
                g.emit(f"schema: chooses mode {mode} ({chosen.get('type')})")
                apply_effect(g, p, ctx, chosen)
                return
    pick = None
    for o in opts:
        t = o.get("type")
        _q = g.target_opponent(p)
        if t == "each_player_draw" and len(g.players[p].hand) \
                <= len(g.players[_q].hand):
            pick = o
            break
        if t == "opponent_discard" and len(g.players[_q].hand) > 0 \
                and len(g.players[_q].hand) >= len(g.players[p].hand):
            pick = o
            break
    if pick is None:
        pick = opts[0]
    g.emit(f"schema: chooses {pick.get('type')}")
    apply_effect(g, p, ctx, pick)


def _eff_damage_conditional(g, p, ctx, eff):
    """Deal N damage, or M instead when a condition holds
    (Helga Sinclair - Prepared for Anything)."""
    amount = eff.get("amount", 1)
    if check_condition(g, p, ctx, eff.get("upgrade_if")):
        amount = eff.get("upgraded_amount", amount)
    apply_effect(g, p, ctx, {"type": "deal_damage", "amount": amount,
                             "target": eff.get("target", "chosen_opposing"),
                             "filter": eff.get("filter")})


def _eff_banish_same_name(g, p, ctx, eff):
    """Banish a chosen item or location and every other one sharing its name
    (Sabotage). Targets the opponent's board, most expensive first."""
    cands = [(i, "item") for i in g.opp_items(p)] \
        + [(l, "loc") for l in g.opp_locs(p)]
    if not cands:
        return
    obj, _kind = max(cands, key=lambda t: t[0].card.cost)
    name = obj.card.name
    for it in g.all_items():
        if it.card.name == name:
            g.banish_item(it)
    for lo in list(g.locs.values()):
        if lo.card.name == name:
            g.banish_loc(lo)
    g.emit(f"schema: banishes every {name}")


def _eff_put_top_under_boosted(g, p, ctx, eff):
    """Put the top card of your deck facedown under one of your permanents
    with Boost (Emily Quackfaster RECOMMENDED READING)."""
    from . import abilities
    pl = g.players[p]
    if not pl.deck:
        return
    targets = [c for c in g.my_chars(p) if abilities.boost_cost(c.card)]
    targets += [l for l in g.my_locs(p) if abilities.boost_cost(l.card)]
    if not targets:
        return
    tgt = max(targets, key=lambda o: o.card.cost)
    pile = _under_pile(tgt)
    if pile is None:
        return
    pile.append(pl.deck.pop())
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])
    g.emit(f"schema: puts a card under {tgt.card.base_name}")


def _eff_damage_counter_each_opposing(g, p, ctx, eff):
    """Put N damage counters on every opposing character (Bellwether
    VENDETTA). Counters are not damage dealt, so Resist does not apply."""
    n = eff.get("amount", 1)
    for c in list(g.opp_chars(p)):
        if c.uid in g.chars:
            g.deal_damage(c, n, apply_resist=False)
            if g.winner is not None:
                return


def _eff_move_two_to_location(g, p, ctx, eff):
    """Move this character and one other to the same location, for free
    (Russell - Junior Wilderness Explorer)."""
    me = ctx.get("char")
    locs = list(g.my_locs(p))
    if me is None or not locs:
        return
    loc = max(locs, key=lambda l: g.loc_lore(l))
    others = [c for c in g.my_chars(p)
              if c.uid != me.uid and c.location != loc.uid]
    me.location = loc.uid
    moved = [me.card.base_name]
    if others:
        buddy = max(others, key=lambda c: g.eff_lore(c))
        buddy.location = loc.uid
        moved.append(buddy.card.base_name)
        buff = eff.get("buff")
        if buff:
            g.effects.append({"kind": buff.get("stat", "str"),
                              "target": buddy.uid,
                              "amount": buff.get("amount", 1),
                              "until": "eot"})
    g.emit(f"schema: moves {', '.join(moved)} to {loc.card.base_name}")


def _eff_damage_each(g, p, ctx, eff):
    """Deal N damage to every opposing character matching a filter. A mass,
    non-targeted effect, so it bypasses _best_opp_char and Ward on purpose
    (To Wither A Flower)."""
    n = eff.get("amount", 1)
    for c in list(g.opp_chars(p)):
        if c.uid in g.chars and _char_matches(g, c, eff.get("filter")):
            g.deal_damage(c, n,
                          apply_resist=not eff.get("ignore_resist", False))
            if g.winner is not None:
                return


def _eff_gain_lore_equal_strength(g, p, ctx, eff):
    """Gain lore equal to this character's Strength, capped
    (Mulan - Resourceful Recruit)."""
    ch = ctx.get("char")
    if ch is None:
        return
    amount = min(g.eff_strength(ch), eff.get("max", 99))
    if amount > 0:
        g.gain_lore(p, amount)


def _eff_exert_chosen(g, p, ctx, eff):
    """Exert a chosen opposing character (Boomer - Has the Beak)."""
    from . import abilities
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: not c.exerted
        and _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.exert(tgt)
    g.emit(f"schema: exerts {tgt.card.base_name}(P{tgt.owner})")


def _eff_banish_all_locations(g, p, ctx, eff):
    for loc in list(g.locs.values()):
        g.banish_loc(loc)


def _eff_reveal_hand(g, p, ctx, eff):
    """Chosen player reveals their hand. The engine has perfect information
    internally, so this is informational only and has no mechanical effect."""
    q = g.target_opponent(p)
    if q is not None:
        g.emit(f"schema: P{q} reveals their hand "
               f"({len(g.players[q].hand)} cards)")


def _eff_grant_keyword_opposing(g, p, ctx, eff):
    """Grant a keyword to a chosen opposing character
    (Stitch - Naughty Experiment)."""
    from . import abilities
    tgt = abilities._best_opp_char(g, p)
    if tgt is None:
        return
    until = "eot" if eff.get("duration") == "eot" else p
    g.effects.append({"kind": eff.get("keyword", "reckless"),
                      "target": tgt.uid, "amount": 0, "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {eff.get('keyword')}")


def _eff_buff_your_keyword_chars(g, p, ctx, eff):
    """Your characters with KEYWORD get +N to a stat this turn
    (Copper - Champion of the Forest)."""
    from . import abilities
    fn = {"evasive": abilities.has_evasive, "ward": abilities.has_ward,
          "reckless": abilities.has_reckless}.get(eff.get("keyword", "evasive"))
    if fn is None:
        return
    n = 0
    for c in g.my_chars(p):
        if fn(g, c):
            g.effects.append({"kind": eff.get("stat", "lore"),
                              "target": c.uid,
                              "amount": eff.get("amount", 1), "until": "eot"})
            n += 1
    g.emit(f"schema: buffs {n} character(s)")


def _eff_banish_item(g, p, ctx, eff):
    """Banish chosen opposing item (Benja WE HAVE A CHOICE)."""
    items = [i for i in g.opp_items(p) if not item_has_ward(g, i)]
    if not items:
        return
    tgt = max(items, key=lambda i: i.card.cost)
    g.emit(f"schema: banishes item {tgt.card.base_name}(P{tgt.owner})")
    g.banish_item(tgt)
    if eff.get("then_owner_draws"):
        g.draw(tgt.owner, eff["then_owner_draws"])


def _eff_deal_damage_multi(g, p, ctx, eff):
    """Deal N damage to up to COUNT different chosen characters
    (Robin Hood EXPERT SHOT). "Up to" tolerates fewer targets."""
    from . import abilities
    n = eff.get("amount", 1)
    picked = []
    for _ in range(eff.get("count", 1)):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in [x.uid for x in picked])
        if tgt is None:
            break
        picked.append(tgt)
    for t in picked:
        g.deal_damage(t, n)
        if g.winner is not None:
            return


def _eff_grant_resist(g, p, ctx, eff):
    """Grant Resist +N to one of your characters (Discarded Armor)."""
    pool = list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    until = "eot" if eff.get("duration") == "eot" else p
    g.effects.append({"kind": "resist", "target": tgt.uid,
                      "amount": eff.get("amount", 1), "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains Resist "
           f"+{eff.get('amount', 1)}")


def _eff_enter_exerted_for(g, p, ctx, eff):
    """Optionally enter play exerted for an effect (Lord MacGuffin
    WAIT FOR IT...). The entry is condition-gated, so by the time this runs
    the payoff is known to exist."""
    ch = ctx.get("char")
    if ch is None:
        return
    ch.exerted = True
    g.emit(f"schema: {ch.card.base_name} enters play exerted")
    inner = eff.get("then")
    if inner:
        apply_effect(g, p, ctx, inner)


def _eff_conditional_discard(g, p, ctx, eff):
    """Discard a card only when the condition holds (Launchpad: discard
    *unless* you control Darkwing Duck)."""
    from . import abilities
    if not check_condition(g, p, ctx, eff.get("condition")):
        return
    pl = g.players[p]
    if not pl.hand:
        return
    card = abilities._worst_hand_card(g, p)
    if card is None:
        return
    pl.hand.remove(card)
    g.discard_card(p, card)
    g.emit(f"schema: discards {card.name}")


def _eff_discard_to_damage(g, p, ctx, eff):
    """Discard a card as a cost to deal damage (David Xanatos). Skipped when
    the hand is empty, so the damage is never free."""
    from . import abilities
    pl = g.players[p]
    if not pl.hand:
        return
    card = abilities._worst_hand_card(g, p)
    if card is None:
        return
    pl.hand.remove(card)
    g.discard_card(p, card)
    g.emit(f"schema: discards {card.name} to deal damage")
    apply_effect(g, p, ctx, {"type": "deal_damage",
                             "amount": eff.get("amount", 1),
                             "target": "chosen_opposing"})


def _eff_cant_challenge(g, p, ctx, eff):
    """Up to N chosen opposing characters can't challenge during their next
    turn. Recorded as a timed effect keyed to the *victim's* next turn, so it
    survives our turn and lapses at the start of theirs."""
    from . import abilities
    picked = []
    for _ in range(eff.get("count", 1)):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in [x.uid for x in picked])
        if tgt is None:
            break
        picked.append(tgt)
        # Expires at the start of OUR next turn, so it covers their whole
        # turn. (until=1-p expired at the start of theirs, before it could
        # stop anything.)
        g.effects.append({"kind": "no_challenge", "target": tgt.uid,
                          "amount": 0, "until": p})
    if picked:
        g.emit("schema: " + ", ".join(c.card.base_name for c in picked)
               + " can't challenge next turn")


def _eff_reveal_top_play_or_discard(g, p, ctx, eff):
    """Reveal the top card; play it as if in hand if affordable, otherwise
    put it in the discard (Kristoff's Lute)."""
    pl = g.players[p]
    if not pl.deck:
        return
    card = pl.deck[-1]
    filt = eff.get("filter")
    if (filt is None or _card_matches(card, filt)) \
            and g.play_cost(p, card) <= pl.ink_ready:
        pl.deck.pop()
        g.emit(f"schema: reveals {card.name} and plays it")
        g._play_card(p, card, {})
        return
    pl.deck.pop()
    pl.discard.append(card)
    g.emit(f"schema: reveals {card.name} and discards it")


def _eff_play_from_discard_then_bottom(g, p, ctx, eff):
    """Play a matching card from your discard for free, then put it on the
    bottom of your deck instead of back in the discard
    (Lady Tremaine EXPEDIENT SCHEMES)."""
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    pl.discard.remove(pick)
    g.emit(f"schema: plays {pick.name} from discard (free)")
    g._play_card(p, pick, {}, free=True)
    # actions resolve into the discard; move it to the bottom instead
    if pick in pl.discard:
        pl.discard.remove(pick)
        pl.deck.insert(0, pick)


def _eff_ready_chosen_then_grant(g, p, ctx, eff):
    """Ready a chosen character, lock it out of questing, and hang a one-shot
    triggered ability on that same character (Next Stop, Olympus)."""
    pool = [c for c in g.my_chars(p) if c.exerted]
    if not pool:
        pool = list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt.exerted:
        tgt.exerted = False
        g.emit(f"schema: readies {tgt.card.base_name}")
    if eff.get("no_quest"):
        g.turn_flags.add(("no_quest", tgt.uid))
    grant = dict(eff.get("grant") or {})
    if grant:
        grant["target_uid"] = tgt.uid
        grant["once"] = True
        apply_effect(g, p, ctx, dict(grant, type="grant_triggered_ability"))


def _eff_banish_all_items(g, p, ctx, eff):
    """Banish every item in play, both sides (I Find 'Em, I Flatten 'Em)."""
    n = 0
    for who in range(g.n):
        for it in list(g.items[who]):
            g.banish_item(it)
            n += 1
    g.emit(f"schema: banishes {n} item(s)")


def _eff_grant_triggered_ability(g, p, ctx, eff):
    """Grant a triggered ability to your characters for a duration
    (Hero Work). Stored as a timed entry in g.effects, so the existing
    end-of-turn sweep expires it with everything else."""
    g.effects.append({
        "kind": "granted_trigger",
        "target": None,
        "amount": 0,
        "owner": p,
        "classification": eff.get("classification"),
        "granted_target": eff.get("target_uid"),
        "granted_once": bool(eff.get("once")),
        "granted_trigger": eff.get("trigger"),
        "granted_effect": eff.get("effect"),
        "granted_condition": eff.get("condition"),
        "until": "eot" if eff.get("duration", "eot") == "eot" else p,
    })
    g.emit(f"schema: grants a {eff.get('trigger')} ability to "
           f"{eff.get('classification') or 'your'} characters")


def granted_entries(g, ch, trigger):
    """Schema-style entries granted to this character by an effect in play,
    in the same shape entries_for returns."""
    out = []
    for e in g.effects:
        if e.get("kind") != "granted_trigger":
            continue
        if e.get("owner") != ch.owner:
            continue
        if e.get("granted_trigger") != trigger:
            continue
        tgt = e.get("granted_target")
        if tgt is not None and tgt != ch.uid:
            continue
        want = e.get("classification")
        if want and not has_classification(g, ch, want):
            continue
        out.append({"trigger": trigger, "effect": e.get("granted_effect"),
                    "condition": e.get("granted_condition"),
                    "_granted": e})
    return out


def consume_granted(g, entry):
    """Drop a one-shot granted ability after it fires."""
    src = entry.get("_granted") if isinstance(entry, dict) else None
    if src is not None and src.get("granted_once") and src in g.effects:
        g.effects.remove(src)


def _eff_banish_up_to_source_strength(g, p, ctx, eff):
    """Banish every character whose Strength is at most the Strength the
    source had in play (Wreck-it Ralph WHO'S COMIN' WITH ME?).

    The threshold comes from g.banish_strength, recorded by banish_char
    before the character was removed -- reading it afterwards would miss the
    buffs it had while in play.
    """
    src = ctx.get("char") or ctx.get("source")
    if src is None:
        return
    threshold = getattr(g, "banish_strength", {}).get(
        getattr(src, "uid", None))
    if threshold is None:
        # only a character has a Strength to compare against
        if not _obj_is_char(src):
            return
        threshold = g.eff_strength(src)
    doomed = [c for c in list(g.chars.values())
              if g.eff_strength(c) <= threshold]
    if not doomed:
        return
    g.emit(f"schema: banishes {len(doomed)} character(s) "
           f"with Strength <= {threshold}")
    for c in doomed:
        g.banish_char(c, cause="effect")
        if g.winner is not None:
            return


def _eff_move_damage_to_other_location(g, p, ctx, eff):
    """Move damage counters from this location to another one
    (Carl's House - Flying High). Runs a follow-on only if damage actually
    moved, so "If you do" is honoured."""
    src = ctx.get("loc") or ctx.get("source")
    if src is None or getattr(src, "damage", 0) <= 0:
        return
    others = [l for l in g.locs.values() if l.uid != src.uid]
    if not others:
        return
    # dump it on an opposing location when there is one, otherwise the
    # least valuable of ours
    opposing = [l for l in others if l.owner != p]
    target = (max(opposing, key=lambda l: l.card.cost) if opposing
              else min(others, key=lambda l: l.card.cost))
    n = min(eff.get("amount", 1), src.damage)
    src.damage -= n
    target.damage += n
    g.emit(f"schema: moves {n} damage from {src.card.base_name} "
           f"to {target.card.base_name}")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_attach_to_location(g, p, ctx, eff):
    """Attach the source item to one of your locations (Bunch Of Balloons).
    The attachment lives on the game, since ItemInPlay uses __slots__ and
    cannot carry an extra field."""
    src = ctx.get("source")
    locs = list(g.my_locs(p))
    if src is None or not locs:
        return
    # the most valuable location to protect
    loc = max(locs, key=lambda l: (g.loc_lore(l), l.card.cost))
    if not hasattr(g, "attachments"):
        g.attachments = {}
    g.attachments[src.uid] = loc.uid
    g.emit(f"schema: {src.card.base_name} attaches to {loc.card.base_name}")


def _eff_ready_singers(g, p, ctx, eff):
    """Ready the characters that sang this song, when enough of them did
    (I2I). Reads g.singers, which sing_together populates."""
    uids = list(getattr(g, "singers", []) or [])
    if len(uids) < eff.get("min_singers", 1):
        return
    n = 0
    for uid in uids:
        ch = g.chars.get(uid)
        if ch is None:
            continue
        ch.exerted = False
        n += 1
        if eff.get("no_quest"):
            g.turn_flags.add(("no_quest", uid))
    if n:
        g.emit(f"schema: readies {n} singer(s)")


def _eff_play_self_from_discard(g, p, ctx, eff):
    """Play the card in ctx from your discard (Mother Gothel MUMMY'S BACK).
    Costs are paid normally unless the entry says otherwise."""
    card = ctx.get("card")
    pl = g.players[p]
    if card is None or card not in pl.discard:
        return
    free = bool(eff.get("free"))
    if not free and g.play_cost(p, card) > pl.ink_ready:
        return
    pl.discard.remove(card)
    g.emit(f"schema: plays {card.name} from discard")
    g._play_card(p, card, {}, free=free)


def _eff_mirror_damage(g, p, ctx, eff):
    """Deal the damage just dealt to up to N other chosen characters
    (Mulan - Elite Archer). The amount comes from ctx, so it tracks whatever
    was actually dealt rather than a fixed number."""
    from . import abilities
    amount = ctx.get("damage_amount", 0)
    if amount <= 0:
        return
    already = ctx.get("char")
    picked = []
    for _ in range(eff.get("count", 1)):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in [x.uid for x in picked]
            and (already is None or c.uid != already.uid))
        if tgt is None:
            break
        picked.append(tgt)
    for c in picked:
        g.deal_damage(c, amount)
        if g.winner is not None:
            return


def _eff_shuffle_reveal_play(g, p, ctx, eff):
    """Shuffle, reveal the top card, play it free if it matches; otherwise
    bottom it and run a consolation effect (Prophetic Vision)."""
    pl = g.players[p]
    g.rng.shuffle(pl.deck)
    if not pl.deck:
        return
    card = pl.deck[-1]
    if _card_matches(card, eff.get("filter")):
        pl.deck.pop()
        g.emit(f"schema: reveals {card.name} and plays it free")
        g._play_card(p, card, {}, free=True)
        return
    pl.deck.pop()
    pl.deck.insert(0, card)
    g.emit(f"schema: reveals {card.name} and bottoms it")
    if eff.get("otherwise"):
        apply_effect(g, p, ctx, eff["otherwise"])


def _eff_return_self_to_hand(g, p, ctx, eff):
    """Return the source permanent to its owner's hand."""
    src = ctx.get("source")
    if src is None:
        return
    if src in g.items[p]:
        g.items[p].remove(src)
    elif getattr(src, "uid", None) in g.locs:
        g.locs.pop(src.uid, None)
    else:
        return
    g.players[p].hand.append(src.card)
    g.emit(f"schema: returns {src.card.base_name} to hand")


def _eff_return_own_exerted_for_lore(g, p, ctx, eff):
    """Return one of your exerted characters to hand to gain lore
    (Family Fishing Pole). Picks the least valuable exerted body."""
    pool = [c for c in g.my_chars(p) if c.exerted]
    if not pool:
        return
    tgt = min(pool, key=lambda c: (g.eff_lore(c), c.card.cost))
    g.chars.pop(tgt.uid, None)
    g.players[p].hand.append(tgt.card)
    g.emit(f"schema: returns {tgt.card.base_name} to hand")
    if eff.get("lore"):
        g.gain_lore(p, eff["lore"])


def _eff_banish_own_record_name(g, p, ctx, eff):
    """Banish one of your characters and remember its name, so a follow-on
    effect can match it (Vine Pod REGENERATE)."""
    me = ctx.get("char") or ctx.get("source")
    pool = [c for c in g.my_chars(p)
            if getattr(me, "uid", None) != c.uid]
    if not pool:
        return
    victim = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c),
                                      c.card.cost))
    ctx["banished_name"] = victim.card.base_name
    g.emit(f"schema: banishes own {victim.card.base_name}")
    g.banish_char(victim, cause="effect")


def _eff_cards_under_to_hand(g, p, ctx, eff):
    """Put every card from under this permanent into your hand, then
    optionally banish the permanent (Graveyard of Christmas Future)."""
    src = ctx.get("source") or ctx.get("loc") or ctx.get("char")
    if src is None:
        return
    pile = _under_pile(src)
    if not pile:
        return
    n = len(pile)
    g.players[p].hand.extend(pile)
    pile.clear()
    g.emit(f"schema: returns {n} card(s) from under "
           f"{src.card.base_name} to hand")
    if eff.get("then_banish"):
        if src in list(g.locs.values()):
            g.banish_loc(src)
        elif src in g.items[p]:
            g.banish_item(src)


def _eff_play_same_name_free(g, p, ctx, eff):
    """Play a character from hand sharing a name with the one just banished
    (Vine Pod REGENERATE). ctx['banished_name'] is set by the cost."""
    want = ctx.get("banished_name")
    if not want:
        return
    pl = g.players[p]
    pool = [c for c in pl.hand if c.is_character and c.base_name == want]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    g.emit(f"schema: plays {pick.name} for free")
    g._play_card(p, pick, {}, free=True)


def _eff_reveal_hand_discard_type(g, p, ctx, eff):
    """Chosen opponent reveals their hand and discards a card of a type you
    pick (Goldie O'Gilt CLAIM JUMPER). We choose, so take the best one."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    pl = g.players[opp]
    pool = [c for c in pl.hand if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    pl.hand.remove(pick)
    g.discard_card(opp, pick)
    g.emit(f"schema: P{opp} reveals and discards {pick.name}")


def _eff_discard_to_bottom_for_lore(g, p, ctx, eff):
    """Put a matching card from a player's discard on the bottom of their
    deck to gain lore (Goldie O'Gilt STRIKE GOLD). Targets the opponent's
    discard, since removing their recursion is worth more than ours."""
    for who in (g.opponents(p) + [p]):
        pl = g.players[who]
        pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
        if not pool:
            continue
        pick = max(pool, key=lambda c: c.cost)
        pl.discard.remove(pick)
        pl.deck.insert(0, pick)
        g.emit(f"schema: bottoms {pick.name} from P{who}'s discard")
        if eff.get("then"):
            apply_effect(g, p, ctx, eff["then"])
        return


def _eff_dig_reveal_to_hand(g, p, ctx, eff):
    """Look at the top N, reveal one matching card to hand, bottom the rest
    (Amazu's Inkcaster). A filtered variant of look_at_top."""
    apply_effect(g, p, ctx, {"type": "look_at_top",
                             "count": eff.get("count", 4),
                             "destination": "hand",
                             "filter": eff.get("filter")})


def _eff_banish_own_to_draw(g, p, ctx, eff):
    """Banish one of your characters to draw; draw more if it had a card
    under it (Time to Go!). Spends the least valuable body."""
    pool = list(g.my_chars(p))
    if not pool:
        return
    victim = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c),
                                      c.card.cost))
    boosted = bool(getattr(victim, "boosted", None)
                   or getattr(victim, "under", None))
    n = eff.get("bonus_amount", eff.get("amount", 1)) if boosted \
        else eff.get("amount", 1)
    g.emit(f"schema: banishes {victim.card.base_name} to draw {n}")
    g.banish_char(victim, cause="effect")
    g.draw(p, n)


def _eff_banish_own_then(g, p, ctx, eff):
    """Banish another of your characters; if you do, run a follow-on effect
    (Sid Phillips PLAYTIME'S OVER)."""
    me = ctx.get("char")
    pool = [c for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and _char_matches(g, c, eff.get("filter"))]
    if not pool:
        return
    victim = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c),
                                      c.card.cost))
    g.emit(f"schema: banishes own {victim.card.base_name}")
    g.banish_char(victim, cause="effect")
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


def _eff_banish_up_to_total_strength(g, p, ctx, eff):
    """Banish any number of chosen opposing characters whose total Strength
    is at most N (The Leviathan). Greedy: take the strongest that still
    fits, which maximises what is removed."""
    from . import abilities
    budget = eff.get("total", 0)
    taken = []
    while True:
        cand = [c for c in g.opp_chars(p)
                if not abilities.has_ward(g, c)
                and c.uid not in [t.uid for t in taken]
                and g.eff_strength(c) <= budget]
        if not cand:
            break
        pick = max(cand, key=lambda c: g.eff_strength(c))
        budget -= g.eff_strength(pick)
        taken.append(pick)
    for c in taken:
        g.emit(f"schema: banishes {c.card.base_name}(P{c.owner})")
        g.banish_char(c, cause="effect")
        if g.winner is not None:
            return


def _eff_opponent_lose_lore_per_damage(g, p, ctx, eff):
    """Each opponent loses lore equal to the damage on one of your damaged
    characters, capped (Nani's Payback)."""
    pool = [c for c in g.my_chars(p) if c.damage > 0]
    if not pool:
        return
    src = max(pool, key=lambda c: c.damage)
    n = min(src.damage, eff.get("max", 99))
    if n:
        apply_effect(g, p, ctx, {"type": "opponent_lose_lore", "amount": n})


def _eff_draw_per_damage_then_banish(g, p, ctx, eff):
    """Draw cards equal to the damage on one of your characters, then banish
    it (Dinner Bell). Chooses the most damaged body, since it is the one
    closest to being lost anyway."""
    pool = [c for c in g.my_chars(p) if c.damage > 0]
    if not pool:
        return
    src = max(pool, key=lambda c: c.damage)
    n = src.damage
    g.draw(p, n)
    g.emit(f"schema: draws {n} then banishes {src.card.base_name}")
    g.banish_char(src, cause="effect")


def _eff_drain_then_draw_per_lore(g, p, ctx, eff):
    """Each opponent loses N lore; draw one card per lore actually lost
    (Scrooge McDuck). An opponent already at 0 loses nothing, so no card."""
    want = eff.get("amount", 1)
    opps = _opp_players(g, p, ctx, "each")
    before = sum(g.players[q].lore for q in opps)
    apply_effect(g, p, ctx, {"type": "opponent_lose_lore", "amount": want})
    lost = before - sum(g.players[q].lore for q in opps)
    if lost > 0:
        g.draw(p, lost)
        g.emit(f"schema: draws {lost} for lore lost")


def _eff_each_player_gain_lore(g, p, ctx, eff):
    """Each player gains N lore, the active player first (I2I)."""
    n = eff.get("amount", 1)
    for who in g.seat_order(p):
        g.gain_lore(who, n)
        if g.winner is not None:
            return


def _eff_each_player_draw(g, p, ctx, eff):
    """Each player draws N, active player first (Miriam Mendelsohn)."""
    n = eff.get("amount", 1)
    for who in g.seat_order(p):
        g.draw(who, n)
    g.emit(f"schema: each player draws {n}")


def _eff_self_to_deck_top(g, p, ctx, eff):
    """Put this character from play onto the top of its owner's deck
    (Kevin - Flightless Bird). Cards underneath it go to the discard, the
    same as any other way of leaving play."""
    ch = ctx.get("char")
    if ch is None or ch.uid not in g.chars:
        return
    owner = ch.owner
    pl = g.players[owner]
    pl.discard.extend(ch.under)
    pl.discard.extend(ch.boosted)
    g.chars.pop(ch.uid, None)
    pl.deck.append(ch.card)              # top of deck is the end of the list
    g.emit(f"schema: {ch.card.base_name}(P{owner}) returns to the top of the deck")


def _eff_move_damage(g, p, ctx, eff):
    """Move up to N damage from one of your characters onto this one, then
    optionally dump the accumulated damage onto an opposing character
    (Luisa Madrigal I CAN TAKE IT).

    Heuristic: pull from your most-damaged other character, since that is the
    one nearest to being banished.
    """
    me = ctx.get("char")
    if me is None:
        return
    n = eff.get("amount", 1)
    donors = [c for c in g.my_chars(p) if c.uid != me.uid and c.damage > 0]
    if donors:
        src = max(donors, key=lambda c: c.damage)
        g.move_damage(src, me, n)
    # Second clause: if this character is at the threshold, dump it all.
    thresh = eff.get("dump_at")
    if thresh is not None and me.damage >= thresh:
        tgt = abilities._best_opp_char(g, p)
        if tgt is not None:
            amount = me.damage
            g.remove_damage(me, amount)     # moved off her = removed
            g.emit(f"schema: dumps {amount} damage onto "
                   f"{tgt.card.base_name}(P{tgt.owner})")
            g.deal_damage(tgt, amount, apply_resist=False)
        # Moving damage off a character never banishes it, so no check here.


def _eff_reveal_and_play(g, p, ctx, eff):
    """Reveal the top card of your deck; play it if you can pay, otherwise
    discard it (Dash Parr FOLLOW ME!).

    The reveal is a "may", and revealing with no ink available can only mill,
    so it is declined in that case. Otherwise reveal and play when affordable.
    """
    pl = g.players[p]
    if not pl.deck:
        return
    if pl.ink_ready <= 0:
        return                      # would be pure self-mill
    card = pl.deck[-1]
    if card.is_action or card.is_character or card.is_item or card.is_location:
        cost = g.play_cost(p, card)
        if cost <= pl.ink_ready:
            pl.deck.pop()
            g.emit(f"schema: reveals {card.name} and plays it")
            g._play_card(p, card, {})
            return
    pl.deck.pop()
    pl.discard.append(card)
    g.emit(f"schema: reveals {card.name} and discards it")


_EFFECTS = {
    "banish_all_items": _eff_banish_all_items,
    "ready_chosen_then_grant": _eff_ready_chosen_then_grant,
    "grant_triggered_ability": _eff_grant_triggered_ability,
    "banish_up_to_source_strength": _eff_banish_up_to_source_strength,
    "move_damage_to_other_location": _eff_move_damage_to_other_location,
    "attach_to_location": _eff_attach_to_location,
    "ready_singers": _eff_ready_singers,
    "play_self_from_discard": _eff_play_self_from_discard,
    "mirror_damage": _eff_mirror_damage,
    "shuffle_reveal_play": _eff_shuffle_reveal_play,
    "return_self_to_hand": _eff_return_self_to_hand,
    "return_own_exerted_for_lore": _eff_return_own_exerted_for_lore,
    "banish_own_record_name": _eff_banish_own_record_name,
    "cards_under_to_hand": _eff_cards_under_to_hand,
    "conditional_discard": _eff_conditional_discard,
    "discard_to_damage": _eff_discard_to_damage,
    "cant_challenge": _eff_cant_challenge,
    "reveal_top_play_or_discard": _eff_reveal_top_play_or_discard,
    "play_from_discard_then_bottom": _eff_play_from_discard_then_bottom,
    "play_same_name_free": _eff_play_same_name_free,
    "reveal_hand_discard_type": _eff_reveal_hand_discard_type,
    "discard_to_bottom_for_lore": _eff_discard_to_bottom_for_lore,
    "dig_reveal_to_hand": _eff_dig_reveal_to_hand,
    "banish_own_to_draw": _eff_banish_own_to_draw,
    "banish_own_then": _eff_banish_own_then,
    "banish_up_to_total_strength": _eff_banish_up_to_total_strength,
    "opponent_lose_lore_per_damage": _eff_opponent_lose_lore_per_damage,
    "draw_per_damage_then_banish": _eff_draw_per_damage_then_banish,
    "drain_then_draw_per_lore": _eff_drain_then_draw_per_lore,
    "each_player_gain_lore": _eff_each_player_gain_lore,
    "sequence": _eff_sequence,
    "put_top_into_inkwell": _eff_put_top_into_inkwell,
    "exert_all_inkwell": _eff_exert_all_inkwell,
    "discard_to_bottom": _eff_discard_to_bottom,
    "then_if_moved": _eff_then_if_moved,
    "discard_hand_then_return": _eff_discard_hand_then_return,
    "opponent_banish_own": _eff_opponent_banish_own,
    "draw_per_card_under": _eff_draw_per_card_under,
    "move_other_here": _eff_move_other_here,
    "put_top_under_source": _eff_put_top_under_source,
    "banish_chosen": _eff_banish_chosen,
    "exert_all_opposing": _eff_exert_all_opposing,
    "draw_then_discard_random": _eff_draw_then_discard_random,
    "mill_self": _eff_mill_self,
    "ready_chosen": _eff_ready_chosen,
    "ready_self": _eff_ready_self,
    "put_top_under_self": _eff_put_top_under_self,
    "opponent_discard_per_card_under": _eff_opponent_discard_per_card_under,
    "move_self_to_location": _eff_move_self_to_location,
    "buff_all_yours": _eff_buff_all_yours,
    "debuff_all_opposing": _eff_debuff_all_opposing,
    "banish_target": _eff_banish_target,
    "choose_one": _eff_choose_one,
    "damage_conditional": _eff_damage_conditional,
    "banish_same_name": _eff_banish_same_name,
    "put_top_under_boosted": _eff_put_top_under_boosted,
    "damage_counter_each_opposing": _eff_damage_counter_each_opposing,
    "move_two_to_location": _eff_move_two_to_location,
    "damage_each": _eff_damage_each,
    "gain_lore_equal_strength": _eff_gain_lore_equal_strength,
    "exert_chosen": _eff_exert_chosen,
    "banish_all_locations": _eff_banish_all_locations,
    "reveal_hand": _eff_reveal_hand,
    "grant_keyword_opposing": _eff_grant_keyword_opposing,
    "buff_your_keyword_chars": _eff_buff_your_keyword_chars,
    "banish_item": _eff_banish_item,
    "deal_damage_multi": _eff_deal_damage_multi,
    "grant_resist": _eff_grant_resist,
    "enter_exerted_for": _eff_enter_exerted_for,
    "draw_then_discard": _eff_draw_then_discard,
    "return_from_discard": _eff_return_from_discard,
    "return_cards_under": _eff_return_cards_under,
    "each_player_draw": _eff_each_player_draw,
    "self_to_deck_top": _eff_self_to_deck_top,
    "move_damage": _eff_move_damage,
    "reveal_and_play": _eff_reveal_and_play,
    "mass_grant_keyword": _eff_mass_grant_keyword,
    "quest_lock": _eff_quest_lock,
    "banish_location": _eff_banish_location,
    "opponent_scatter": _eff_opponent_scatter,
    "look_at_top": _eff_look_at_top,
    "banish_all": _eff_banish_all,
    "return_to_hand": _eff_return_to_hand,
    "play_from_discard": _eff_play_from_discard,
    "play_from_hand_free": _eff_play_from_hand_free,
    "draw": _eff_draw,
    "gain_lore": _eff_gain_lore,
    "gain_lore_equal_to_exerted": _eff_gain_lore_equal_to_exerted,
    "cost_reduce": _eff_cost_reduce,
    "stat_mod": _eff_stat_mod,
    "deal_damage": _eff_deal_damage,
    "draw_then_discard": _eff_draw_then_discard,
    "grant_keyword": _eff_grant_keyword,
    "opponent_lose_lore": _eff_opponent_lose_lore,
    "opponent_discard": _eff_opponent_discard,
}


# ---------------------------------------------------------------------
# Hyperia City (Set 14) and Core meta-deck support: ink drops, Stone by Day
# suppression, "each player's turn" triggers, discard-count payoffs, and
# the handful of new one-off effects the meta decks use. Choices that the
# printed card leaves to a player are made by documented heuristics, in the
# same spirit as the rest of this module.
# ---------------------------------------------------------------------
def _cond_has_ink_drop(g, p, ctx, cond):
    """You have N or more ink drops (Wasabi - Called into Battle)."""
    return g.players[p].ink_drops >= cond.get("min", 1)


def _cond_discard_count_at_least(g, p, ctx, cond):
    """You have N or more cards (optionally of a type) in your discard
    (Rivera Family Photo, Max Goof - Karaoke Star)."""
    filt = cond.get("filter")
    pile = g.players[p].discard
    n = len(pile) if not filt else sum(1 for c in pile
                                       if _card_matches(c, filt))
    return n >= cond.get("count", 1)


def _cond_chars_played_this_turn_at_least(g, p, ctx, cond):
    """You played N or more characters this turn (Nick Wilde - Toy Drive
    Officer). The engine records one ("played_char_n", p, k) flag per play."""
    n = sum(1 for f in g.turn_flags
            if isinstance(f, tuple) and len(f) == 3
            and f[0] == "played_char_n" and f[1] == p)
    return n >= cond.get("count", 2)


def _cond_your_other_ink_count(g, p, ctx, cond):
    """You have N or more OTHER characters of an ink in play
    (Mickey Mouse - Amber Champion FRIENDLY CHORUS)."""
    me = ctx.get("char")
    ink = cond.get("ink")
    n = sum(1 for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and ink in str(c.card.ink_type))
    return n >= cond.get("min", 1)


def _cond_you_have_item_named(g, p, ctx, cond):
    """You have an item with this name in play (The Torn Corner)."""
    return any(i.card.name == cond.get("name")
               or i.card.base_name == cond.get("name") for i in g.items[p])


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
            if not any(e["kind"] == kw and e["target"] == c.uid
                       for e in g.effects):
                return True
    return False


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


def _cond_has_movable_char(g, p, ctx, cond):
    """You have a location and a character not already at it (Hyperia City
    Express EASY COMMUTE has something to do)."""
    locs = list(g.my_locs(p))
    return any(c.location != l.uid for l in locs for c in g.my_chars(p))


_CONDITIONS.update({
    "has_movable_char": _cond_has_movable_char,
    "has_ink_drop": _cond_has_ink_drop,
    "discard_count_at_least": _cond_discard_count_at_least,
    "chars_played_this_turn_at_least": _cond_chars_played_this_turn_at_least,
    "your_other_ink_count": _cond_your_other_ink_count,
    "you_have_item_named": _cond_you_have_item_named,
    "classification_lacks_keyword": _cond_classification_lacks_keyword,
    "guitar_useful": _cond_guitar_useful,
})


def _eff_gain_ink_drop(g, p, ctx, eff):
    """Get ink drops. who: you (default) | each (each player) |
    you_and_opponent ("you and another chosen player" in a 2-player game)."""
    n = eff.get("amount", 1)
    # Merlin - Ink Drop Tinkerer: 2 instead of 1 if played with Shift
    if eff.get("shift_amount") is not None \
            and (ctx.get("params") or {}).get("shift") is not None:
        n = eff["shift_amount"]
    who = eff.get("who", "you")
    why = ctx.get("card").base_name if ctx.get("card") else ""
    if who in ("each", "you_and_opponent"):
        for q in g.seat_order(p):
            g.gain_ink_drop(q, n, why)
    else:
        g.gain_ink_drop(p, n, why)


def _playable_now(g, ch, p):
    """Ready character that can still quest or challenge this turn."""
    return not ch.exerted and g.is_dry(ch)


def _eff_stat_mod_multi(g, p, ctx, eff):
    """Up to N chosen characters get +X to a stat this turn (Lionheart -
    Incumbent Mayor APPROVAL RATING). Heuristic: the characters that can
    still quest this turn, highest Lore first; fall back to anyone."""
    n = eff.get("count", 2)
    mine = list(g.my_chars(p))
    ready = [c for c in mine if _playable_now(g, c, p)]
    pool = sorted(ready, key=lambda c: (g.eff_lore(c), g.eff_strength(c)),
                  reverse=True)
    if len(pool) < n:
        rest = [c for c in mine if c not in pool]
        pool += sorted(rest, key=lambda c: g.eff_lore(c), reverse=True)
    stat = eff.get("stat", "lore")
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    for c in pool[:n]:
        g.effects.append({"kind": stat, "target": c.uid,
                          "amount": eff.get("amount", 1), "until": until})
        g.emit(f"schema: {c.card.base_name} {eff.get('amount', 1):+d} {stat}")


def _eff_discard_type_then_draw(g, p, ctx, eff):
    """'You may choose and discard a <type> card. If you do, draw N.'
    (Max Goof - Karaoke Star SWEET REMIX). Heuristic: always, pitching the
    cheapest matching card -- in a song deck the discarded song also feeds
    the discard-count payoffs."""
    pl = g.players[p]
    pool = [c for c in pl.hand if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    card = min(pool, key=lambda c: c.cost)
    pl.hand.remove(card)
    g.discard_card(p, card)
    g.emit(f"schema: discards {card.name}")
    g.draw(p, eff.get("amount", 2))


def _eff_hand_to_n(g, p, ctx, eff):
    """Goliath - Clan Leader DUSK TO DAWN, for the player whose turn just
    ended: above N cards they choose and discard down to N; below N they draw
    up to N. ctx["turn_player"] names that player (defaults to p)."""
    q = ctx.get("turn_player", p)
    n = eff.get("count", 2)
    pl = g.players[q]
    if len(pl.hand) > n:
        while len(pl.hand) > n:
            card = abilities._worst_hand_card(g, q)
            pl.hand.remove(card)
            g.discard_card(q, card)
            g.emit(f"schema: P{q} discards {card.name} (down to {n})")
    elif len(pl.hand) < n and not eff.get("no_draw"):
        g.draw(q, n - len(pl.hand))


def _eff_grant_trigger_to_chosen(g, p, ctx, eff):
    """Chosen character of yours gets an optional stat change and a granted
    triggered ability this turn (Mulan - Martial Arts Master WAY OF THE HERO:
    +2 Strength and 'whenever this character challenges, draw a card').
    Heuristic: your strongest character that can still challenge."""
    mine = [c for c in g.my_chars(p)
            if not c.exerted and (g.is_dry(c) or g.has_rush(c))]
    if not mine:
        mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = max(mine, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    if eff.get("stat"):
        g.effects.append({"kind": eff["stat"], "target": tgt.uid,
                          "amount": eff.get("amount", 0), "until": until})
    g.effects.append({
        "kind": "granted_trigger", "target": None, "amount": 0, "owner": p,
        "classification": None, "granted_target": tgt.uid,
        "granted_once": False, "granted_trigger": eff.get("trigger"),
        "granted_effect": eff.get("effect"),
        "granted_condition": eff.get("condition"), "until": until})
    g.emit(f"schema: {tgt.card.base_name} gets "
           + (f"{eff.get('amount', 0):+d} {eff['stat']} and " if eff.get("stat") else "")
           + f"a {eff.get('trigger')} ability")


def _eff_grant_keyword_wet(g, p, ctx, eff):
    """Chosen character gains a keyword this turn, aimed where it matters:
    for Rush, a ready character played this turn (Mulan - Martial Arts Master
    WARRIOR SPIRIT). With no such character the grant is wasted, so skip."""
    kw = eff.get("keyword", "rush")
    pool = [c for c in g.my_chars(p) if not c.exerted and not g.is_dry(c)
            and not g.has_rush(c)]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": kw, "target": tgt.uid, "amount": 0,
                      "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {kw}")


def _eff_grant_keywords_classification(g, p, ctx, eff):
    """Chosen character of a classification gains several keywords
    (Demona - Imperious Spellcaster: chosen Gargoyle gains Rush and Evasive
    until the start of your next turn). Heuristic: a ready Gargoyle played
    this turn first (Rush lets it challenge now), else the best quester that
    still lacks a keyword."""
    want = eff.get("classification")
    kws = eff.get("keywords") or []
    pool = [c for c in g.my_chars(p)
            if (not want or has_classification(g, c, want))
            and any(not any(e["kind"] == k and e["target"] == c.uid
                            for e in g.effects) for k in kws)]
    if not pool:
        return
    wet = [c for c in pool if not c.exerted and not g.is_dry(c)]
    tgt = max(wet or pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    for k in kws:
        g.effects.append({"kind": k, "target": tgt.uid, "amount": 0,
                          "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {', '.join(kws)}")


def _eff_challenge_ready_chosen(g, p, ctx, eff):
    """Chosen character can challenge ready characters this turn
    (Shere Khan - Khan Industries CEO NEW INCENTIVE). Heuristic: your
    strongest character able to challenge now."""
    pool = [c for c in g.my_chars(p)
            if not c.exerted and (g.is_dry(c) or g.has_rush(c))
            and not abilities.cant_challenge(g, c)]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_strength(c), g.eff_willpower(c)))
    g.effects.append({"kind": "challenge_ready", "target": tgt.uid,
                      "amount": 0, "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} can challenge ready characters")


def _eff_opp_no_actions(g, p, ctx, eff):
    """Opponents can't play actions until the start of your next turn
    (Toulouse - Rough and Tumble). Songs are actions, so singing is blocked
    too. Read by blocks_opponent_play."""
    g.effects.append({"kind": "opp_no_actions", "target": None, "amount": 0,
                      "owner": p, "until": p, "items": bool(eff.get("items"))})
    g.emit("schema: opponents can't play actions until your next turn")


def _eff_move_own_damage_to_opposing(g, p, ctx, eff):
    """Move up to N damage from this character to chosen opposing character
    (Goliath - Transformed Warrior WHEN NIGHT FALLS). Moving damage is not
    dealing it, so Resist does not apply."""
    me = ctx.get("char") or ctx.get("source")
    if me is None or not _obj_is_char(me) or me.damage <= 0:
        return
    n = min(eff.get("amount", 2), me.damage)
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (g.eff_willpower(c) - c.damage <= n,
                             g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    g.move_damage(me, tgt, n)


def _eff_heal_chosen(g, p, ctx, eff):
    """Remove up to N damage from chosen character (Judy Hopps - Helpful
    Officer). Heuristic: your most-damaged character."""
    pool = [c for c in g.my_chars(p) if c.damage > 0
            and _char_matches(g, c, eff.get("filter"))]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (c.damage, g.eff_lore(c)))
    g.remove_damage(tgt, eff.get("amount", 2))


def _ink_facedown(g, q, card):
    """Put a card into player q's inkwell facedown and exerted."""
    pl = g.players[q]
    pl.ink_cards.append(card)
    pl.ink_total += 1
    g.card_inked(q)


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


def _eff_look_top_hand_ink(g, p, ctx, eff):
    """Look at the top 2; one into your hand, the other into your inkwell
    facedown and exerted (Priscilla - Efficient Clerk FILING SYSTEM)."""
    pl = g.players[p]
    if not pl.deck:
        return
    looked = [pl.deck.pop() for _ in range(min(2, len(pl.deck)))]
    keep = max(looked, key=lambda c: _card_value(g, p, c))
    looked.remove(keep)
    pl.hand.append(keep)
    for c in looked:
        _ink_facedown(g, p, c)
    g.emit(f"schema: takes {keep.name}"
           + (f", inks {looked[0].name}" if looked else ""))


def _eff_look_top_ink_and_place(g, p, ctx, eff):
    """Look at the top 2; one into your inkwell facedown and exerted, the
    other on the top or bottom of your deck (Cinderella - Unintentional Icon
    BESPOKE DESIGN). Heuristic: ink the lower-value card; keep the other on
    top if it is worth drawing, else bottom it."""
    pl = g.players[p]
    if not pl.deck:
        return
    looked = [pl.deck.pop() for _ in range(min(2, len(pl.deck)))]
    looked.sort(key=lambda c: _card_value(g, p, c))
    ink = looked.pop(0)
    _ink_facedown(g, p, ink)
    where = ""
    if looked:
        other = looked[0]
        if _card_value(g, p, other) >= 2:
            pl.deck.append(other)
            where = f", keeps {other.name} on top"
        else:
            pl.deck.insert(0, other)
            where = f", bottoms {other.name}"
    g.emit(f"schema: inks {ink.name}{where}")


def _eff_return_from_inkwell(g, p, ctx, eff):
    """Minnie Mouse - Urban Visionary ALL BY DESIGN: return a card from your
    inkwell to your hand, then exert all cards in your inkwell. Whether to
    do it at all is a search decision (the entry is optional); when taken,
    the best known card comes back. Only cards the engine tracked as inked
    can be returned."""
    pl = g.players[p]
    if not pl.ink_cards:
        return
    pick = max(pl.ink_cards, key=lambda c: (c.is_character, c.cost))
    pl.ink_cards.remove(pick)
    pl.ink_total -= 1
    pl.ink_well = 0
    pl.hand.append(pick)
    g.emit(f"schema: returns {pick.name} from inkwell to hand")


def _eff_ink_all_cheap(g, p, ctx, eff):
    """Put all characters with cost N or less into their players' inkwells
    facedown and exerted (Spooky Sight). Mass, so Ward does not apply."""
    cap = eff.get("max_cost", 3)
    victims = [c for c in list(g.chars.values()) if c.card.cost <= cap]
    for c in victims:
        g.chars.pop(c.uid, None)
        _ink_facedown(g, c.owner, c.card)
        for u in list(c.under) + list(c.boosted):
            g.players[c.owner].discard.append(u)
    if victims:
        g.emit(f"schema: inks {len(victims)} character(s) with cost <= {cap}")


def _eff_bottom_chosen(g, p, ctx, eff):
    """Put chosen opposing character on the bottom of their player's deck
    (Above the Crowd)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.chars.pop(tgt.uid, None)
    g.players[tgt.owner].deck.insert(0, tgt.card)
    for u in list(tgt.under) + list(tgt.boosted):
        g.players[tgt.owner].discard.append(u)
    g.emit(f"schema: puts {tgt.card.base_name}(P{tgt.owner}) on the bottom")


def _eff_opp_discard_to_bottom(g, p, ctx, eff):
    """Put up to N cards from chosen player's discard on the bottom of their
    deck (Taran - Magically Armed). Heuristic: the opponent, removing their
    costliest characters and songs first (recursion targets)."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    pile = g.players[opp].discard
    if not pile:
        return
    ranked = sorted(pile, key=lambda c: (c.is_character or
                                         getattr(c, "is_song", False), c.cost),
                    reverse=True)
    picks = ranked[:eff.get("count", 2)]
    for c in picks:
        pile.remove(c)
        g.players[opp].deck.insert(0, c)
    g.emit(f"schema: bottoms {len(picks)} card(s) from P{opp}'s discard")


def _eff_cycle_hand(g, p, ctx, eff):
    """Put any number of cards from hand on the bottom, then draw that many
    plus 1 (Aladdin & Genie - Mischievous Pals SLEIGHT OF HAND). Heuristic:
    bottom cards far above your ink (cost > ink + 2); always take the +1."""
    pl = g.players[p]
    ink = pl.ink_total
    bad = [c for c in pl.hand if c.cost > ink + 2]
    for c in bad:
        pl.hand.remove(c)
        pl.deck.insert(0, c)
    g.emit(f"schema: bottoms {len(bad)} card(s), draws {len(bad) + 1}")
    g.draw(p, len(bad) + eff.get("plus", 1))


def _eff_return_song_played(g, p, ctx, eff):
    """Return a song card you played this turn (cost <= N) from your discard
    to your hand (Aurora - Delightful Musician MELODIC REFRAIN)."""
    pl = g.players[p]
    names = {f[2] for f in g.turn_flags
             if isinstance(f, tuple) and len(f) == 3
             and f[0] == "song_played_name" and f[1] == p}
    cap = eff.get("max_cost", 3)
    pool = [c for c in pl.discard if getattr(c, "is_song", False)
            and c.name in names and c.cost <= cap]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    pl.discard.remove(pick)
    pl.hand.append(pick)
    g.emit(f"schema: returns {pick.name} from discard to hand")


def _eff_allow_play_from_discard(g, p, ctx, eff):
    """Remember Me: for the rest of this turn you may play characters from
    your discard (engine.legal_actions exposes them as "play_discard")."""
    g.turn_flags.add(("play_from_discard", p))
    g.emit("schema: may play characters from discard this turn")


def _eff_grant_sing_bonus(g, p, ctx, eff):
    """Ancestral Guitar FROM THE HEART: chosen character gains Singer and
    counts as having +N cost to sing songs this turn."""
    songs = [c for c in g.players[p].hand if getattr(c, "is_song", False)]
    tgt = _guitar_target(g, p, eff.get("amount", 2), songs)
    if tgt is None:
        return
    g.effects.append({"kind": "sing_bonus", "target": tgt.uid,
                      "amount": eff.get("amount", 2), "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} sings as cost "
           f"{abilities.singer_value(g, tgt)} this turn")


def _eff_free_move_to_location(g, p, ctx, eff):
    """Move a character of yours to a location for free (Hyperia City
    Express EASY COMMUTE). Heuristic: prefer a location whose move trigger
    is still unused this turn (Merlin's Shop), then the highest-lore one; the
    mover is a character not already there, preferring one at no location."""
    locs = list(g.my_locs(p))
    if not locs:
        return

    def _loc_key(l):
        fresh = bool(entries_for(l.card.name, "on_move_here")) and \
            not any(isinstance(k, tuple) and len(k) == 3
                and k[0] == "once" and k[2] == l.uid
                    for k in (getattr(g, "use_counts", {}) or {}))
        return (fresh, g.loc_lore(l), g.eff_loc_willpower(l))
    for loc in sorted(locs, key=_loc_key, reverse=True):
        movers = [c for c in g.my_chars(p) if c.location != loc.uid]
        if not movers:
            continue
        ch = max(movers, key=lambda c: (c.location is None, c.exerted,
                                        g.eff_lore(c)))
        ch.location = loc.uid
        g.emit(f"schema: {ch.card.base_name} moves to {loc.card.base_name} "
               f"(free)")
        abilities.on_move(g, ch, loc)
        return


def _eff_on_milled_play_self(g, p, ctx, eff):
    """The Torn Corner MEND THE PHOTO: when this card is put into your
    discard from your deck while you have Rivera Family Photo in play, you
    may play it from your discard for free (always: a free item)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card is None or card not in pl.discard:
        return
    pl.discard.remove(card)
    g.emit(f"schema: plays {card.name} from discard (free)")
    g._play_card(p, card, {}, free=True)


_EFFECTS.update({
    "gain_ink_drop": _eff_gain_ink_drop,
    "stat_mod_multi": _eff_stat_mod_multi,
    "discard_type_then_draw": _eff_discard_type_then_draw,
    "hand_to_n": _eff_hand_to_n,
    "grant_trigger_to_chosen": _eff_grant_trigger_to_chosen,
    "grant_keyword_wet": _eff_grant_keyword_wet,
    "grant_keywords_classification": _eff_grant_keywords_classification,
    "challenge_ready_chosen": _eff_challenge_ready_chosen,
    "opp_no_actions": _eff_opp_no_actions,
    "move_own_damage_to_opposing": _eff_move_own_damage_to_opposing,
    "heal_chosen": _eff_heal_chosen,
    "look_top_hand_ink": _eff_look_top_hand_ink,
    "look_top_ink_and_place": _eff_look_top_ink_and_place,
    "return_from_inkwell": _eff_return_from_inkwell,
    "ink_all_cheap": _eff_ink_all_cheap,
    "bottom_chosen": _eff_bottom_chosen,
    "opp_discard_to_bottom": _eff_opp_discard_to_bottom,
    "cycle_hand": _eff_cycle_hand,
    "return_song_played": _eff_return_song_played,
    "allow_play_from_discard": _eff_allow_play_from_discard,
    "grant_sing_bonus": _eff_grant_sing_bonus,
    "free_move_to_location": _eff_free_move_to_location,
    "on_milled_play_self": _eff_on_milled_play_self,
})


# ---------------------------------------------------------------------
# "You may" choices exposed to search. For each optional entry whose
# condition holds and which would actually do something, the engine adds a
# variant of the triggering action that declines it.
# ---------------------------------------------------------------------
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


def global_no_rush(g):
    """Is a 'all characters lose Rush and can't gain Rush' static in play
    (Flash - Efficient Clerk)? Applies to both sides."""
    for c in g.chars.values():
        for e in entries_for(c.card.name, "static"):
            if e.get("effect", {}).get("type") == "global_lose_rush":
                return True
    return False


def stone_by_day_suppressed(g, ch):
    """Angela - Night Warrior ETERNAL NIGHT: your Gargoyle characters lose
    the Stone by Day ability."""
    if not has_classification(g, ch, "Gargoyle"):
        return False
    for c in g.my_chars(ch.owner):
        for e in entries_for(c.card.name, "static"):
            if e.get("effect", {}).get("type") == "suppress_stone_by_day":
                return True
    return False


def opposing_aura_stat(g, ch, stat):
    """Stat change applied to this character by an OPPOSING permanent
    (Don Karnage - Debonair Pirate SO SUAVE: while exerted, each opposing
    damaged character gets -1 Lore)."""
    total = 0
    srcs = g.opp_chars(ch.owner)
    if legacy._on(g, "exerted_char_here"):       # Ursula's Garden (a location)
        srcs = list(srcs) + list(g.opp_locs(ch.owner))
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
    for it in g.items[loc.owner]:
        for e in entries_for(it.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "location_will_aura":
                continue
            want = eff.get("classification")
            if want and want not in loc.card.classifications:
                continue
            total += eff.get("amount", 0)
    return total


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


# ---------------------------------------------------------------------
# Set 14 (Hyperia City) full-set support, batch 2. Same conventions as the
# block above: heuristic choices are documented on each effect.
# ---------------------------------------------------------------------
def has_singer(g, ch):
    """Does this character have Singer right now (printed, conditional, or
    granted)?"""
    if ch.card.kw("Singer") is not None:
        return True
    if static_self_keyword_amount(g, ch, "singer"):
        return True
    return any(e["kind"] == "sing_bonus" and e["target"] == ch.uid
               for e in g.effects)


def item_has_ward(g, it):
    """Leaning Tower of Cheese-a EXTRA CHEESY: while you have 4 items named
    Leaning Tower of Cheese-a in play, your items gain Ward."""
    if legacy.items_unchoosable(g, it.owner):      # Aurora - Lore Guardian
        return True
    for src in g.items[it.owner]:
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "items_ward_if_count":
                continue
            n = sum(1 for i in g.items[it.owner]
                    if i.card.name == eff.get("name"))
            if n >= eff.get("count", 4):
                return True
    return False


def _flag_count(g, tag, p):
    return sum(1 for f in g.turn_flags if isinstance(f, tuple)
               and len(f) == 3 and f[0] == tag and f[1] == p)


def _cond_you_have_singer(g, p, ctx, cond):
    me = ctx.get("char")
    return any(has_singer(g, c) for c in g.my_chars(p)
               if not (cond.get("other") and me is not None
                       and c.uid == me.uid))


def _cond_opponent_discard_has(g, p, ctx, cond):
    return any(_card_matches(c, cond.get("filter"))
               for q in g.opponents(p) for c in g.players[q].discard)


def _cond_items_in_play_at_least(g, p, ctx, cond):
    return len(g.items[p]) >= cond.get("count", 1)


def _cond_paid_with_ink_drop(g, p, ctx, cond):
    """You removed an ink drop to play this card (Jousting Match, Intense
    Research, Wasabi - Future Thinker, Madam Mim - Resourceful Trickster)."""
    return bool((ctx.get("params") or {}).get("_drop_used"))


def _cond_actions_played_this_turn(g, p, ctx, cond):
    n = _flag_count(g, "played_action_n", p)
    if cond.get("exactly") is not None:
        return n == cond["exactly"]
    return n >= cond.get("min", 1)


def _cond_char_quested_this_turn(g, p, ctx, cond):
    return ("quested", p) in g.turn_flags


def _cond_opposing_damaged_this_turn(g, p, ctx, cond):
    return any(("char_damaged", q) in g.turn_flags for q in g.opponents(p))


def _cond_got_drop_this_turn(g, p, ctx, cond):
    return ("got_drop", p) in g.turn_flags


def _cond_self_banished_in_challenge(g, p, ctx, cond):
    return ctx.get("cause") == "challenge"


def _cond_song_name_in_discard(g, p, ctx, cond):
    """The song being played shares a name with a card in your discard
    (Jukebox ON REPEAT). The song itself is not in the discard yet."""
    song = ctx.get("song")
    return song is not None and any(c.name == song.name
                                    for c in g.players[p].discard)


def _cond_you_have_highest_cost_char(g, p, ctx, cond):
    if not g.chars:
        return False
    top = max(c.card.cost for c in g.chars.values())
    return any(c.card.cost == top for c in g.my_chars(p))


def _cond_played_item_unique_name(g, p, ctx, cond):
    """The item just played has a different name than each other item you
    have in play (Ariel - Collector of Oddities, Spyglass Hat)."""
    played = ctx.get("played_obj")
    if played is None:
        return False
    return not any(i.card.name == played.card.name and i is not played
                   for i in g.items[p])


def _cond_can_kill_with_damage(g, p, ctx, cond):
    n = cond.get("amount", 1)
    return any(not abilities.has_ward(g, c)
               and c.damage + max(0, n - g.eff_resist(c)) >= g.eff_willpower(c)
               for c in g.opp_chars(p))


def _cond_has_same_name_pair(g, p, ctx, cond):
    names = [c.name for c in g.players[p].hand]
    return any(names.count(n) >= 2 for n in set(names))


def _cond_opposing_evasive_present(g, p, ctx, cond):
    return any(g.has_evasive(c) for c in g.opp_chars(p))


def _cond_another_location_free(g, p, ctx, cond):
    me = ctx.get("char") or ctx.get("source")
    if me is None or not _obj_is_char(me) or me.location is None:
        return False
    return any(l.uid != me.location for l in g.my_locs(p))


def _cond_not_played_via_shift(g, p, ctx, cond):
    return (ctx.get("params") or {}).get("shift") is None


_CONDITIONS.update({
    "you_have_singer": _cond_you_have_singer,
    "opponent_discard_has": _cond_opponent_discard_has,
    "items_in_play_at_least": _cond_items_in_play_at_least,
    "paid_with_ink_drop": _cond_paid_with_ink_drop,
    "actions_played_this_turn": _cond_actions_played_this_turn,
    "char_quested_this_turn": _cond_char_quested_this_turn,
    "opposing_damaged_this_turn": _cond_opposing_damaged_this_turn,
    "got_drop_this_turn": _cond_got_drop_this_turn,
    "self_banished_in_challenge": _cond_self_banished_in_challenge,
    "song_name_in_discard": _cond_song_name_in_discard,
    "you_have_highest_cost_char": _cond_you_have_highest_cost_char,
    "played_item_unique_name": _cond_played_item_unique_name,
    "can_kill_with_damage": _cond_can_kill_with_damage,
    "has_same_name_pair": _cond_has_same_name_pair,
    "opposing_evasive_present": _cond_opposing_evasive_present,
    "another_location_free": _cond_another_location_free,
    "not_played_via_shift": _cond_not_played_via_shift,
})


def _strongest_opp(g, p, cond=None):
    return abilities._best_opp_char(
        g, p, cond=cond or (lambda gg, c: True),
        key=lambda c: (g.eff_strength(c), g.eff_lore(c)))


def _eff_debuff_no_sing(g, p, ctx, eff):
    """Chosen character gets -N Strength and can't exert to sing songs until
    the start of your next turn (Mamá Imelda's Blessing). Heuristic: the
    opposing character with the best singing value, then Strength."""
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (abilities.singer_value(g, c), g.eff_strength(c)))
    if tgt is None:
        return
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": -eff.get("amount", 1), "until": p})
    g.effects.append({"kind": "no_sing", "target": tgt.uid, "amount": 0,
                      "until": p})
    g.emit(f"schema: {tgt.card.base_name} -{eff.get('amount', 1)} Str, can't sing")


def _eff_reveal_top_take_type(g, p, ctx, eff):
    """Reveal the top N; every matching card goes to hand, the rest to the
    bottom (Russel - Finding Adventure HIDE AND SEEK)."""
    pl = g.players[p]
    n = min(eff.get("count", 2), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    took = [c for c in looked if _card_matches(c, eff.get("filter"))]
    for c in took:
        pl.hand.append(c)
    for c in looked:
        if c not in took:
            pl.deck.insert(0, c)
    g.emit(f"schema: reveals {n}, takes {len(took)}")


def _eff_opp_discard_all_type(g, p, ctx, eff):
    """Chosen opponent reveals their hand and discards each matching card
    (Shed Your Weary Load: every non-character card)."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    pl = g.players[opp]
    hit = [c for c in pl.hand if _card_matches(c, eff.get("filter"))]
    for c in hit:
        pl.hand.remove(c)
        g.discard_card(opp, c)
    g.emit(f"schema: P{opp} discards {len(hit)} card(s)")


def _eff_no_ready_chosen(g, p, ctx, eff):
    """Chosen opposing character can't ready at the start of their next turn
    (Tia Victoria). Heuristic: an exerted opponent first (the lock does
    nothing to a ready one), highest Lore then Strength."""
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.exerted, g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    g.effects.append({"kind": "no_ready", "target": tgt.uid, "amount": 0,
                      "until": None})
    g.emit(f"schema: {tgt.card.base_name} won't ready next turn")


def _eff_bottom_from_discard_or_banish_self(g, p, ctx, eff):
    """Put N cards from your discard on the bottom of your deck, or banish
    this character (Mama Imelda LET ME THROUGH). Heuristic: keep her whenever
    you can pay, bottoming the cheapest cards."""
    pl = g.players[p]
    n = eff.get("count", 3)
    me = ctx.get("char")
    if len(pl.discard) >= n:
        for c in sorted(pl.discard, key=lambda c: c.cost)[:n]:
            pl.discard.remove(c)
            pl.deck.insert(0, c)
        g.emit(f"schema: bottoms {n} card(s) from discard")
    elif me is not None and me.uid in g.chars:
        g.emit(f"schema: banishes {me.card.base_name} (couldn't pay)")
        g.banish_char(me, cause="effect")


def _eff_draw_if_name_match(g, p, ctx, eff):
    """Choose another character and reveal a character card in hand with the
    same name: draw a card (Rapunzel - Outgoing Artist PICTURE PERFECT)."""
    me = ctx.get("char")
    names = {c.card.base_name for c in g.chars.values()
             if me is None or c.uid != me.uid}
    if any(c.is_character and c.base_name in names
           for c in g.players[p].hand):
        g.draw(p, 1)


def _eff_move_damage_to_opposing(g, p, ctx, eff):
    """Move up to N damage from chosen character to chosen opposing character
    (Mim's Malice). Heuristic: from your most-damaged character onto the
    opposing character it would banish, else the best one."""
    src = [c for c in g.my_chars(p) if c.damage > 0]
    if not src:
        return
    s = max(src, key=lambda c: (c.damage, g.eff_lore(c)))
    n = min(eff.get("amount", 3), s.damage)
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.damage + n >= g.eff_willpower(c),
                             g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    g.move_damage(s, tgt, n)


def _eff_return_two_if_cheap(g, p, ctx, eff):
    """Choose 2 characters of yours; if one is cost 3 or less, return both to
    your hand (Un Poco Loco). Heuristic: a used-up (exerted) cheap character
    plus your most expensive exerted one, to replay their play triggers."""
    mine = list(g.my_chars(p))
    if len(mine) < 2:
        return
    cheap = [c for c in mine if c.card.cost <= eff.get("max_cost", 3)]
    if not cheap:
        return
    a = max(cheap, key=lambda c: (c.exerted, c.card.cost))
    rest = [c for c in mine if c.uid != a.uid]
    b = max(rest, key=lambda c: (c.exerted, c.card.cost))
    for c in (a, b):
        g.chars.pop(c.uid, None)
        g.players[p].hand.append(c.card)
        g.players[p].discard.extend(list(c.under) + list(c.boosted))
    g.emit(f"schema: returns {a.card.base_name} and {b.card.base_name} to hand")


def _eff_cost_reduce_name_pair(g, p, ctx, eff):
    """Reveal 2 cards with the same name: pay N less for the next card with
    that name this turn (Merlin's Wand). Heuristic: the priciest pair."""
    hand = g.players[p].hand
    pairs = [c for c in hand if sum(1 for d in hand if d.name == c.name) >= 2]
    if not pairs:
        return
    pick = max(pairs, key=lambda c: c.cost)
    g.discounts.append({"owner": p, "amount": eff.get("amount", 1),
                        "filt": "name:" + pick.name})
    g.emit(f"schema: next {pick.name} costs {eff.get('amount', 1)} less")


def _eff_reveal_top_maybe_hand(g, p, ctx, eff):
    """Reveal the top card; if it matches, put it into your hand (always),
    otherwise on the bottom (Belle - Reflective Writer, Abby Park)."""
    pl = g.players[p]
    if not pl.deck:
        return
    c = pl.deck.pop()
    if _card_matches(c, eff.get("filter")):
        pl.hand.append(c)
        g.emit(f"schema: reveals {c.name}, takes it")
    else:
        pl.deck.insert(0, c)
        g.emit(f"schema: reveals {c.name}, bottoms it")


def _eff_opponent_discard_or_drop(g, p, ctx, eff):
    """Each opponent may choose and discard a card; for each who doesn't, you
    get an ink drop (Shere Khan - Opportunistic Tycoon). The opponent's
    heuristic: discard their worst card while holding 3 or more."""
    for opp in _opp_players(g, p, ctx, "each"):
        pl = g.players[opp]
        if len(pl.hand) >= 3:
            c = abilities._worst_hand_card(g, opp)
            pl.hand.remove(c)
            g.discard_card(opp, c)
            g.emit(f"schema: P{opp} discards {c.name} instead")
        else:
            g.gain_ink_drop(p, eff.get("amount", 1), ctx.get("card").base_name)


def _eff_this_is_business(g, p, ctx, eff):
    """Chosen opponent chooses: they reveal and discard a card of your choice
    and get 2 ink drops, or you draw and get 2 ink drops. Heuristic for the
    opponent: give up their card (and take the drops) whenever they have one,
    since the other mode is a card plus 2 drops for you."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    pl = g.players[opp]
    if pl.hand:
        pick = max(pl.hand, key=lambda c: c.cost)
        pl.hand.remove(pick)
        g.discard_card(opp, pick)
        g.emit(f"schema: P{opp} discards {pick.name}")
        g.gain_ink_drop(opp, 2, "This Is Business")
    else:
        g.draw(p, 1)
        g.gain_ink_drop(p, 2, "This Is Business")


def _eff_banish_own_item_then(g, p, ctx, eff):
    """Banish chosen item of yours; if you do, run a follow-up (Honey Lemon -
    Testing the Limits, Chemical Reaction). Heuristic: an item with its own
    banish payoff first (Chem Balls), else the cheapest."""
    items = list(g.items[p])
    if not items:
        return
    def k(i):
        return (bool(entries_for(i.card.name, "on_banish_item")), -i.card.cost)
    it = max(items, key=k)
    g.emit(f"schema: banishes own item {it.card.base_name}")
    g.banish_item(it)
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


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


def _eff_move_self_free(g, p, ctx, eff):
    """Move this character to a location for free, firing move triggers
    (Arthur - Merlin's Assistant, Chief Bogo, Heihei). "other": must be a
    different location than the current one; "classification" restricts
    the destination (Hyperia City)."""
    ch = ctx.get("char") or ctx.get("source")
    if ch is None or not _obj_is_char(ch) or ch.uid not in g.chars:
        return
    loc = _best_location(g, p, exclude=ch.location,
                         classification=eff.get("classification"))
    if loc is None:
        return
    _move_char_to(g, ch, loc)
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


def _eff_buff_your_filtered(g, p, ctx, eff):
    """Your characters matching a filter get +N to a stat this turn
    (Goofy - Dancing Superstar: your other characters with Singer +1 Lore)."""
    me = ctx.get("char")
    n = 0
    for c in g.my_chars(p):
        if eff.get("exclude_self") and me is not None and c.uid == me.uid:
            continue
        if eff.get("singer") and not has_singer(g, c):
            continue
        if eff.get("classification") and not has_classification(g, c, eff["classification"]):
            continue
        g.effects.append({"kind": eff.get("stat", "lore"), "target": c.uid,
                          "amount": eff.get("amount", 1), "until": "eot"})
        n += 1
    g.emit(f"schema: {n} character(s) {eff.get('amount', 1):+d} {eff.get('stat', 'lore')}")


def _eff_look_top_take_rest_discard(g, p, ctx, eff):
    """Look at the top N; you may take one match into hand; the rest go to
    your discard (Héctor Rivera - Worldwide Sensation BIG HIT)."""
    pl = g.players[p]
    n = min(eff.get("count", 3), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    hits = [c for c in looked if _card_matches(c, eff.get("filter"))]
    if hits:
        pick = max(hits, key=lambda c: c.cost)
        looked.remove(pick)
        pl.hand.append(pick)
    for c in looked:
        pl.discard.append(c)
    g.emit(f"schema: looked at {n}, discarded {len(looked)}")
    if looked:
        dispatch_self_mill(g, p, looked)


def _eff_roxanne_move(g, p, ctx, eff):
    """Move this character and one of your other characters to the same
    location for free; the other gets +1 Lore this turn (Roxanne)."""
    me = ctx.get("char")
    loc = _best_location(g, p)
    if me is None or loc is None:
        return
    others = [c for c in g.my_chars(p) if c.uid != me.uid
              and c.location != loc.uid]
    if not others:
        return
    other = max(others, key=lambda c: (not c.exerted and g.is_dry(c),
                                       g.eff_lore(c)))
    if me.location != loc.uid:
        _move_char_to(g, me, loc)
    _move_char_to(g, other, loc)
    g.effects.append({"kind": "lore", "target": other.uid, "amount": 1,
                      "until": "eot"})


def _eff_self_ping_draw(g, p, ctx, eff):
    """You may deal 1 damage to this character; if you do, draw a card
    (Lady Tremaine - Scornful Snob). Heuristic: only if it survives."""
    me = ctx.get("source") or ctx.get("char")
    if me is None or not _obj_is_char(me) or me.uid not in g.chars:
        return
    if me.damage + 1 >= g.eff_willpower(me):
        return
    me.damage += 1
    g.draw(p, 1)
    g.emit(f"schema: {me.card.base_name} takes 1 to draw")


def _eff_no_challenge_damage_chosen(g, p, ctx, eff):
    """Chosen character of yours takes no damage while challenging this turn
    (Pushing Boundaries). Heuristic: your strongest character that can still
    challenge."""
    pool = [c for c in g.my_chars(p)
            if not c.exerted and (g.is_dry(c) or g.has_rush(c))] \
        or list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    g.effects.append({"kind": "no_challenge_damage", "target": tgt.uid,
                      "amount": 0, "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} takes no damage challenging")


def _eff_scry_one(g, p, ctx, eff):
    """Look at the top card; leave it on top or put it on the bottom.
    Heuristic: bottom it when you can't cast it soon (cost more than 2 above
    your current ink)."""
    pl = g.players[p]
    if not pl.deck:
        return
    c = pl.deck[-1]
    if c.cost > pl.ink_total + 2:
        pl.deck.pop()
        pl.deck.insert(0, c)
        g.emit(f"schema: bottoms {c.name}")


def _eff_mass_grant(g, p, ctx, eff):
    """Your (other) characters gain keywords until the start of your next
    turn (Wasabi - Future Thinker: Resist +1 and Ward)."""
    me = ctx.get("char")
    n = 0
    for c in list(g.my_chars(p)):
        if eff.get("exclude_self") and me is not None and c.uid == me.uid:
            continue
        for kw, amt in (eff.get("keywords") or {}).items():
            g.effects.append({"kind": kw, "target": c.uid, "amount": amt,
                              "until": "eot" if eff.get("duration") == "eot" else p})
        n += 1
    g.emit(f"schema: {n} character(s) gain {', '.join(eff.get('keywords') or {})}")


def _eff_return_from_discard_then(g, p, ctx, eff):
    """Return a matching card from your discard to your hand; if you do, run
    a follow-up (Honey Lemon - Ingenious Researcher: get 1 ink drop)."""
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    pl.discard.remove(pick)
    pl.hand.append(pick)
    g.emit(f"schema: returns {pick.name} from discard to hand")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_ink_from_hand(g, p, ctx, eff):
    """Put a card from your hand into your inkwell facedown and exerted
    (Daisy Duck - Savvy Investor, Spyglass Hat). Heuristic: the worst card;
    Spyglass Hat only with 2+ cards so the hand is not emptied."""
    pl = g.players[p]
    if len(pl.hand) < eff.get("min_hand", 1):
        return
    c = abilities._worst_hand_card(g, p)
    pl.hand.remove(c)
    _ink_facedown(g, p, c)
    g.emit(f"schema: inks {c.name} from hand")


def _eff_each_reveal_highest(g, p, ctx, eff):
    """Each player reveals the top card of their deck; the highest-cost
    card(s) go to their owners' hands, the rest to the bottom (Thomas
    O'Malley LUCKY BREAK)."""
    tops = {q: g.players[q].deck.pop() for q in g.seat_order(p)
            if g.players[q].deck}
    if not tops:
        return
    hi = max(c.cost for c in tops.values())
    for q, c in tops.items():
        if c.cost == hi:
            g.players[q].hand.append(c)
        else:
            g.players[q].deck.insert(0, c)
    g.emit("schema: LUCKY BREAK " + ", ".join(f"P{q}:{c.name}" for q, c in tops.items()))


def _eff_ink_chosen(g, p, ctx, eff):
    """Put chosen opposing character (filtered) into its player's inkwell
    facedown and exerted (Scram!, Bellwether)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.chars.pop(tgt.uid, None)
    _ink_facedown(g, tgt.owner, tgt.card)
    g.players[tgt.owner].discard.extend(list(tgt.under) + list(tgt.boosted))
    g.emit(f"schema: puts {tgt.card.base_name}(P{tgt.owner}) into their inkwell")


def _eff_banish_item_then_ink(g, p, ctx, eff):
    """You may banish chosen item; if you do, its player puts the top card of
    their deck into their inkwell (Clarabelle IMPROVE THE VIEW). Heuristic:
    the opponent's priciest unwarded item."""
    items = [i for i in g.opp_items(p) if not item_has_ward(g, i)]
    if not items:
        return
    it = max(items, key=lambda i: i.card.cost)
    q = it.owner
    g.emit(f"schema: banishes {it.card.base_name}(P{q})")
    g.banish_item(it)
    if g.players[q].deck:
        _ink_facedown(g, q, g.players[q].deck.pop())


def _eff_look3_ink_top_bottom(g, p, ctx, eff):
    """Look at the top 3: one into your inkwell, one on top, one on the
    bottom (Everything Else Is Obsolete). Heuristic: best on top, worst
    into the inkwell."""
    pl = g.players[p]
    n = min(3, len(pl.deck))
    if not n:
        return
    looked = sorted([pl.deck.pop() for _ in range(n)],
                    key=lambda c: _card_value(g, p, c))
    _ink_facedown(g, p, looked.pop(0))
    if looked:
        pl.deck.append(looked.pop())
    for c in looked:
        pl.deck.insert(0, c)


def _eff_grant_keyword_best(g, p, ctx, eff):
    """Chosen character of yours gains a keyword for a duration, aimed by
    purpose: "alert" at your strongest ready character without Evasive or
    Alert; "resist"/"evasive" at your best quester."""
    kw = eff.get("keyword")
    mine = list(g.my_chars(p))
    if kw == "alert":
        mine = [c for c in mine if not c.exerted and g.is_dry(c)
                and not g.can_challenge_evasive(c)]
        key = lambda c: g.eff_strength(c)
    else:
        key = lambda c: (g.eff_lore(c), g.eff_strength(c))
    if not mine:
        return
    tgt = max(mine, key=key)
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": kw, "target": tgt.uid,
                      "amount": eff.get("amount", 0), "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {kw}")


def _eff_no_challenge_chosen(g, p, ctx, eff):
    """Chosen opposing character can't challenge until the start of your
    next turn (Chief Bogo, Mr. Big). Heuristic: their strongest."""
    tgt = _strongest_opp(g, p, cond=lambda gg, c: not any(
        e["kind"] == "no_challenge" and e["target"] == c.uid
        for e in gg.effects))
    if tgt is None:
        return
    g.effects.append({"kind": "no_challenge", "target": tgt.uid,
                      "amount": 0, "until": p})
    g.emit(f"schema: {tgt.card.base_name} can't challenge")


def _eff_draw2_discard_play_location(g, p, ctx, eff):
    """Draw 2, then choose and discard a card; if it was a location you may
    play it from your discard for free (Tiana - Party Hostess). Heuristic:
    discard a location when you hold one (it comes straight back into play),
    else the worst card."""
    pl = g.players[p]
    g.draw(p, 2)
    if not pl.hand:
        return
    locs = [c for c in pl.hand if c.is_location]
    c = max(locs, key=lambda c: c.cost) if locs else abilities._worst_hand_card(g, p)
    pl.hand.remove(c)
    g.discard_card(p, c)
    g.emit(f"schema: discards {c.name}")
    if c.is_location and c in pl.discard:
        pl.discard.remove(c)
        g._play_card(p, c, {}, free=True)


def _eff_play_location_free(g, p, ctx, eff):
    """Play a location from your hand or discard for free; if a character
    sang this song, you may move them there for free (People Gonna Come
    Here)."""
    pl = g.players[p]
    cap = eff.get("max_cost", 99)
    pool = [(c, "hand") for c in pl.hand if c.is_location and c.cost <= cap] + \
           [(c, "discard") for c in pl.discard if c.is_location and c.cost <= cap]
    if not pool:
        return
    c, zone = max(pool, key=lambda t: (t[0].cost, t[1] == "discard"))
    if zone == "discard":
        pl.discard.remove(c)
    g._play_card(p, c, {}, free=True)
    loc = next((l for l in g.my_locs(p) if l.card is c), None)
    if loc is None:
        return
    for uid in list(getattr(g, "singers", []) or []):
        ch = g.chars.get(uid)
        if ch is not None:
            _move_char_to(g, ch, loc, "(singer)")


def _eff_chem_ball(g, p, ctx, eff):
    """Chem Ball burst: get 1 ink drop, then apply the rider."""
    g.gain_ink_drop(p, 1, ctx.get("card").base_name)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_kit_choice(g, p, ctx, eff):
    """Kit Cloudkicker - Sure Shot AERIAL ACROBATICS: choose one -- get an ink
    drop, or deal 1 damage to chosen character. Heuristic: the damage only
    when it banishes something."""
    if _cond_can_kill_with_damage(g, p, ctx, {"amount": 1}):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.damage + max(0, 1 - gg.eff_resist(c))
            >= gg.eff_willpower(c))
        if tgt is not None:
            g.deal_damage(tgt, 1)
            return
    g.gain_ink_drop(p, 1, "AERIAL ACROBATICS")


def _cond_opposing_char_present(g, p, ctx, cond):
    return any(not abilities.has_ward(g, c) for c in g.opp_chars(p))


_CONDITIONS["opposing_char_present"] = _cond_opposing_char_present


def _eff_damage_more_if_damaged(g, p, ctx, eff):
    """Deal N damage to chosen character; M instead if it already has damage
    (Air Drop). Heuristic: the best opposing character this banishes,
    counting the upgrade; else the best target."""
    lo, hi = eff.get("amount", 3), eff.get("amount_damaged", 5)

    def dmg(c):
        return max(0, (hi if c.damage > 0 else lo) - g.eff_resist(c))
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.damage + dmg(c) >= g.eff_willpower(c),
                             g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    g.deal_damage(tgt, hi if tgt.damage > 0 else lo)


_EFFECTS["damage_more_if_damaged"] = _eff_damage_more_if_damaged


_EFFECTS.update({
    "debuff_no_sing": _eff_debuff_no_sing,
    "reveal_top_take_type": _eff_reveal_top_take_type,
    "opp_discard_all_type": _eff_opp_discard_all_type,
    "no_ready_chosen": _eff_no_ready_chosen,
    "bottom_from_discard_or_banish_self": _eff_bottom_from_discard_or_banish_self,
    "draw_if_name_match": _eff_draw_if_name_match,
    "move_damage_to_opposing": _eff_move_damage_to_opposing,
    "return_two_if_cheap": _eff_return_two_if_cheap,
    "cost_reduce_name_pair": _eff_cost_reduce_name_pair,
    "reveal_top_maybe_hand": _eff_reveal_top_maybe_hand,
    "opponent_discard_or_drop": _eff_opponent_discard_or_drop,
    "this_is_business": _eff_this_is_business,
    "banish_own_item_then": _eff_banish_own_item_then,
    "move_self_free": _eff_move_self_free,
    "buff_your_filtered": _eff_buff_your_filtered,
    "look_top_take_rest_discard": _eff_look_top_take_rest_discard,
    "roxanne_move": _eff_roxanne_move,
    "self_ping_draw": _eff_self_ping_draw,
    "no_challenge_damage_chosen": _eff_no_challenge_damage_chosen,
    "scry_one": _eff_scry_one,
    "mass_grant": _eff_mass_grant,
    "return_from_discard_then": _eff_return_from_discard_then,
    "ink_from_hand": _eff_ink_from_hand,
    "each_reveal_highest": _eff_each_reveal_highest,
    "ink_chosen": _eff_ink_chosen,
    "banish_item_then_ink": _eff_banish_item_then_ink,
    "look3_ink_top_bottom": _eff_look3_ink_top_bottom,
    "grant_keyword_best": _eff_grant_keyword_best,
    "no_challenge_chosen": _eff_no_challenge_chosen,
    "draw2_discard_play_location": _eff_draw2_discard_play_location,
    "play_location_free": _eff_play_location_free,
    "chem_ball": _eff_chem_ball,
    "kit_choice": _eff_kit_choice,
})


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
    legacy.dispatch_ally_sing(g, p, singer, song)   # Pepa / Isabela / Dolores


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


def opposing_enters_damage(g, p, card):
    """Damage an entering character takes from an OPPOSING static (Lady
    Tremaine - Scornful Snob: opposing characters with Singer enter play
    with 1 damage)."""
    total = 0
    for src in g.opp_chars(p):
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


# ---------------------------------------------------------------------
# Set 13 (Attack of the Vine!) support.
# ---------------------------------------------------------------------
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


def _cond_named_exerted_in_play(g, p, ctx, cond):
    return any(c.exerted and c.card.base_name == cond.get("name")
               for c in g.my_chars(p))


def _cond_ink_total_at_least(g, p, ctx, cond):
    return g.players[p].ink_total >= cond.get("count", 5)


def _cond_more_inkwell_than_opponent(g, p, ctx, cond):
    return g.players[p].ink_total > g.max_opp(p, "ink_total")


def _cond_named_in_discard(g, p, ctx, cond):
    return any(c.base_name == cond.get("name")
               and (not cond.get("card_type") or _card_matches(c, {"card_type": cond["card_type"]}))
               for c in g.players[p].discard)


def _cond_sang_together(g, p, ctx, cond):
    return bool(ctx.get("together"))


def _cond_self_exerted_src(g, p, ctx, cond):
    src = ctx.get("source")
    return src is not None and getattr(src, "exerted", False)


def _cond_you_have_ready_dry_char(g, p, ctx, cond):
    return any(not c.exerted and g.is_dry(c) for c in g.my_chars(p))


def _cond_opposing_classification_present(g, p, ctx, cond):
    return any(has_classification(g, c, cond.get("classification"))
               and not abilities.has_ward(g, c) for c in g.opp_chars(p))


def _cond_you_discarded_this_turn(g, p, ctx, cond):
    """You discarded a card (from hand) this turn -- Maximus NO ESCAPE."""
    return ("discarded", p) in g.turn_flags


_CONDITIONS.update({
    "you_discarded_this_turn": _cond_you_discarded_this_turn,
    "you_have_ready_dry_char": _cond_you_have_ready_dry_char,
    "opposing_classification_present": _cond_opposing_classification_present,
    "named_exerted_in_play": _cond_named_exerted_in_play,
    "ink_total_at_least": _cond_ink_total_at_least,
    "more_inkwell_than_opponent": _cond_more_inkwell_than_opponent,
    "named_in_discard": _cond_named_in_discard,
    "sang_together": _cond_sang_together,
    "source_exerted": _cond_self_exerted_src,
})


def _eff_ready_chosen_locked(g, p, ctx, eff):
    """Ready chosen character of yours; it can't quest or challenge for the
    rest of this turn (Celia Mae, Abby Park - Over the Top, Mirabel).
    target: "self" | "ctx" (the character in ctx) | "chosen" (best exerted).
    Readying a locked body still matters: it can block, sing or use an exert
    ability."""
    t = eff.get("target", "chosen")
    if t == "self":
        tgt = ctx.get("source") if _obj_is_char(ctx.get("source")) else ctx.get("char")
    elif t == "ctx":
        tgt = ctx.get("char")
    else:
        pool = [c for c in g.my_chars(p) if c.exerted
                and _char_matches(g, c, eff.get("filter"))]
        tgt = max(pool, key=lambda c: (g.eff_willpower(c) - c.damage,
                                       abilities.singer_value(g, c))) if pool else None
    if tgt is None or not _obj_is_char(tgt) or not tgt.exerted \
            or tgt.uid not in g.chars:
        return
    tgt.exerted = False
    g.turn_flags.add(("no_quest", tgt.uid))
    g.effects.append({"kind": "no_challenge", "target": tgt.uid, "amount": 0,
                      "until": "eot"})
    g.emit(f"schema: readies {tgt.card.base_name} (can't quest or challenge)")


def _eff_heal_many_for_lore(g, p, ctx, eff):
    """Remove up to N damage total from any number of your characters; gain 1
    lore per damage removed (I'm Never Not by Your Side). Heuristic: most
    damaged first."""
    left = eff.get("amount", 4)
    total = 0
    for c in sorted(g.my_chars(p), key=lambda c: -c.damage):
        if left <= 0:
            break
        got = g.remove_damage(c, left)
        left -= got
        total += got
    if total and eff.get("lore_per"):
        g.gain_lore(p, total * eff["lore_per"])


def _eff_heal_then(g, p, ctx, eff):
    """Remove up to N damage from chosen character of yours; if any was
    removed, run a follow-up (Antonio Madrigal: ink the top card; Hana's
    Inkcaster: Resist +1 if there's a card under it)."""
    pool = [c for c in g.my_chars(p) if c.damage > 0]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (c.damage, g.eff_lore(c)))
    got = g.remove_damage(tgt, eff.get("amount", 2))
    if not got:
        return
    then = eff.get("then")
    if then:
        if then.get("type") == "grant_resist_if_under":
            if tgt.under or tgt.boosted:
                g.effects.append({"kind": "resist", "target": tgt.uid,
                                  "amount": then.get("amount", 1), "until": p})
        else:
            apply_effect(g, p, ctx, then)


def _eff_banish_self(g, p, ctx, eff):
    me = ctx.get("source") if _obj_is_char(ctx.get("source")) else ctx.get("char")
    if me is not None and me.uid in g.chars:
        g.emit(f"schema: {me.card.base_name} banishes itself")
        g.banish_char(me, cause="effect")


def _eff_grant_to_merged(g, p, ctx, eff):
    """'This character gains <keyword> until the start of your next turn'
    on the character just shifted (Meilin Lee - Superficially Obedient)."""
    ch = ctx.get("char")
    if ch is None:
        return
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": eff.get("keyword"), "target": ch.uid,
                      "amount": eff.get("amount", 0), "until": until})


def _eff_no_ready_exerted_opposing(g, p, ctx, eff):
    """Chosen opposing EXERTED character can't ready at the start of their
    next turn (Ming Lee - Overprotective Parent)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: c.exerted,
        key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    g.effects.append({"kind": "no_ready", "target": tgt.uid, "amount": 0,
                      "until": None})


def _eff_shift_discount(g, p, ctx, eff):
    """You pay N less for the next character you shift this turn
    (Mrs. Incredible - Created by the Vine TORRENT)."""
    g.discounts.append({"owner": p, "amount": eff.get("amount", 1),
                        "filt": "shift"})


def _eff_punch(g, p, ctx, eff):
    """Chosen character gains Rush and Challenger +2 this turn (You've Got
    Some Punch). Heuristic: a ready character played this turn (Rush lets
    it challenge now), else your strongest ready character."""
    wet = [c for c in g.my_chars(p) if not c.exerted and not g.is_dry(c)]
    ready = [c for c in g.my_chars(p) if not c.exerted]
    pool = wet or ready or list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    for kw, amt in (("rush", 0), ("challenger", 2)):
        g.effects.append({"kind": kw, "target": tgt.uid, "amount": amt,
                          "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} gains Rush and Challenger +2")


def _distinct_inks(g, p):
    inks = set()
    for c in g.my_chars(p):
        inks |= set(c.card.ink_types)
    return len(inks)


def _eff_draw_per_ink(g, p, ctx, eff):
    """Chosen player draws a card for each different ink type of characters
    you have in play (With a Few Good Friends; chosen player = you)."""
    g.draw(p, _distinct_inks(g, p))


def _eff_one_and_only(g, p, ctx, eff):
    """Choose a character; banish all other characters with the same name
    (One and Only). Heuristic: the name that banishes the most opposing
    lore net of your own; skip if no name gains anything."""
    best, gain = None, 0
    for name in {c.card.base_name for c in g.chars.values()}:
        group = [c for c in g.chars.values() if c.card.base_name == name]
        if len(group) < 2:
            continue
        # keep the copy that is best for us: our own best, else any
        keep = max(group, key=lambda c: (c.owner == p, g.eff_lore(c)))
        val = sum((g.eff_lore(c) + 1) * (1 if c.owner != p else -1)
                  for c in group if c is not keep)
        if val > gain:
            best, gain = (name, keep), val
    if best is None:
        return
    name, keep = best
    for c in [c for c in g.chars.values()
              if c.card.base_name == name and c is not keep]:
        g.banish_char(c, cause="effect")


def _eff_mass_grant_class(g, p, ctx, eff):
    """Your characters of a classification gain keywords (and optionally can
    challenge ready characters) for a duration (Protective Aura, Attack of
    the Vine!)."""
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    n = 0
    for c in g.my_chars(p):
        if eff.get("classification") and not has_classification(g, c, eff["classification"]):
            continue
        for kw, amt in (eff.get("keywords") or {}).items():
            g.effects.append({"kind": kw, "target": c.uid, "amount": amt,
                              "until": until})
        n += 1
    g.emit(f"schema: {n} {eff.get('classification', '')} character(s) gain "
           f"{', '.join(eff.get('keywords') or {})}")


def _eff_siphon(g, p, ctx, eff):
    """Source of the Vine SIPHON: whenever an opposing character quests, you
    gain 1 lore unless their player pays 1 Ink. The questing player's choice
    is part of their quest action (engine adds a ("siphon", "refuse")
    variant for search); without a choice they pay when they can."""
    opp = g.active if g.active != p else g.target_opponent(p)
    refuse = (getattr(g, "action_choices", {}) or {}).get("siphon") == "refuse"
    if not refuse and g.players[opp].ink_ready >= 1:
        g.pay_ink(opp, 1)
        g.emit(f"schema: P{opp} pays 1 ink (SIPHON)")
    else:
        g.gain_lore(p, 1, "SIPHON")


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
    for src in g.opp_chars(p):
        for e in entries_for(src.card.name, "static"):
            if e.get("effect", {}).get("type") == "opp_top_faceup":
                return True
    return False


def _opponent_wants_ink_top(g, q):
    """Laugh Canister COPYCAT: chosen opponent MAY put their top card into
    their inkwell. They decline when it hurts them:
      - their deck is nearly empty (each card taken brings decking closer),
      - their top card is faceup (Roz) and is one they want to draw,
      - a catch-up ability of theirs needs the other player to have more
        ink, and taking this card would switch it off,
      - they already have more ink than anything in their hand needs.
    Otherwise a free card of ink is taken."""
    pl = g.players[q]
    if len(pl.deck) <= 6:
        return False
    if top_card_faceup(g, q) and pl.deck:
        top = pl.deck[-1]
        if top.cost <= pl.ink_total + 2 or top.is_character:
            return False
    other = g.players[g.target_opponent(q)]
    if other.ink_total == pl.ink_total + 1:
        for src in list(g.my_chars(q)) + list(g.items[q]) + list(g.my_locs(q)):
            for e in registry().get(src.card.name) or ():
                if isinstance(e, dict) and "opponent_more_inkwell" in json.dumps(e):
                    return False
    need = max([c.cost for c in pl.hand] or [0])
    if pl.ink_total >= need + 3 and pl.ink_total >= 8:
        return False
    return True


def _eff_laugh_canister(g, p, ctx, eff):
    """Laugh Canister COPYCAT: you put your top card into your inkwell; the
    chosen opponent may do the same (their choice, see
    _opponent_wants_ink_top)."""
    if g.players[p].deck:
        _ink_facedown(g, p, g.players[p].deck.pop())
    q = g.target_opponent(p)
    if q is not None and g.players[q].deck and _opponent_wants_ink_top(g, q):
        _ink_facedown(g, q, g.players[q].deck.pop())
        g.emit(f"schema: P{q} also inks their top card")
    else:
        g.emit(f"schema: P{q} declines to ink their top card")


_EFFECTS["laugh_canister"] = _eff_laugh_canister


def _eff_ready_inkwell(g, p, ctx, eff):
    """Ready all cards in your inkwell (Belle & Beast INSPIRING DANCE)."""
    pl = g.players[p]
    pl.ink_well = pl.ink_total


def _eff_ready_others_no_quest(g, p, ctx, eff):
    """Ready your other characters; they can't quest this turn (Belle & Beast
    APPRECIATIVE AUDIENCE)."""
    me = ctx.get("source") or ctx.get("char")
    for c in g.my_chars(p):
        if me is not None and c.uid == getattr(me, "uid", None):
            continue
        if c.exerted:
            c.exerted = False
            g.turn_flags.add(("no_quest", c.uid))


def _eff_quackerjack(g, p, ctx, eff):
    """Put the top 4 cards into your discard; you may deal 1 damage to chosen
    character per item card milled (Quackerjack EVIL DESIGN)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    milled = [pl.deck.pop() for _ in range(n)]
    pl.discard.extend(milled)
    items = sum(1 for c in milled if c.is_item)
    if milled:
        dispatch_self_mill(g, p, milled)
    if items:
        tgt = abilities._best_opp_char(
            g, p, key=lambda c: (c.damage + max(0, items - g.eff_resist(c))
                                 >= g.eff_willpower(c), g.eff_lore(c)))
        if tgt is not None:
            g.deal_damage(tgt, items)


def _eff_banished_to_inkwell(g, p, ctx, eff):
    """When this character is banished, you may put this card into your
    inkwell facedown and exerted (Ellie Fredricksen - Adventure Partner).
    Always: a banished body is worth more as ink."""
    card = ctx.get("card")
    pl = g.players[p]
    if card in pl.discard:
        pl.discard.remove(card)
        _ink_facedown(g, p, card)
        g.emit(f"schema: {card.name} goes into the inkwell")


def _eff_buff_chosen_turn(g, p, ctx, eff):
    """Chosen character of yours gets stat/keyword boosts this turn (Alpha
    WHO WANTS A TREAT?, Translation Collar, The Weedwhacker). Heuristic: your
    strongest ready character; "quester": the best ready, dry quester."""
    mine = [c for c in g.my_chars(p) if not c.exerted] or list(g.my_chars(p))
    if eff.get("filter_classification"):          # Flash: a Detective
        want = eff["filter_classification"]
        mine = [c for c in g.my_chars(p) if has_classification(g, c, want)]
    if eff.get("aim") == "quester":
        mine = [c for c in g.my_chars(p) if not c.exerted and g.is_dry(c)]
        key = lambda c: g.eff_lore(c)
    else:
        key = lambda c: g.eff_strength(c)
    if not mine:
        return
    tgt = max(mine, key=key)
    for kw, amt in (eff.get("grants") or {}).items():
        g.effects.append({"kind": kw, "target": tgt.uid, "amount": amt,
                          "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} gets {eff.get('grants')}")


def _eff_ink_own_chosen(g, p, ctx, eff):
    """Put chosen character of yours into your inkwell facedown and exerted
    (Randall Boggs - Scary Smart, mandatory). Heuristic: your lowest-value
    character, which may be Randall himself."""
    mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = min(mine, key=lambda c: (g.eff_lore(c), c.card.cost, -c.damage))
    g.chars.pop(tgt.uid, None)
    _ink_facedown(g, p, tgt.card)
    g.players[p].discard.extend(list(tgt.under) + list(tgt.boosted))
    g.emit(f"schema: puts own {tgt.card.base_name} into the inkwell")


def _eff_each_player_ink_top(g, p, ctx, eff):
    """Each player puts the top N cards of their deck into their inkwell
    (Power Surge; Laugh Canister: you, then the opponent may)."""
    for q in g.seat_order(p):
        for _ in range(eff.get("count", 1)):
            if g.players[q].deck:
                _ink_facedown(g, q, g.players[q].deck.pop())


def _eff_muntz_quest(g, p, ctx, eff):
    """Charles Muntz FIND THAT BIRD!: look at the top card; if it's a
    character named Kevin, take it and gain 3 lore; else top or bottom."""
    pl = g.players[p]
    if not pl.deck:
        return
    top = pl.deck[-1]
    if top.is_character and top.base_name == "Kevin":
        pl.hand.append(pl.deck.pop())
        g.gain_lore(p, 3, "FIND THAT BIRD!")
    else:
        _eff_scry_one(g, p, ctx, eff)


def _eff_permanent_to_inkwell(g, p, ctx, eff):
    """Put chosen item or location into its player's inkwell facedown and
    exerted (We've Got a Lot to Do!). Heuristic: the opponent's costliest."""
    cands = [(i, "item") for i in g.opp_items(p) if not item_has_ward(g, i)] + \
            ([] if eff.get("items_only") else [(l, "loc") for l in g.opp_locs(p)])
    if not cands:
        return
    obj, kind = max(cands, key=lambda t: t[0].card.cost)
    if kind == "item":
        g.items[obj.owner].remove(obj)
    else:
        g.locs.pop(obj.uid, None)
        for c in g.chars.values():
            if c.location == obj.uid:
                c.location = None
    _ink_facedown(g, obj.owner, obj.card)
    g.emit(f"schema: puts {obj.card.base_name} into P{obj.owner}'s inkwell")


def _eff_closet_door(g, p, ctx, eff):
    """Closet Door Portal WHO'S THERE?: look at the top 3; you may play a
    character, item or location with cost 6 or less for free; rest bottom;
    then put this card into your inkwell."""
    pl = g.players[p]
    n = min(3, len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    hits = [c for c in looked if not c.is_action and c.cost <= eff.get("max_cost", 6)]
    pick = max(hits, key=lambda c: c.cost) if hits else None
    for c in looked:
        if c is not pick:
            pl.deck.insert(0, c)
    src = ctx.get("source")
    if src is not None and src in g.items[p]:
        g.items[p].remove(src)
        _ink_facedown(g, p, src.card)
    if pick is not None:
        g.emit(f"schema: plays {pick.name} free (Closet Door Portal)")
        g._play_card(p, pick, {}, free=True)


def _eff_discard_type_then(g, p, ctx, eff):
    """You may discard a card matching a filter; if you do, run a follow-up
    (Sprout - Experiment 509: discard an Alien or location, deal 2)."""
    pl = g.players[p]
    pool = [c for c in pl.hand if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    c = min(pool, key=lambda c: c.cost)
    pl.hand.remove(c)
    g.discard_card(p, c)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_banish_chosen_class(g, p, ctx, eff):
    """Banish chosen character of a classification (The Weedwhacker
    CLEAR-CUT: Vineling)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: has_classification(gg, c, eff.get("classification")))
    if tgt is not None:
        g.banish_char(tgt, cause="effect")


def _eff_return_to_hand_multi(g, p, ctx, eff):
    """Return up to N chosen characters/items/locations (Narrow Escape)."""
    for _ in range(eff.get("count", 2)):
        before = (len(g.chars), len(g.all_items()), len(g.locs))
        _eff_return_to_hand(g, p, ctx, eff)
        after = (len(g.chars), len(g.all_items()), len(g.locs))
        if before == after:
            return


def _eff_staff_next(g, p, ctx, eff):
    """Powhatan's Staff: the next character you play this turn enters play
    exerted and gains Bodyguard until the start of your next turn."""
    g.turn_flags.add(("staff_next", p))


_EFFECTS.update({
    "ready_chosen_locked": _eff_ready_chosen_locked,
    "heal_many_for_lore": _eff_heal_many_for_lore,
    "heal_then": _eff_heal_then,
    "banish_self": _eff_banish_self,
    "grant_to_merged": _eff_grant_to_merged,
    "no_ready_exerted_opposing": _eff_no_ready_exerted_opposing,
    "shift_discount": _eff_shift_discount,
    "punch": _eff_punch,
    "draw_per_ink": _eff_draw_per_ink,
    "one_and_only": _eff_one_and_only,
    "mass_grant_class": _eff_mass_grant_class,
    "siphon": _eff_siphon,
    "ready_inkwell": _eff_ready_inkwell,
    "ready_others_no_quest": _eff_ready_others_no_quest,
    "quackerjack": _eff_quackerjack,
    "banished_to_inkwell": _eff_banished_to_inkwell,
    "buff_chosen_turn": _eff_buff_chosen_turn,
    "ink_own_chosen": _eff_ink_own_chosen,
    "each_player_ink_top": _eff_each_player_ink_top,
    "muntz_quest": _eff_muntz_quest,
    "permanent_to_inkwell": _eff_permanent_to_inkwell,
    "closet_door": _eff_closet_door,
    "discard_type_then": _eff_discard_type_then,
    "banish_chosen_class": _eff_banish_chosen_class,
    "return_to_hand_multi": _eff_return_to_hand_multi,
    "staff_next": _eff_staff_next,
})


# ---------------------------------------------------------------------
# Set 12 support.
# ---------------------------------------------------------------------
def can_quest_wet(g, ch):
    """This character can quest the turn he's played (Dash Parr - Lava
    Runner RECORD TIME)."""
    return static_self_keyword(g, ch, "quest_when_wet")


def blocks_quest_only(g, ch):
    """'This character can't quest unless ...' (Monterey Jack - Hypnotized
    by Cheese), or an opposing permanent forbids it (Mother Gothel -
    Selfish Manipulator)."""
    if legacy.opponents_cant_quest(g, ch):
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
    for it in g.items[loc.owner]:
        for e in entries_for(it.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "locations_protected_from_cost" \
                    and attacker.card.cost <= eff.get("max_cost", 2):
                return True
    return False


def dispatch_location_challenged_banished(g, loc):
    """'Whenever a location is challenged and banished' watchers on either
    side (Fergus - Outpost Builder HOLD FAST)."""
    for owner in g.seat_order(g.active):
        for src in list(g.my_chars(owner)):
            ents = entries_for(src.card.name, "on_location_challenged_banished")
            if ents:
                _run(g, owner, {"card": src.card, "char": src, "source": src,
                                "loc": loc}, ents)


def _cond_any_of(g, p, ctx, cond):
    return any(check_condition(g, p, ctx, c) for c in cond.get("any_of") or [])


def _cond_healed_this_turn(g, p, ctx, cond):
    return ("healed", p) in g.turn_flags


def _cond_you_have_char_with_willpower(g, p, ctx, cond):
    me = ctx.get("char") if cond.get("other") else None
    return any(g.eff_willpower(c) >= cond.get("min", 4) for c in g.my_chars(p)
               if me is None or c.uid != me.uid)


def _cond_opponent_more_chars(g, p, ctx, cond):
    return len(list(g.opp_chars(p))) > len(list(g.my_chars(p)))


def _cond_played_class_this_turn(g, p, ctx, cond):
    return ("played_class", p, cond.get("classification")) in g.turn_flags


def _cond_song_was_sung(g, p, ctx, cond):
    return bool(getattr(g, "singers", None))


def _cond_classification_count_at_least(g, p, ctx, cond):
    return sum(1 for c in g.my_chars(p)
               if has_classification(g, c, cond.get("classification"))) \
        >= cond.get("count", 1)


def _cond_item_in_discard(g, p, ctx, cond):
    src = ctx.get("source")
    return any(c.is_item and (src is None or c is not getattr(src, "card", None))
               for c in g.players[p].discard)


def _cond_exerted_item(g, p, ctx, cond):
    return any(i.exerted for i in g.items[p])


_CONDITIONS.update({
    "any_of": _cond_any_of,
    "healed_this_turn": _cond_healed_this_turn,
    "you_have_char_with_willpower": _cond_you_have_char_with_willpower,
    "opponent_more_chars": _cond_opponent_more_chars,
    "played_class_this_turn": _cond_played_class_this_turn,
    "song_was_sung": _cond_song_was_sung,
    "classification_count_at_least": _cond_classification_count_at_least,
    "item_in_discard": _cond_item_in_discard,
    "exerted_item": _cond_exerted_item,
})


def _eff_gain_lore_healed(g, p, ctx, eff):
    """Gain 1 lore for each 1 damage removed (Isabela Madrigal - Caring
    Cultivator DO NO WRONG)."""
    n = ctx.get("healed", 0)
    if n:
        g.gain_lore(p, n, "DO NO WRONG")


def _eff_heal_self_or_chosen(g, p, ctx, eff):
    """Remove up to N damage: from this character ("self"), or from your
    most-damaged character, falling back to one of your damaged locations
    when "locations" is set (Julieta Madrigal, Julieta's Arepas)."""
    if eff.get("target") == "self":
        me = ctx.get("char")
        if me is not None and _obj_is_char(me) and me.uid in g.chars:
            g.remove_damage(me, eff.get("amount", 1))
        return
    pool = [c for c in g.my_chars(p) if c.damage > 0]
    if pool:
        tgt = max(pool, key=lambda c: (c.damage, g.eff_lore(c)))
        g.remove_damage(tgt, eff.get("amount", 1))
        return
    if eff.get("locations"):
        locs = [l for l in g.my_locs(p) if l.damage > 0]
        if locs:
            l = max(locs, key=lambda l: l.damage)
            l.damage = max(0, l.damage - eff.get("amount", 1))


def _eff_pump_by_willpower(g, p, ctx, eff):
    """Chosen character gets +Strength equal to their Willpower this turn
    (Ranger Team-Up). Heuristic: your ready character with the most
    Willpower that can still challenge."""
    pool = [c for c in g.my_chars(p) if not c.exerted
            and (g.is_dry(c) or g.has_rush(c))] or list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_willpower(c))
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": g.eff_willpower(tgt), "until": "eot"})


def _eff_shift_from_discard(g, p, ctx, eff):
    """Shift a character from your discard for free (Metamorphosis).
    Heuristic: the most expensive card with a legal Shift target."""
    pl = g.players[p]
    best = None
    for c in pl.discard:
        if not c.is_character:
            continue
        for params in abilities.play_param_options(g, p, c):
            pd = dict(params)
            if "shift" in pd and not pd.get("drop_shift") and not pd.get("alt_shift"):
                if best is None or c.cost > best[0].cost:
                    best = (c, pd)
    if best is None:
        return
    c, pd = best
    pl.discard.remove(c)
    g.emit(f"schema: shifts {c.name} from discard (free)")
    g._play_card(p, c, pd, free=True)


def _eff_char_from_discard_to_top(g, p, ctx, eff):
    """Put a character card from your discard on the top of your deck
    (Safety Rope GRAB HOLD!). Heuristic: the most expensive."""
    pl = g.players[p]
    pool = [c for c in pl.discard if c.is_character]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    pl.discard.remove(c)
    pl.deck.append(c)


def _eff_banish_self_item_then(g, p, ctx, eff):
    """Banish this item; then run a follow-up (Safety Rope PACK IT UP)."""
    src = ctx.get("source")
    if src is None or src not in g.items[p]:
        return
    g.banish_item(src)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_return_own_then(g, p, ctx, eff):
    """Return chosen character of yours (filtered) to your hand; then run a
    follow-up, optionally only if the returned card matches a filter
    (Snow White - Merry as the Morning, Super Relocation Program).
    Heuristic: an exerted one first (already used this turn), then the one
    with the costliest replay value."""
    me = ctx.get("char")
    pool = [c for c in g.my_chars(p) if _char_matches(g, c, eff.get("filter"))
            and not (eff.get("exclude_self") and me is not None and c.uid == me.uid)
            and not (eff.get("only_exerted") and not c.exerted)]
    if not pool:
        return
    want = eff.get("prefer_classification")
    tgt = max(pool, key=lambda c: (bool(want and has_classification(g, c, want)),
                                   c.exerted, c.card.cost))
    g.chars.pop(tgt.uid, None)
    g.players[p].hand.append(tgt.card)
    g.players[p].discard.extend(list(tgt.under) + list(tgt.boosted))
    g.emit(f"schema: returns own {tgt.card.base_name} to hand")
    legacy.note_returned(g, tgt)
    then = eff.get("then")
    if then and (not eff.get("then_if_classification")
                 or eff["then_if_classification"] in tgt.card.classifications):
        apply_effect(g, p, ctx, then)


def _eff_banished_to_hand(g, p, ctx, eff):
    """Return this banished card from your discard to your hand
    (Snow White - Merry as the Morning NEVER FORGOTTEN)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card in pl.discard:
        pl.discard.remove(card)
        pl.hand.append(card)


def _eff_damage_each_own_other(g, p, ctx, eff):
    """Deal N damage to each of your other characters (Pepa Madrigal -
    Calm Before the Storm STORMY WEATHER)."""
    me = ctx.get("char")
    for c in list(g.my_chars(p)):
        if me is not None and c.uid == me.uid:
            continue
        if c.uid in g.chars:
            g.deal_damage(c, eff.get("amount", 1))


def _eff_exert_own_except(g, p, ctx, eff):
    """Exert all your characters not named X (Mor'du FEROCIOUS ROAR)."""
    for c in g.my_chars(p):
        if c.card.base_name != eff.get("name"):
            c.exerted = True


def _eff_tutor_then(g, p, ctx, eff):
    """Search your deck for a matching card, put it into your hand, shuffle;
    then run a follow-up (Don't Be Nervous)."""
    pl = g.players[p]
    pool = [c for c in pl.deck if _card_matches(c, eff.get("filter"))]
    if pool:
        c = max(pool, key=lambda c: c.cost)
        pl.deck.remove(c)
        pl.hand.append(c)
        g.rng.shuffle(pl.deck)
        g.emit(f"schema: searches out {c.name}")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


def _eff_conditional(g, p, ctx, eff):
    """Run an effect only if a condition holds at this point of the
    resolution (second sentences like 'If you have ..., draw 2')."""
    if check_condition(g, p, ctx, eff.get("if")):
        apply_effect(g, p, ctx, eff.get("then") or {})


def _eff_each_shuffle_chars_from_discard(g, p, ctx, eff):
    """Each player shuffles all character cards from their discard into
    their deck (DunBroch Family Tapestry)."""
    for q in g.seat_order(p):
        pl = g.players[q]
        chars = [c for c in pl.discard if c.is_character]
        for c in chars:
            pl.discard.remove(c)
        pl.deck.extend(chars)
        g.rng.shuffle(pl.deck)


def _eff_support_with_willpower(g, p, ctx, eff):
    """Add this character's Willpower to another chosen character's Strength
    this turn (Zipper - Big Helper). Heuristic: your strongest ready
    character that can still challenge."""
    me = ctx.get("char")
    pool = [c for c in g.my_chars(p) if c.uid != getattr(me, "uid", None)
            and not c.exerted and (g.is_dry(c) or g.has_rush(c))]
    if not pool or me is None:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": g.eff_willpower(me), "until": "eot"})


def _eff_ready_item(g, p, ctx, eff):
    """Ready chosen item of yours (Edna Mode - Super Suit Designer).
    Heuristic: the costliest exerted item."""
    pool = [i for i in g.items[p] if i.exerted]
    if pool:
        max(pool, key=lambda i: i.card.cost).exerted = False


def _eff_scry_player(g, p, ctx, eff):
    """Look at the top card of chosen player's deck; top or bottom (Bruno
    Madrigal - Seeing the Future). Heuristic: the opponent's deck, bottoming
    anything worth drawing; else scry your own."""
    q = g.target_opponent(p)
    opp = g.players[q]
    if opp.deck:
        c = opp.deck[-1]
        if c.cost <= opp.ink_total + 2 or c.is_character:
            opp.deck.insert(0, opp.deck.pop())
            g.emit(f"schema: bottoms P{q}'s top card")
            return
    _eff_scry_one(g, p, ctx, eff)


def _eff_discard_to_inkwell_each(g, p, ctx, eff):
    """Each player may put up to N cards from their discard into their
    inkwell facedown and exerted (Kida - Crystal Scion). Heuristic: each
    player takes the full amount (free ink)."""
    n = eff.get("count", 5)
    for q in g.seat_order(p):
        pl = g.players[q]
        for c in sorted(pl.discard, key=lambda c: c.cost)[:n]:
            pl.discard.remove(c)
            _ink_facedown(g, q, c)


def _eff_each_ink_two_chars(g, p, ctx, eff):
    """Each player chooses 2 of their characters and puts them into their
    inkwell facedown and exerted (Escape Plan). Each picks their least
    valuable characters."""
    for q in g.seat_order(p):
        mine = sorted(g.my_chars(q), key=lambda c: (g.eff_lore(c), c.card.cost))
        for c in mine[:eff.get("count", 2)]:
            g.chars.pop(c.uid, None)
            _ink_facedown(g, q, c.card)
            g.players[q].discard.extend(list(c.under) + list(c.boosted))


def _eff_look2_top_bottom(g, p, ctx, eff):
    """Look at the top 2: one on top, the other on the bottom (Gadget's
    Goggles). Best on top."""
    pl = g.players[p]
    n = min(2, len(pl.deck))
    if n < 2:
        return
    a, b = pl.deck.pop(), pl.deck.pop()
    keep, bot = (a, b) if _card_value(g, p, a) >= _card_value(g, p, b) else (b, a)
    pl.deck.insert(0, bot)
    pl.deck.append(keep)


def _eff_scry_to_discard(g, p, ctx, eff):
    """Look at the top card; leave it or put it into your discard
    (Shepherd's Journal MARGIN NOTES)."""
    pl = g.players[p]
    if pl.deck and _card_value(g, p, pl.deck[-1]) < 2:
        c = pl.deck.pop()
        pl.discard.append(c)
        dispatch_self_mill(g, p, [c])


def _eff_casa_heal(g, p, ctx, eff):
    """Casa Madrigal HEALING HOME: remove up to 2 damage from the quester,
    then up to 2 from this location."""
    ch = ctx.get("char")
    if ch is not None and ch.uid in g.chars:
        g.remove_damage(ch, eff.get("amount", 2))
    loc = ctx.get("source")
    if loc is not None and getattr(loc, "uid", None) in g.locs \
            and getattr(loc, "damage", 0):
        loc.damage = max(0, loc.damage - eff.get("amount", 2))


def _eff_hand_reset_banish_item(g, p, ctx, eff):
    """Syndrome's Remote LEARN FROM THEIR LOSSES: you may banish this item to
    discard your hand and draw 2. Heuristic: with 2 or fewer cards."""
    src = ctx.get("source")
    pl = g.players[p]
    if src is None or src not in g.items[p] or len(pl.hand) > 2:
        return
    g.banish_item(src)
    for c in list(pl.hand):
        pl.hand.remove(c)
        g.discard_card(p, c)
    g.draw(p, 2)


_EFFECTS.update({
    "gain_lore_healed": _eff_gain_lore_healed,
    "heal_self_or_chosen": _eff_heal_self_or_chosen,
    "pump_by_willpower": _eff_pump_by_willpower,
    "shift_from_discard": _eff_shift_from_discard,
    "char_from_discard_to_top": _eff_char_from_discard_to_top,
    "banish_self_item_then": _eff_banish_self_item_then,
    "return_own_then": _eff_return_own_then,
    "banished_to_hand": _eff_banished_to_hand,
    "damage_each_own_other": _eff_damage_each_own_other,
    "exert_own_except": _eff_exert_own_except,
    "tutor_then": _eff_tutor_then,
    "conditional": _eff_conditional,
    "each_shuffle_chars_from_discard": _eff_each_shuffle_chars_from_discard,
    "support_with_willpower": _eff_support_with_willpower,
    "ready_item": _eff_ready_item,
    "scry_player": _eff_scry_player,
    "discard_to_inkwell_each": _eff_discard_to_inkwell_each,
    "each_ink_two_chars": _eff_each_ink_two_chars,
    "look2_top_bottom": _eff_look2_top_bottom,
    "scry_to_discard": _eff_scry_to_discard,
    "casa_heal": _eff_casa_heal,
    "hand_reset_banish_item": _eff_hand_reset_banish_item,
})


# ---------------------------------------------------------------------
# Set 11 support.
# ---------------------------------------------------------------------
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


def dispatch_any_item_banished(g, it):
    """'During your turn, whenever an item is banished' watchers on the
    active player's characters (Darkwing Duck - Darkwarrior)."""
    p = g.active
    for src in list(g.my_chars(p)):
        ents = entries_for(src.card.name, "on_any_item_banished")
        if ents:
            _run(g, p, {"card": src.card, "char": src, "source": src}, ents)


def _cond_no_challenge_this_turn(g, p, ctx, cond):
    return ("challenged", p) not in g.turn_flags


def _cond_challenged_this_turn(g, p, ctx, cond):
    return ("challenged", p) in g.turn_flags


def _cond_hand_size_at_least2(g, p, ctx, cond):
    return len(g.players[p].hand) >= cond.get("count", 1)


def _cond_discard_left_this_turn(g, p, ctx, cond):
    """A card left a player's discard this turn (either player's)."""
    return any(pl.discard_left for pl in g.players)


def _cond_loc_had_exerted_here(g, p, ctx, cond):
    loc = ctx.get("loc") or ctx.get("source")
    return bool(getattr(loc, "had_exerted_here", False))


def _cond_has_boost_target(g, p, ctx, cond):
    me = ctx.get("source")
    return any(abilities.boost_cost(o.card) is not None
               and getattr(o, "uid", None) != getattr(me, "uid", None)
               for o in list(g.my_chars(p)) + list(g.my_locs(p)))


def _cond_opposing_exerted_present(g, p, ctx, cond):
    return any(c.exerted and not abilities.has_ward(g, c) for c in g.opp_chars(p))


def _cond_opposing_bodyguard_or_item(g, p, ctx, cond):
    return any(g.has_bodyguard(c) and not abilities.has_ward(g, c)
               for c in g.opp_chars(p)) or any(
        not item_has_ward(g, i) for i in g.opp_items(p))


def _cond_opponent_has_item(g, p, ctx, cond):
    return any(not item_has_ward(g, i) for i in g.opp_items(p))


_CONDITIONS.update({
    "opponent_has_item": _cond_opponent_has_item,
    "no_challenge_this_turn": _cond_no_challenge_this_turn,
    "challenged_this_turn": _cond_challenged_this_turn,
    "discard_left_this_turn": _cond_discard_left_this_turn,
    "loc_had_exerted_here": _cond_loc_had_exerted_here,
    "has_boost_target": _cond_has_boost_target,
    "opposing_exerted_present": _cond_opposing_exerted_present,
    "opposing_bodyguard_or_item": _cond_opposing_bodyguard_or_item,
})


def _eff_heal_then_discount(g, p, ctx, eff):
    """Remove up to N damage from chosen character of yours; you pay 1 less
    for the next character you play this turn per damage removed (Reuben -
    Sandwich Expert LUNCH SPECIAL)."""
    pool = [c for c in g.my_chars(p) if c.damage > 0]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (c.damage, g.eff_lore(c)))
    got = g.remove_damage(tgt, eff.get("amount", 2))
    if got:
        g.discounts.append({"owner": p, "amount": got, "filt": "character"})


def _eff_return_char_maybe_play(g, p, ctx, eff):
    """Return a character card from your discard to your hand; if it's named
    <name>, you may play it for free (Widow Tweed I'VE GOT YOU). Heuristic:
    take the named card when present, else the costliest."""
    pl = g.players[p]
    pool = [c for c in pl.discard if c.is_character]
    if not pool:
        return
    named = [c for c in pool if c.base_name == eff.get("name")]
    pick = max(named or pool, key=lambda c: c.cost)
    pl.discard.remove(pick)
    pl.hand.append(pick)
    if pick.base_name == eff.get("name"):
        g._play_card(p, pick, {}, free=True)


def _eff_protect_chosen(g, p, ctx, eff):
    """Chosen character can't be challenged until the start of your next
    turn (Mother Will Protect You). Heuristic: your best quester."""
    mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = max(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    g.effects.append({"kind": "protected", "target": tgt.uid, "amount": 0,
                      "until": p})


def _eff_compass(g, p, ctx, eff):
    """John Smith's Compass YOUR PATH: reveal the top card; a character with
    cost 3 or less or named Pocahontas goes to hand, else to the bottom."""
    pl = g.players[p]
    if not pl.deck:
        return
    c = pl.deck.pop()
    if c.is_character and (c.cost <= 3 or c.base_name == "Pocahontas"):
        pl.hand.append(c)
    else:
        pl.deck.insert(0, c)


def _eff_morgana(g, p, ctx, eff):
    """Choose an opposing character and move 1 damage from each other
    character to them (Morgana Macawber - Reformed Spellcaster). Heuristic:
    the opposing character that the gathered damage banishes, else the
    best one."""
    damaged = [c for c in g.chars.values() if c.damage > 0]
    if not damaged:
        return
    def total_for(t):
        return sum(1 for c in damaged if c.uid != t.uid)
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.damage + total_for(c) >= g.eff_willpower(c),
                             g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    for c in list(damaged):
        if c.uid != tgt.uid and c.uid in g.chars and tgt.uid in g.chars:
            g.move_damage(c, tgt, 1)


def _eff_lore_from_discard_bottom(g, p, ctx, eff):
    """Gain lore equal to the Lore of a character card in your discard, then
    put that card on the bottom of your deck (Anna - Soothing Sister WARM
    HEART). Heuristic: the highest-Lore card."""
    pl = g.players[p]
    pool = [c for c in pl.discard if c.is_character and (c.lore or 0) > 0]
    if not pool:
        return
    c = max(pool, key=lambda c: c.lore)
    pl.discard.remove(c)
    pl.deck.insert(0, c)
    g.gain_lore(p, c.lore, "WARM HEART")


def _eff_ready_limit(g, p, ctx, eff):
    """Each opponent can't ready more than N of their characters at the
    start of their next turn (Marshmallow - Cranky Climber ICY BLAST)."""
    for q in g.opponents(p):
        g.effects.append({"kind": "ready_limit", "target": None,
                          "amount": eff.get("amount", 1), "victim": q,
                          "until": None})


def _eff_snowman(g, p, ctx, eff):
    """Chosen opponent chooses YES! (you gain 3 lore) or NO! (they put a
    character of theirs on the bottom of their deck) -- Do You Want to Build
    A Snowman? Their heuristic: NO! when 3 lore would win you the game or
    they have a cheap, low-lore character to spare; otherwise YES!."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    theirs = list(g.my_chars(opp))
    worst = min(theirs, key=lambda c: (g.eff_lore(c), c.card.cost)) if theirs else None
    lethal = g.players[p].lore + 3 >= g.lore_to_win
    if worst is not None and (lethal or (g.eff_lore(worst) <= 1
                                         and worst.card.cost <= 3)):
        g.chars.pop(worst.uid, None)
        g.players[opp].deck.insert(0, worst.card)
        g.players[opp].discard.extend(list(worst.under) + list(worst.boosted))
        g.emit(f"schema: P{opp} says NO! and bottoms {worst.card.base_name}")
    else:
        g.gain_lore(p, 3, "Build A Snowman: YES!")


def _eff_colors_of_the_wind(g, p, ctx, eff):
    """Each player reveals the top card of their deck; draw a card for each
    different ink type revealed (Colors of the Wind)."""
    inks = set()
    for q in g.seat_order(p):
        if g.players[q].deck:
            inks |= set(g.players[q].deck[-1].ink_types)
    g.draw(p, len(inks))


def _eff_evasive_best_until(g, p, ctx, eff):
    """Chosen character of yours gains Evasive until the start of your next
    turn (Mother's Necklace). Your best quester."""
    mine = [c for c in g.my_chars(p) if not g.has_evasive(c)]
    if not mine:
        return
    tgt = max(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    g.effects.append({"kind": "evasive", "target": tgt.uid, "amount": 0,
                      "until": p})


def _eff_mystical_summon(g, p, ctx, eff):
    """Play a character with cost N or less for free; it gains Rush; banish
    it at the end of your turn (Mystical Inkcaster SPECIAL SUMMONS).
    Heuristic: the costliest one in hand."""
    pl = g.players[p]
    pool = [c for c in pl.hand if c.is_character and c.cost <= eff.get("max_cost", 5)]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    g._play_card(p, c, {}, free=True)
    obj = next((x for x in g.my_chars(p) if x.card is c), None)
    if obj is not None:
        g.effects.append({"kind": "rush", "target": obj.uid, "amount": 0, "until": "eot"})
        g.effects.append({"kind": "banish_at_eot", "target": obj.uid,
                          "amount": 0, "until": "eot"})


def _eff_return_loc_card(g, p, ctx, eff):
    """Return this banished location's card from your discard to your hand
    (The Frozen Vine PERSISTENT PROBLEM)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card in pl.discard:
        pl.discard.remove(card)
        pl.hand.append(card)


def _eff_roo_hop(g, p, ctx, eff):
    """Put this character facedown under one of your characters or locations
    with Boost (Roo - Little Helper HOPPING IN). Heuristic: a character with
    an under-count payoff first, else any."""
    me = ctx.get("source")
    if me is None or me.uid not in g.chars:
        return
    cands = [o for o in list(g.my_chars(p)) + list(g.my_locs(p))
             if o.uid != me.uid and abilities.boost_cost(o.card) is not None]
    if not cands:
        return
    tgt = max(cands, key=lambda o: (_cards_under(o), o.card.cost))
    g.chars.pop(me.uid, None)
    _under_pile(tgt).append(me.card)
    g.emit(f"schema: {me.card.base_name} hops under {tgt.card.base_name}")
    dispatch_card_under(g, p, tgt, False)


def _eff_discard_to_inkwell(g, p, ctx, eff):
    """Put a card from your discard into your inkwell facedown and exerted
    (Jiminy Cricket - Ghost of Christmas Past). Heuristic: the cheapest."""
    pl = g.players[p]
    if not pl.discard:
        return
    c = min(pl.discard, key=lambda c: c.cost)
    pl.discard.remove(c)
    _ink_facedown(g, p, c)


def _eff_heal_each_own(g, p, ctx, eff):
    """Remove up to N damage from each of your characters (Piglet - Cocoa
    Maker SPECIAL RECIPE)."""
    for c in list(g.my_chars(p)):
        if c.damage:
            g.remove_damage(c, eff.get("amount", 2))


def _eff_darkwing_gadgeteer(g, p, ctx, eff):
    """Put an item card from your discard on the bottom of your deck; if you
    do, you may play an item with cost 5 or less from your discard for free
    (Darkwing Duck - Dashing Gadgeteer). Heuristic: bottom the cheapest,
    play the best of the rest."""
    pl = g.players[p]
    items = [c for c in pl.discard if c.is_item]
    if len(items) < 2:
        return
    bottom = min(items, key=lambda c: c.cost)
    pl.discard.remove(bottom)
    pl.deck.insert(0, bottom)
    rest = [c for c in pl.discard if c.is_item and c.cost <= eff.get("max_cost", 5)]
    if rest:
        c = max(rest, key=lambda c: c.cost)
        pl.discard.remove(c)
        g._play_card(p, c, {}, free=True)


def _eff_top_under_self(g, p, ctx, eff):
    """Put the top card of your deck facedown under this character (Morty
    Fieldmouse HOLIDAY SPIRIT)."""
    me = ctx.get("source")
    pl = g.players[p]
    if me is None or not _obj_is_char(me) or not pl.deck:
        return
    _under_pile(me).append(pl.deck.pop())
    dispatch_card_under(g, p, me, False)


def _eff_under_to_inkwell(g, p, ctx, eff):
    """Put any number of cards from under your characters and locations into
    your inkwell (Visiting Christmas Past). Heuristic: all of them, except
    from permanents whose own ability scales with what is under them."""
    n = 0
    for o in list(g.my_chars(p)) + list(g.my_locs(p)):
        scales = any(e.get("effect", {}).get("per") == "cards_under"
                     for e in entries_for(o.card.name, "static"))
        if scales:
            continue
        pile = _under_pile(o)
        while pile:
            _ink_facedown(g, p, pile.pop())
            n += 1
    g.emit(f"schema: inks {n} card(s) from under your permanents")


def _eff_wipe_out(g, p, ctx, eff):
    """Put chosen character with Bodyguard or item into their player's
    inkwell (Wipe Out!). Heuristic: the opponent's costliest such target."""
    cands = [(c, "char") for c in g.opp_chars(p)
             if g.has_bodyguard(c) and not abilities.has_ward(g, c)] + \
            [(i, "item") for i in g.opp_items(p) if not item_has_ward(g, i)]
    if not cands:
        return
    obj, kind = max(cands, key=lambda t: t[0].card.cost)
    if kind == "char":
        g.chars.pop(obj.uid, None)
        g.players[obj.owner].discard.extend(list(obj.under) + list(obj.boosted))
    else:
        g.items[obj.owner].remove(obj)
    _ink_facedown(g, obj.owner, obj.card)


def _eff_contain(g, p, ctx, eff):
    """Containment Unit GOT YOU NOW: choose a character; they can't challenge
    or quest while this item is in play. Heuristic: the opponent's best."""
    src = ctx.get("source")
    tgt = abilities._best_opp_char(g, p)
    if tgt is None or src is None:
        return
    g.effects.append({"kind": "contained", "target": tgt.uid, "amount": 0,
                      "source_uid": src.uid, "until": None})


def _eff_discard_or_banish_self_item(g, p, ctx, eff):
    """Containment Unit POWER SUPPLY: choose and discard a card or banish
    this item. Heuristic: discard while the lock holds something and you
    have 2+ cards; otherwise let the item go."""
    src = ctx.get("source")
    pl = g.players[p]
    holding = any(e["kind"] == "contained" and e.get("source_uid") == getattr(src, "uid", None)
                  and e["target"] in g.chars for e in g.effects)
    if holding and len(pl.hand) >= 2:
        c = abilities._worst_hand_card(g, p)
        pl.hand.remove(c)
        g.discard_card(p, c)
    elif src is not None and src in g.items[p]:
        g.banish_item(src)


def _eff_lets_get_dangerous(g, p, ctx, eff):
    """Each player shuffles, reveals the top card; a revealed character may
    be played for free (always), otherwise it goes to the bottom
    (Let's Get Dangerous)."""
    for q in g.seat_order(p):
        pl = g.players[q]
        g.rng.shuffle(pl.deck)
        if not pl.deck:
            continue
        c = pl.deck.pop()
        if c.is_character:
            g._play_card(q, c, {}, free=True)
        else:
            pl.deck.insert(0, c)


def _eff_ready_here_locked(g, p, ctx, eff):
    """Ready a character of yours at this location; it can't quest for the
    rest of this turn (Darkwing Tower EVIL VANQUISHED)."""
    loc = ctx.get("source")
    pool = [c for c in g.my_chars(p) if c.exerted
            and loc is not None and c.location == loc.uid]
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    tgt.exerted = False
    g.turn_flags.add(("no_quest", tgt.uid))


def _eff_bambi(g, p, ctx, eff):
    """Reveal a number of cards from the top equal to the cards under this
    character; characters go to hand, the rest to the bottom (Bambi -
    Ethereal Fawn COME SEE!)."""
    me = ctx.get("source") or ctx.get("char")
    n = _cards_under(me) if me is not None else 0
    if n:
        _eff_reveal_top_take_type(g, p, ctx, {"count": n,
                                              "filter": {"card_type": "character"}})


_EFFECTS.update({
    "heal_then_discount": _eff_heal_then_discount,
    "return_char_maybe_play": _eff_return_char_maybe_play,
    "protect_chosen": _eff_protect_chosen,
    "compass": _eff_compass,
    "morgana": _eff_morgana,
    "lore_from_discard_bottom": _eff_lore_from_discard_bottom,
    "ready_limit": _eff_ready_limit,
    "snowman": _eff_snowman,
    "colors_of_the_wind": _eff_colors_of_the_wind,
    "evasive_best_until": _eff_evasive_best_until,
    "mystical_summon": _eff_mystical_summon,
    "return_loc_card": _eff_return_loc_card,
    "roo_hop": _eff_roo_hop,
    "discard_to_inkwell": _eff_discard_to_inkwell,
    "heal_each_own": _eff_heal_each_own,
    "darkwing_gadgeteer": _eff_darkwing_gadgeteer,
    "top_under_self": _eff_top_under_self,
    "under_to_inkwell": _eff_under_to_inkwell,
    "wipe_out": _eff_wipe_out,
    "contain": _eff_contain,
    "discard_or_banish_self_item": _eff_discard_or_banish_self_item,
    "lets_get_dangerous": _eff_lets_get_dangerous,
    "ready_here_locked": _eff_ready_here_locked,
    "bambi": _eff_bambi,
})


# ---------------------------------------------------------------------
# Set 10 support.
# ---------------------------------------------------------------------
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


def opponent_forces_exerted_ink(g, p):
    """Is a card p puts into their inkwell forced to enter exerted (an
    opposing, exerted Daisy Duck - Paranormal Investigator)?"""
    for c in g.opp_chars(p):
        if c.exerted and any(e.get("effect", {}).get("type") == "opp_ink_enters_exerted"
                             for e in entries_for(c.card.name, "static")):
            return True
    return False


def _granted_here_entries(loc):
    return [e for e in entries_for(loc.card.name, "static")
            if e.get("effect", {}).get("type") == "grant_activated_here"]


def granted_here_usable(g, p, ch, loc):
    """Can this character use the activated ability its location grants
    ("[Exert] - Draw a card", The Great Illuminary)?"""
    ents = _granted_here_entries(loc)
    if not ents:
        return False
    if ents[0]["effect"].get("filter") \
            and not _char_matches(g, ch, ents[0]["effect"]["filter"]):
        return False                       # Bad-Anon: Villain characters
    cost = ents[0]["effect"].get("cost") or {}
    if cost.get("exert") and (ch.exerted or not g.is_dry(ch)):
        return False
    return g.players[p].ink_ready >= cost.get("ink", 0)


def dispatch_granted_here(g, p, ch, loc):
    ents = _granted_here_entries(loc)
    if not ents or not granted_here_usable(g, p, ch, loc):
        return
    eff = ents[0]["effect"]
    cost = eff.get("cost") or {}
    if cost.get("exert"):
        ch.exerted = True
    if cost.get("ink"):
        g.pay_ink(p, cost["ink"])
    apply_effect(g, p, {"card": ch.card, "char": ch, "source": ch}, eff["effect"])


def _any_card_under(g, p):
    return any(_cards_under(o) for o in list(g.my_chars(p)) + list(g.my_locs(p)))


def _cond_any_card_under(g, p, ctx, cond):
    """You have a character or location in play with a card under them."""
    return _any_card_under(g, p)


def _cond_played_char_min_cost(g, p, ctx, cond):
    return any(isinstance(f, tuple) and len(f) == 3 and f[0] == "played_char_cost"
               and f[1] == p and f[2] >= cond.get("min", 5) for f in g.turn_flags)


def _cond_ctx_banished_in_challenge(g, p, ctx, cond):
    return ctx.get("cause") == "challenge"


def _cond_you_have_location(g, p, ctx, cond):
    return bool(list(g.my_locs(p)))


def _cond_opposing_matching_present(g, p, ctx, cond):
    return any(_char_matches(g, c, cond.get("filter"))
               and not abilities.has_ward(g, c) for c in g.opp_chars(p))


_CONDITIONS.update({
    "you_have_location": _cond_you_have_location,
    "opposing_matching_present": _cond_opposing_matching_present,
    "any_card_under": _cond_any_card_under,
    "played_char_min_cost": _cond_played_char_min_cost,
    "ctx_banished_in_challenge": _cond_ctx_banished_in_challenge,
})


def _eff_lore_to_char_with_under(g, p, ctx, eff):
    """Chosen character with a card under them gets +N Lore this turn
    (Scrooge McDuck - On the Right Track). Heuristic: one that can still
    quest."""
    pool = [c for c in g.my_chars(p) if _cards_under(c)]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (not c.exerted and g.is_dry(c), g.eff_lore(c)))
    g.effects.append({"kind": "lore", "target": tgt.uid,
                      "amount": eff.get("amount", 1), "until": "eot"})


def _eff_top_under_played(g, p, ctx, eff):
    """Put the top card of your deck facedown under the character or
    location just played (Scrooge McDuck - Cavern Prospector)."""
    obj = ctx.get("played_obj") or ctx.get("char")
    pl = g.players[p]
    if obj is None or not pl.deck:
        return
    _under_pile(obj).append(pl.deck.pop())
    dispatch_card_under(g, p, obj, False)


def _eff_reveal_play_exerted(g, p, ctx, eff):
    """Reveal the top card; if it's a character you may play it for free
    and it enters play exerted; otherwise bottom it (Simba - King in the
    Making TIMELY ALLIANCE)."""
    pl = g.players[p]
    if not pl.deck:
        return
    c = pl.deck.pop()
    if c.is_character:
        g._play_card(p, c, {"exerted": True}, free=True)
    else:
        pl.deck.insert(0, c)


def _eff_banish_then_opp_reveal(g, p, ctx, eff):
    """You may banish chosen opposing character; if you do, their player may
    reveal the top card and play it free if it's a character or item, else
    bottom it (Fairy Godmother - Magical Benefactor). Heuristic: banish
    their best character; they always take the replacement."""
    tgt = abilities._best_opp_char(g, p)
    if tgt is None:
        return
    q = tgt.owner
    g.banish_char(tgt, cause="effect")
    pl = g.players[q]
    if pl.deck:
        c = pl.deck.pop()
        if c.is_character or c.is_item:
            g._play_card(q, c, {}, free=True)
        else:
            pl.deck.insert(0, c)


def _eff_song_to_top(g, p, ctx, eff):
    """Put a song card from your discard on the top of your deck (Gazelle).
    Heuristic: the most expensive."""
    pl = g.players[p]
    pool = [c for c in pl.discard if getattr(c, "is_song", False)]
    if pool:
        c = max(pool, key=lambda c: c.cost)
        pl.discard.remove(c)
        pl.deck.append(c)


def _eff_most_cards_discard(g, p, ctx, eff):
    """The player(s) with the most cards in hand choose and discard N
    (Search for Clues)."""
    top = max(len(g.players[q].hand) for q in range(g.n))
    if top == 0:
        return
    for q in g.seat_order(p):
        if len(g.players[q].hand) == top:
            for _ in range(eff.get("count", 2)):
                if not g.players[q].hand:
                    break
                c = abilities._worst_hand_card(g, q)
                g.players[q].hand.remove(c)
                g.discard_card(q, c)


def _eff_return_banished_then_discard(g, p, ctx, eff):
    """You may return that banished card to your hand, then choose and
    discard a card (The Horned King - Wicked Ruler ARISE!). Heuristic: when
    the banished card costs more than your worst card in hand."""
    ch = ctx.get("char")
    pl = g.players[p]
    if ch is None or ch.card not in pl.discard:
        return
    worst = abilities._worst_hand_card(g, p) if pl.hand else None
    if worst is not None and worst.cost >= ch.card.cost:
        return
    pl.discard.remove(ch.card)
    pl.hand.append(ch.card)
    if pl.hand:
        c = abilities._worst_hand_card(g, p)
        pl.hand.remove(c)
        g.discard_card(p, c)


def _eff_opp_exerts_one(g, p, ctx, eff):
    """Each opponent chooses and exerts one of their ready characters
    (Gwythaint, Swooping Strike). They choose their least valuable one."""
    pool = [c for c in g.opp_chars(p) if not c.exerted]
    if pool:
        g.exert(min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c))))


def _eff_shuffle_from_discard(g, p, ctx, eff):
    """Shuffle a card from chosen player's discard into their deck (Magica
    De Spell - Shadowy and Sinister). Heuristic: the opponent's best
    recursion target."""
    opp = g.players[g.target_opponent(p)]
    if not opp.discard:
        return
    c = max(opp.discard, key=lambda c: (c.is_character, c.cost))
    opp.discard.remove(c)
    opp.deck.append(c)
    g.rng.shuffle(opp.deck)


def _eff_cant_hold_back(g, p, ctx, eff):
    """Exert chosen opposing character and move all damage from all other
    characters to it (Can't Hold It Back Anymore). Heuristic: the one the
    gathered damage banishes, else the best."""
    total = sum(c.damage for c in g.chars.values())

    def gathered(t):
        return total - t.damage
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.damage + gathered(c) >= g.eff_willpower(c),
                             g.eff_lore(c)))
    if tgt is None:
        return
    g.exert(tgt)
    for c in list(g.chars.values()):
        if c.uid != tgt.uid and c.damage and tgt.uid in g.chars:
            g.move_damage(c, tgt, c.damage)


def _eff_exert_no_ready(g, p, ctx, eff):
    """Exert chosen character (filtered); it can't ready at the start of
    their next turn (Fragile as a Flower)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.exert(tgt)
    g.effects.append({"kind": "no_ready", "target": tgt.uid, "amount": 0,
                      "until": None})


def _eff_item_from_discard_by_detective(g, p, ctx, eff):
    """If you have a Detective, return an item card from your discard to
    your hand; otherwise put it on the top of your deck (Pluto - Clever
    Cluefinder)."""
    pl = g.players[p]
    pool = [c for c in pl.discard if c.is_item]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    pl.discard.remove(c)
    if any(has_classification(g, x, "Detective") for x in g.my_chars(p)):
        pl.hand.append(c)
    else:
        pl.deck.append(c)


def _eff_look4_one_top(g, p, ctx, eff):
    """Look at the top N; one on top, the rest on the bottom (Hen Wen's
    Visions). Best on top."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    if not n:
        return
    looked = [pl.deck.pop() for _ in range(n)]
    best = max(looked, key=lambda c: (c.cost <= pl.ink_total + 1, _card_value(g, p, c)))
    for c in looked:
        if c is not best:
            pl.deck.insert(0, c)
    pl.deck.append(best)


def _eff_look_take_each(g, p, ctx, eff):
    """Look at the top N; take up to one card for each listed filter; the
    rest to the bottom (Might Solve a Mystery: a character and an item)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    for filt in eff.get("filters") or []:
        hits = [c for c in looked if _card_matches(c, filt)]
        if hits:
            c = max(hits, key=lambda c: c.cost)
            looked.remove(c)
            pl.hand.append(c)
    for c in looked:
        pl.deck.insert(0, c)


def _eff_sudden_scare(g, p, ctx, eff):
    """Put chosen opposing character into their inkwell facedown; that
    player puts the top card of their deck into their inkwell facedown."""
    tgt = abilities._best_opp_char(g, p)
    if tgt is None:
        return
    q = tgt.owner
    g.chars.pop(tgt.uid, None)
    g.players[q].discard.extend(list(tgt.under) + list(tgt.boosted))
    _ink_facedown(g, q, tgt.card)
    if g.players[q].deck:
        _ink_facedown(g, q, g.players[q].deck.pop())


def _eff_badge(g, p, ctx, eff):
    """Chosen character gains Resist +1 and the Detective classification
    until the start of your next turn (Detective's Badge). Heuristic: your
    best quester that isn't a Detective yet, else your best quester."""
    mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = max(mine, key=lambda c: (not has_classification(g, c, "Detective"),
                                   g.eff_lore(c)))
    g.effects.append({"kind": "resist", "target": tgt.uid, "amount": 1, "until": p})
    g.effects.append({"kind": "classification", "target": tgt.uid, "amount": 0,
                      "what": "Detective", "until": p})


def _eff_headless_horseman(g, p, ctx, eff):
    """Each player draws 3, then discards 3 at random; deal 2 damage to a
    chosen opposing character for each action discarded this way."""
    actions = 0
    for q in g.seat_order(p):
        g.draw(q, 3)
        pl = g.players[q]
        for _ in range(min(3, len(pl.hand))):
            c = g.rng.choice(pl.hand)
            pl.hand.remove(c)
            g.discard_card(q, c)
            actions += 1 if c.is_action else 0
    if actions:
        tgt = abilities._best_opp_char(g, p)
        if tgt is not None:
            g.deal_damage(tgt, 2 * actions)


def _eff_games_afoot(g, p, ctx, eff):
    """Move up to 2 of your characters to the same location for free; that
    location gains Resist +2 until the start of your next turn."""
    loc = _best_location(g, p)
    if loc is None:
        return
    movers = sorted([c for c in g.my_chars(p) if c.location != loc.uid],
                    key=lambda c: (c.location is None, g.eff_lore(c)), reverse=True)
    for c in movers[:2]:
        _move_char_to(g, c, loc)
    g.effects.append({"kind": "resist", "target": loc.uid, "amount": 2, "until": p})


_EFFECTS.update({
    "lore_to_char_with_under": _eff_lore_to_char_with_under,
    "top_under_played": _eff_top_under_played,
    "reveal_play_exerted": _eff_reveal_play_exerted,
    "banish_then_opp_reveal": _eff_banish_then_opp_reveal,
    "song_to_top": _eff_song_to_top,
    "most_cards_discard": _eff_most_cards_discard,
    "return_banished_then_discard": _eff_return_banished_then_discard,
    "opp_exerts_one": _eff_opp_exerts_one,
    "shuffle_from_discard": _eff_shuffle_from_discard,
    "cant_hold_back": _eff_cant_hold_back,
    "exert_no_ready": _eff_exert_no_ready,
    "item_from_discard_by_detective": _eff_item_from_discard_by_detective,
    "look4_one_top": _eff_look4_one_top,
    "look_take_each": _eff_look_take_each,
    "sudden_scare": _eff_sudden_scare,
    "badge": _eff_badge,
    "headless_horseman": _eff_headless_horseman,
    "games_afoot": _eff_games_afoot,
})


# ---------------------------------------------------------------------
# Set 9 support.
# ---------------------------------------------------------------------
def item_granted_keyword(g, ch, kw):
    """A keyword granted to this character while a specific item stays in
    play (The Magic Feather NOW YOU CAN FLY!)."""
    for e in g.effects:
        if e["kind"] == "item_keyword" and e["target"] == ch.uid \
                and e.get("keyword") == kw:
            if any(i.uid == e.get("source_uid") for q in range(g.n) for i in g.items[q]):
                return True
    return False


def _cond_opponent_has_exerted(g, p, ctx, cond):
    return any(c.exerted for c in g.opp_chars(p))


def _cond_named_all_in_play(g, p, ctx, cond):
    have = {c.card.base_name for c in g.my_chars(p)}
    return all(n in have for n in cond.get("names") or [])


def _cond_opponent_more_cards(g, p, ctx, cond):
    return g.max_opp(p, "hand_size") > len(g.players[p].hand)


def _cond_char_here(g, p, ctx, cond):
    loc = ctx.get("source")
    return loc is not None and any(c.location == getattr(loc, "uid", None)
                                   for c in g.my_chars(p))


def _cond_hand_has(g, p, ctx, cond):
    return any(_card_matches(c, cond.get("filter")) for c in g.players[p].hand)


_CONDITIONS.update({
    "hand_has": _cond_hand_has,
    "opponent_has_exerted": _cond_opponent_has_exerted,
    "named_all_in_play": _cond_named_all_in_play,
    "opponent_more_cards": _cond_opponent_more_cards,
    "char_here": _cond_char_here,
})


def _eff_name_and_reveal(g, p, ctx, eff):
    """Name a card, then reveal the top card; if it's the named card, put it
    into your hand and gain N lore, else leave it on top (Bruno Madrigal -
    Undetected Uncle). The player names the card with the most copies left
    in their deck -- the best guess with what they know."""
    pl = g.players[p]
    if not pl.deck:
        return
    counts = {}
    for c in pl.deck:
        counts[c.name] = counts.get(c.name, 0) + 1
    named = max(counts, key=lambda n: counts[n])
    if pl.deck[-1].name == named:
        pl.hand.append(pl.deck.pop())
        g.gain_lore(p, eff.get("lore", 3), "YOU JUST HAVE TO SEE IT")
    g.emit(f"schema: names {named}")


def _eff_exert_played_draw(g, p, ctx, eff):
    """You may exert the character just played to draw a card (Stitch - Rock
    Star ADORING FANS). Always: a fresh character can't quest yet."""
    ch = ctx.get("char")
    if ch is None or ch.exerted or ch.uid not in g.chars:
        return
    ch.exerted = True
    g.draw(p, 1)


def _eff_ready_class_no_quest(g, p, ctx, eff):
    """Ready your other exerted characters of a classification; they can't
    quest for the rest of this turn (Moana - Of Motunui)."""
    me = ctx.get("char")
    for c in g.my_chars(p):
        if c.exerted and (me is None or c.uid != me.uid) \
                and has_classification(g, c, eff.get("classification")):
            c.exerted = False
            g.turn_flags.add(("no_quest", c.uid))


def _eff_exert_many_no_ready(g, p, ctx, eff):
    """Exert up to N chosen opposing characters; they can't ready at the
    start of their next turn (Elsa - Spirit of Winter)."""
    for _ in range(eff.get("count", 2)):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: not any(e["kind"] == "no_ready" and e["target"] == c.uid
                                             for e in gg.effects))
        if tgt is None:
            return
        g.exert(tgt)
        g.effects.append({"kind": "no_ready", "target": tgt.uid, "amount": 0,
                          "until": None})


def _eff_voice_stealer(g, p, ctx, eff):
    """Exert chosen opposing ready character, then you may play a song with
    cost <= that character's cost for free (Ursula - Voice Stealer).
    Heuristic: the target that unlocks your best song, else the best one."""
    songs = [c for c in g.players[p].hand if getattr(c, "is_song", False)]

    def best_song(cost):
        ok = [s for s in songs if s.cost <= cost]
        return max(ok, key=lambda s: s.cost) if ok else None
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: not c.exerted,
        key=lambda c: ((best_song(c.card.cost).cost if best_song(c.card.cost) else -1),
                       g.eff_lore(c)))
    if tgt is None:
        return
    g.exert(tgt)
    s = best_song(tgt.card.cost)
    if s is not None:
        g._play_card(p, s, {}, free=True)


def _eff_camilo(g, p, ctx, eff):
    """Camilo Madrigal MANY FORMS: at the start of your turn choose +1 Lore or
    Challenger +2 this turn. Heuristic: Challenger when it lets him banish an
    exerted opposing character and survive; otherwise Lore."""
    me = ctx.get("source")
    if me is None or me.uid not in g.chars:
        return
    s = g.eff_strength(me) + 2
    kill = any(c.exerted and c.damage + max(0, s - g.eff_resist(c)) >= g.eff_willpower(c)
               and me.damage + max(0, g.eff_strength(c) - g.eff_resist(me)) < g.eff_willpower(me)
               for c in g.opp_chars(p))
    if kill:
        g.effects.append({"kind": "challenger", "target": me.uid, "amount": 2, "until": "eot"})
    else:
        g.effects.append({"kind": "lore", "target": me.uid, "amount": 1, "until": "eot"})


def _eff_shuffle_self_draw(g, p, ctx, eff):
    """Shuffle this character into your deck to draw N (Genie - Supportive
    Friend THREE WISHES)."""
    me = ctx.get("char")
    if me is None or me.uid not in g.chars:
        return
    g.chars.pop(me.uid, None)
    pl = g.players[p]
    pl.deck.append(me.card)
    pl.discard.extend(list(me.under) + list(me.boosted))
    g.rng.shuffle(pl.deck)
    g.draw(p, eff.get("amount", 3))


def _eff_exert_and_pump(g, p, ctx, eff):
    """Exert chosen opposing character; chosen character of yours gains
    Challenger +N this turn (Last-Ditch Effort)."""
    tgt = abilities._best_opp_char(g, p, cond=lambda gg, c: not c.exerted)
    if tgt is not None:
        g.exert(tgt)
    pool = [c for c in g.my_chars(p) if not c.exerted and (g.is_dry(c) or g.has_rush(c))]
    if pool:
        me = max(pool, key=lambda c: g.eff_strength(c))
        g.effects.append({"kind": "challenger", "target": me.uid,
                          "amount": eff.get("amount", 2), "until": "eot"})


def _eff_feather(g, p, ctx, eff):
    """Choose a character of yours; while this item is in play it gains
    Evasive (The Magic Feather). Heuristic: your best quester without it."""
    src = ctx.get("source")
    pool = [c for c in g.my_chars(p) if not g.has_evasive(c)] or list(g.my_chars(p))
    if src is None or not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    g.effects.append({"kind": "item_keyword", "keyword": "evasive",
                      "target": tgt.uid, "amount": 0, "source_uid": src.uid,
                      "until": None})


def _eff_item_to_hand(g, p, ctx, eff):
    """Return this item to your hand (The Magic Feather GROUNDED)."""
    src = ctx.get("source")
    if src is not None and src in g.items[p]:
        g.items[p].remove(src)
        g.players[p].hand.append(src.card)


def _eff_reorder_top(g, p, ctx, eff):
    """Look at the top N and put them back in any order (The Queen - Mirror
    Seeker). Castable cards first, costliest first."""
    pl = g.players[p]
    n = min(eff.get("count", 3), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    looked.sort(key=lambda c: (c.cost <= pl.ink_total + 1, c.cost))
    pl.deck.extend(looked)           # best ends on top (end of list)


def _eff_play_char_free(g, p, ctx, eff):
    """Play a character from hand for free (Mickey Mouse - Trumpeter).
    The costliest one."""
    _eff_play_from_hand_free(g, p, ctx, {"filter": {"card_type": "character"}})


def _eff_lilo_alien(g, p, ctx, eff):
    """Chosen Alien character gains Challenger +2 and can challenge ready
    characters this turn (Lilo - Best Explorer Ever GO GET 'EM)."""
    pool = [c for c in g.my_chars(p) if has_classification(g, c, "Alien")
            and not c.exerted]
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    for kw, amt in (("challenger", 2), ("challenge_ready", 0)):
        g.effects.append({"kind": kw, "target": tgt.uid, "amount": amt, "until": "eot"})


def _eff_scar_draw(g, p, ctx, eff):
    """Scar - Finally King STICK WITH ME: you may draw cards equal to the
    Strength of chosen Ally of yours; then discard 2 and banish that Ally.
    Heuristic: only with an Ally of 4+ Strength (net 2+ cards for a body)."""
    allies = [c for c in g.my_chars(p) if has_classification(g, c, "Ally")]
    if not allies:
        return
    a = max(allies, key=lambda c: (g.eff_strength(c), -g.eff_lore(c)))
    n = g.eff_strength(a)
    if n < 4:
        return
    g.draw(p, n)
    pl = g.players[p]
    for _ in range(2):
        if pl.hand:
            c = abilities._worst_hand_card(g, p)
            pl.hand.remove(c)
            g.discard_card(p, c)
    g.banish_char(a, cause="effect")


def _eff_banished_card_to_inkwell(g, p, ctx, eff):
    """Put the banished character's card into its owner's inkwell (Motunui -
    Island Paradise REINCARNATION). Always: free ink."""
    ch = ctx.get("char")
    if ch is None:
        return
    q = ch.owner
    if ch.card in g.players[q].discard:
        g.players[q].discard.remove(ch.card)
        _ink_facedown(g, q, ch.card)


_EFFECTS.update({
    "name_and_reveal": _eff_name_and_reveal,
    "exert_played_draw": _eff_exert_played_draw,
    "ready_class_no_quest": _eff_ready_class_no_quest,
    "exert_many_no_ready": _eff_exert_many_no_ready,
    "voice_stealer": _eff_voice_stealer,
    "camilo": _eff_camilo,
    "shuffle_self_draw": _eff_shuffle_self_draw,
    "exert_and_pump": _eff_exert_and_pump,
    "feather": _eff_feather,
    "item_to_hand": _eff_item_to_hand,
    "reorder_top": _eff_reorder_top,
    "play_char_free": _eff_play_char_free,
    "lilo_alien": _eff_lilo_alien,
    "scar_draw": _eff_scar_draw,
    "banished_card_to_inkwell": _eff_banished_card_to_inkwell,
})


def apply_effect(g, p, ctx, eff):
    if eff.get("type") in ("play_free_if", "play_cost_reduction",
                           "shift_alias", "static_no_ready", "enters_exerted",
                           "static_self_stat",
                           "static_self_lore", "static_self_keyword",
                           "static_location_resist", "static_location_lore",
                           "shift_onto_names", "team_keyword", "team_stat",
                           "location_aura_stat", "enters_with_damage",
                           "static_location_keyword", "free_move_here",
                           "no_quest_or_challenge_unless",
                           "team_strength_floor",
                           "classification_cant_quest",
                           "opposing_items_cant_ready",
                           "no_challenge_damage", "no_damage",
                           "grant_classification", "hand_all_inkable",
                           "colocated_aura_stat", "colocated_aura_keyword",
                           "protect_from_challenge", "must_be_chosen",
                           "challenge_limit",
                           "attached_location_keyword",
                           "move_cost_reduction",
                           "play_free_via_bottom", "opponent_cant_play",
                           "global_lose_rush", "suppress_stone_by_day",
                           "opposing_aura_stat", "location_will_aura",
                           "items_ward_if_count", "opposing_enters_damage",
                           "location_aura_keyword", "protect_here",
                           "play_only_if", "grants_via_other_card",
                           "engine_hook", "shift_any_onto",
                           "shift_onto_discount", "alt_shift_bottom_discard",
                           "play_from_discard_while_exerted",
                           "self_protect_from_challenge", "opp_top_faceup",
                           "no_quest_unless", "locations_protected_from_cost",
                           "may_enter_exerted", "team_no_ready_except",
                           "conditional_shift", "opp_ink_enters_exerted",
                           "grant_activated_here", "team_cost_reduction") \
            or eff.get("type") in legacy.STATIC_TYPES:
        return          # consumed by the static hooks, not dispatched
    fn = _EFFECTS.get(eff.get("type"))
    if fn is None:
        g.emit(f"schema: unknown effect {eff.get('type')} (skipped)")
        return
    fn(g, p, ctx, eff)


# ---------------------------------------------------------------------
# Dispatchers, called from abilities.py trigger hooks
# ---------------------------------------------------------------------
def _once_key(e, ctx):
    src = ctx.get("source") or ctx.get("char")
    return ("once", e.get("once_id") or id(e),
            getattr(src, "uid", None))


def _declined(g, e, ctx):
    """Did the action being applied decline this optional ("you may") entry?
    engine.apply() sets g.declines from the action tuple. Ids are either the
    entry's may_id (play / quest triggers) or may_id@uid (end-of-turn
    triggers, where several copies can each be accepted or declined)."""
    mid = e.get("may_id")
    if mid is None:
        return False
    dec = getattr(g, "declines", None)
    if not dec:
        return False
    if mid in dec:
        return True
    src = ctx.get("source") or ctx.get("char")
    return src is not None and f"{mid}@{getattr(src, 'uid', None)}" in dec


def _run(g, p, ctx, ents):
    # Record whose ability is resolving so damage it deals is attributed to
    # p (Game.deal_damage; the Tinker Bell Coconut).
    stack = g._src_stack
    stack.append(p)
    try:
        _run_inner(g, p, ctx, ents)
    finally:
        stack.pop()


def _run_inner(g, p, ctx, ents):
    for e in ents:
        if "effect" not in e:
            continue  # e.g. {"impl": "python"} marker entries
        if _declined(g, e, ctx):
            g.emit(f"schema: declines optional ability ({e['may_id']})")
            continue
        # "Once during your turn, ..." -- one use per source per turn.
        limit = e.get("uses_per_turn") or (1 if e.get("once_per_turn") else 0)
        if limit:
            key = _once_key(e, ctx)
            used = getattr(g, "use_counts", None)
            if used is None:
                used = g.use_counts = {}
            if used.get(key, 0) >= limit:
                continue
        if not check_condition(g, p, ctx, e.get("condition")):
            continue
        # Optional cost on a triggered ability ("you may pay 2 Ink to ...").
        # Skipped rather than failed when unaffordable, matching "you may".
        cost = e.get("cost")
        if cost:
            pl = g.players[p]
            if pl.ink_ready < cost.get("ink", 0):
                continue
            if cost.get("discard", 0) > len(pl.hand):
                continue
            src = ctx.get("source")
            if cost.get("banish_self") and src is None:
                continue
            if cost.get("ink", 0):
                g.pay_ink(p, cost["ink"])
            for _ in range(cost.get("discard", 0)):
                card = abilities._worst_hand_card(g, p)
                if card is None:
                    break
                pl.hand.remove(card)
                g.discard_card(p, card)
                g.emit(f"schema: discards {card.name} (cost)")
            if cost.get("banish_self"):
                if _obj_is_char(src):
                    g.banish_char(src, cause="effect")
                elif src in g.items[p]:
                    g.banish_item(src)
        if limit:
            key = _once_key(e, ctx)
            g.use_counts[key] = g.use_counts.get(key, 0) + 1
        apply_effect(g, p, ctx, e["effect"])
        if g.winner is not None:
            return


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
            if pf and (obj is None or not legacy._matches(g, obj, pf)):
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
def activated_entries(card_name):
    return entries_for(card_name, "activated")


def _obj_is_char(obj):
    """True only for CharInPlay. LocInPlay also carries .damage, so testing
    for that misidentifies locations as characters; .boosted is unique to
    characters."""
    return hasattr(obj, "boosted")


def _under_pile(obj):
    """The list of facedown cards under a permanent. Characters keep Boost
    cards in .boosted; items and locations use .under."""
    pile = getattr(obj, "boosted", None)
    if pile is None:
        pile = getattr(obj, "under", None)
    return pile


def _cards_under(obj):
    return len(getattr(obj, "boosted", None) or []) \
        + len(getattr(obj, "under", None) or [])


def can_activate(g, p, obj, entry):
    """Is this activated ability legally available right now?

    Also checks the entry condition, so an ability that would resolve to
    nothing is never offered. Without this, Enigmatic Inkcaster would expose
    "exert -> gain 1 lore" before you had played 2 cards and the policy could
    burn the exert for no effect.
    """
    cost = entry.get("cost") or {}
    pl = g.players[p]
    ctx = {"card": obj.card, "char": obj if _obj_is_char(obj) else None,
           "source": obj}
    if not check_condition(g, p, ctx, entry.get("condition")):
        return False
    # dispatch_activated resolves the entry directly rather than through
    # _run, so the per-turn limit has to be enforced here or the ability
    # could be activated repeatedly.
    limit = entry.get("uses_per_turn") or (1 if entry.get("once_per_turn")
                                           else 0)
    if limit:
        used = getattr(g, "use_counts", None) or {}
        if used.get(_once_key(entry, ctx), 0) >= limit:
            return False
    if cost.get("exert", False):
        if getattr(obj, "exerted", False):
            return False
        # characters need to be dry; items and locations do not
        if _obj_is_char(obj) and not g.is_dry(obj):
            return False
    if pl.ink_ready < cost.get("ink", 0):
        return False
    if cost.get("discard", 0) > len(pl.hand):
        return False
    if cost.get("banish_own_item") and not any(i is not obj
                                               for i in g.items[p]):
        return False
    if cost.get("banish_own_char"):
        others = [c for c in g.my_chars(p)
                  if not (_obj_is_char(obj) and c.uid == obj.uid)]
        if not others:
            return False
    if cost.get("self_damage"):
        # paying it must not be lethal, or the ability kills its own source
        if not _obj_is_char(obj):
            return False
        if g.eff_willpower(obj) - obj.damage <= cost["self_damage"]:
            return False
    return True


def _pay_activation_cost(g, p, obj, entry, ctx):
    """Pay the cost. Returns False if it could not be paid."""
    cost = entry.get("cost") or {}
    pl = g.players[p]
    if not can_activate(g, p, obj, entry):
        return False
    if cost.get("exert", False):
        obj.exerted = True
    if cost.get("ink", 0):
        g.pay_ink(p, cost["ink"])
    for _ in range(cost.get("discard", 0)):
        if not pl.hand:
            break
        card = abilities._worst_hand_card(g, p)
        pl.hand.remove(card)
        g.discard_card(p, card)
        g.emit(f"schema: discards {card.name} (cost)")
    if cost.get("banish_own_item"):
        # "Banish one of your other items" (Upgraded Chem Purse): an item
        # with its own banish payoff first, else the cheapest
        others = [i for i in g.items[p] if i is not obj]
        if others:
            it = max(others, key=lambda i: (
                bool(entries_for(i.card.name, "on_banish_item")), -i.card.cost))
            g.emit(f"schema: banishes own {it.card.base_name} (cost)")
            g.banish_item(it)
    if cost.get("banish_own_char"):
        others = [c for c in g.my_chars(p)
                  if not (_obj_is_char(obj) and c.uid == obj.uid)]
        if others:
            # cheapest body; record its cost for cost-relative effects
            victim = min(others, key=lambda c: (g.eff_lore(c), c.card.cost))
            ctx["banished_cost"] = victim.card.cost
            ctx["banished_name"] = victim.card.base_name
            g.emit(f"schema: banishes own {victim.card.base_name} (cost)")
            g.banish_char(victim, cause="effect")
    if cost.get("self_damage"):
        obj.damage += cost["self_damage"]
        g.emit(f"schema: {obj.card.base_name} takes {cost['self_damage']} "
               f"damage (cost)")
    if cost.get("banish_self"):
        if _obj_is_char(obj):
            g.banish_char(obj, cause="effect")
        elif obj in g.items[p]:
            g.banish_item(obj)
    return True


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
        else:
            total += eff.get("amount", 0)
    return total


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
            # the item left play; the grant goes with it
            g.attachments.pop(item_uid, None)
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
        + legacy.static_granted(g, ch, "on_banish")  # Flotsam - Ursula's "Baby"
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
            if qf and not legacy._matches(g, quester, qf):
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


# ---------------------------------------------------------------------
# Static (continuous) abilities: read by derived-stat functions, not
# dispatched at an event. Returns the numeric contribution or 0.
# ---------------------------------------------------------------------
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
            n = legacy.static_count(g, ch, eff["per"], eff)
            total += eff.get("amount", 0) * (n or 0)
        else:
            total += eff.get("amount", 0)
    return total


def strength_floor(g, ch):
    """Does a permanent you control stop this character's Strength being
    reduced below its printed value (Elisa Maza - Transformed Gargoyle)?"""
    for src in list(g.my_chars(ch.owner)) + list(g.items[ch.owner]) \
            + list(g.my_locs(ch.owner)):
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
    for src in g.my_chars(ch.owner):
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
    for src in g.chars.values():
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
    for src in g.chars.values():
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
    watchers = list(g.my_chars(p)) + list(g.items[p]) + [ch]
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
            if bf and not legacy._matches(g, ch, bf):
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
                if bf and not legacy._matches(g, ch, bf):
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
    legacy.dispatch_own_location_banished(g, loc)   # Triton - Young Prince


def cannot_be_challenged(g, defender):
    """Is this character protected from being challenged by a permanent its
    controller has in play (Diablo - Stone Servant VILLAINOUS BOND), or by
    the location it is at (Khan Industries HIGH SECURITY)?"""
    if protected_here(g, defender):
        return True
    # Mother Will Protect You: "can't be challenged until ..."
    if any(e["kind"] == "protected" and e["target"] == defender.uid
           for e in g.effects):
        return True
    # Boo - In Disguise: can't be challenged while you have an exerted Sulley
    for e in entries_for(defender.card.name, "static"):
        if e.get("effect", {}).get("type") == "self_protect_from_challenge" \
                and check_condition(g, defender.owner,
                                    {"card": defender.card, "char": defender},
                                    e.get("condition")):
            return True
    for src in list(g.my_chars(defender.owner)) + list(g.items[defender.owner]):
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
    for src in g.opp_chars(p):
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
        for src in g.my_chars(owner):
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
    for src in list(g.chars.values()):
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


def note_move_discount_used(g, ch):
    used = getattr(g, "use_counts", None)
    if used is None:
        used = g.use_counts = {}
    key = ("move_disc", ch.uid)
    used[key] = used.get(key, 0) + 1


def blocks_opponent_play(g, p, card):
    """Is player p forbidden from playing this card by an opposing static
    (Gizmoduck FAIL-SAFE) or timed effect (Toulouse - Rough and Tumble)?"""
    for e in g.effects:
        if e.get("kind") == "opp_no_actions" and e.get("owner") in g.opponents(p):
            if card.is_action or (card.is_item and e.get("items")):
                return True
    for src in list(g.opp_chars(p)):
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
    for src in list(g.opp_chars(owner)):
        for e in entries_for(src.card.name, "static"):
            if e.get("effect", {}).get("type") == "opposing_items_cant_ready":
                return True
    if any(e.get("kind") == "no_ready" and e.get("target") == item.uid
           for e in g.effects):                     # Heihei - NSTC
        g.effects = [e for e in g.effects
                     if not (e.get("kind") == "no_ready" and e.get("target") == item.uid)]
        return True
    return False


def takes_no_damage(g, ch):
    """Blanket immunity to being dealt damage (Chief Bogo MY JURISDICTION).
    Broader than takes_no_challenge_damage, and checked in deal_damage."""
    if legacy.team_no_damage(g, ch):           # Baloo - Ol' Iron Paws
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
    if cc and cc[0] == ch.uid and any(
            e["kind"] == "no_challenge_damage" and e["target"] == ch.uid
            for e in g.effects):
        return True
    for e in entries_for(ch.card.name, "static"):
        if e.get("effect", {}).get("type") != "no_challenge_damage":
            continue
        if check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                           e.get("condition")):
            return True
    return False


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
            if af and not legacy._matches(g, attacker, af):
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
    for src in list(g.my_chars(ch.owner)) + list(g.my_locs(ch.owner)) \
            + list(g.items[ch.owner]):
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
            if eff.get("filter") and not legacy._matches(g, ch, eff["filter"]):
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
    for src in list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p)):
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


def granted_classifications(g, ch):
    """Classifications this character gains from a permanent you control
    (Chief Bogo DEPUTIZE)."""
    out = set()
    for src in list(g.my_chars(ch.owner)) + list(g.items[ch.owner]) \
            + list(g.my_locs(ch.owner)):
        if getattr(src, "uid", None) == ch.uid:
            continue
        for e in entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") != "grant_classification":
                continue
            if check_condition(g, src.owner,
                               {"card": src.card,
                                "char": src if _obj_is_char(src) else None},
                               e.get("condition")):
                out.add(eff.get("name"))
    return out


def has_classification(g, ch, name):
    """Printed or granted. Conditions that read classifications should use
    this rather than card.classifications directly."""
    return name in ch.card.classifications \
        or name in granted_classifications(g, ch)


def team_static_stat(g, ch, stat):
    """A stat bonus granted to your OTHER characters (Genie - Of the Lamp)."""
    total = 0
    # items count as sources too (Speaker Stack PUMP IT UP)
    for src in list(g.my_chars(ch.owner)) + list(g.items[ch.owner]):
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
            if eff.get("filter") and not legacy._matches(g, ch, eff["filter"]):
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


def static_self_keyword_amount(g, ch, kw):
    """Summed value of a numeric keyword granted by this character's own
    statics (Stitch gains Challenger +3 while a Lilo is in play), or None."""
    total = None
    for e in entries_for(ch.card.name, "static"):
        eff = e.get("effect", {})
        if eff.get("type") != "static_self_keyword":
            continue
        if eff.get("keyword", "").lower() != kw.lower():
            continue
        if check_condition(g, ch.owner, {"card": ch.card, "char": ch},
                           e.get("condition")):
            total = (total or 0) + eff.get("amount", 0)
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
    for c in list(g.my_chars(owner)) + list(g.items[owner]):   # + Vault Door
        for e in entries_for(c.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == "static_location_resist":
                total += eff.get("amount", 0)
    return total


from . import abilities  # noqa: E402
from . import legacy  # noqa: E402,F401  (registers Sets 1-8 effects)
