"""The runtime core every effect, condition, trigger and static ability uses.

- check_condition(g, p, ctx, cond) and apply_effect(g, p, ctx, eff) look the
  type up in the tables (tables.py) and run it.
- _run(...) runs a card's triggered entries: once-per-turn keys, "you may"
  declines, conditions, then the effect.
- Matching: _card_matches / _char_matches (schema filters), _matches /
  extra_matches (the Sets 1-8 filter keys), has_classification,
  _resolve_target, _opp_players.
- Small board helpers: _obj_is_char, _src, _live, has_singer.
"""
from .tables import _CONDITIONS, _EFFECTS, STATIC_TYPES
from .entries import entries_for
from ..checkmode import ENABLED as _CHECK, CheckFailure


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


def check_condition(g, p, ctx, cond):
    if not cond:
        return True
    fn = _CONDITIONS.get(cond.get("type"))
    if fn is None:
        g.emit(f"schema: unknown condition {cond.get('type')} (skipped)")
        return False
    return fn(g, p, ctx, cond)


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
    return extra_matches(g, ch, filt)


def has_singer(g, ch):
    """Does this character have Singer right now (printed, conditional, or
    granted)?"""
    if ch.card.kw("Singer") is not None:
        return True
    if static_self_keyword_amount(g, ch, "singer"):
        return True
    return (any(e["kind"] == "sing_bonus" and e["target"] == ch.uid
               for e in g.effects) if g.effects else False)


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
            or eff.get("type") in STATIC_TYPES:
        return          # consumed by the static hooks, not dispatched
    fn = _EFFECTS.get(eff.get("type"))
    if fn is None:
        g.emit(f"schema: unknown effect {eff.get('type')} (skipped)")
        return
    fn(g, p, ctx, eff)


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


def _obj_is_char(obj):
    """True only for CharInPlay. LocInPlay also carries .damage, so testing
    for that misidentifies locations as characters; .boosted is unique to
    characters."""
    return hasattr(obj, "boosted")


def granted_classifications(g, ch):
    """Classifications this character gains from a permanent you control
    (Chief Bogo DEPUTIZE)."""
    out = set()
    for src in list(static_holders(g).chars[ch.owner]) \
            + list(static_holders(g).items[ch.owner]) \
            + list(static_holders(g).locs[ch.owner]):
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


def _src(ctx):
    return ctx.get("source") or ctx.get("char")


def cards_under(obj):
    """How many cards are under a permanent (Boost, abilities, Shift)."""
    return len(getattr(obj, "boosted", None) or ()) \
        + len(getattr(obj, "under", None) or ())


def discard_from_under(g, obj):
    """"Put a card from under this character into your discard" (Heihei -
    Giant Rooster and the Set 15 Giants). Facedown Boost / ability cards go
    first, then the oldest card it was shifted onto. Returns the card."""
    if getattr(obj, "boosted", None):
        card = obj.boosted.pop()
    elif getattr(obj, "under", None):
        card = obj.under.pop(0)
    else:
        return None
    g.players[obj.owner].discard.append(card)
    g.turn_discards[obj.owner] = g.turn_discards.get(obj.owner, 0) + 1
    g.emit(f"{obj.card.base_name}: {card.name} goes from under to discard")
    return card


def _live(g, src, e):
    return check_condition(g, src.owner,
                             {"card": src.card,
                              "char": src if _obj_is_char(src) else None,
                              "source": src},
                             e.get("condition"))


def _matches(g, c, filt):
    """Character filter: schema._char_matches plus the keys below (which
    _char_matches also accepts, via extra_matches)."""
    return _char_matches(g, c, filt)


_EXTRA_SET = frozenset(("exerted", "ready", "keyword", "classification_any",
                        "shifted", "challenged_this_turn", "undamaged",
                        "at_location", "no_keyword", "has_under", "challenging",
                        "not_frozen"))


EXTRA_KEYS = ("exerted", "ready", "keyword", "classification_any", "shifted",
              "challenged_this_turn", "undamaged", "granted_classification")


def extra_matches(g, c, filt):
    """The filter keys Sets 1-8 cards added to _char_matches."""
    if not _EXTRA_SET.intersection(filt):
        return True
    if filt.get("exerted") and not c.exerted:
        return False
    if filt.get("ready") and c.exerted:
        return False
    if filt.get("keyword") and not _has_kw(g, c, filt["keyword"]):
        return False
    if filt.get("classification_any") and not any(
            has_classification(g, c, x) for x in filt["classification_any"]):
        return False
    if filt.get("shifted") and not c.under:
        return False
    if filt.get("challenged_this_turn") \
            and ("was_challenged", c.uid) not in g.turn_flags:
        return False
    if filt.get("undamaged") and c.damage > 0:
        return False
    if filt.get("at_location") and c.location is None:
        return False
    if filt.get("no_keyword") and _has_kw(g, c, filt["no_keyword"]):
        return False
    if filt.get("has_under") and not (c.under or c.boosted):
        return False
    # Already exerted and unable to ready: freezing it again does nothing
    if filt.get("not_frozen") and c.exerted and any(
            e["kind"] == "no_ready" and e["target"] == c.uid for e in g.effects):
        return False
    if filt.get("challenging"):
        cc = getattr(g, "challenge_ctx", None)
        if not cc or cc[0] != c.uid:
            return False
    return True


def _has_kw(g, c, kw):
    kw = kw.lower()
    fn = {"evasive": A.has_evasive, "ward": A.has_ward,
          "rush": A.has_rush, "bodyguard": A.has_bodyguard,
          "reckless": A.has_reckless, "support": A.has_support,
          "alert": A.has_alert}.get(kw)
    if fn is not None:
        return bool(fn(g, c))
    if kw == "singer":
        return has_singer(g, c)
    if kw == "challenger":
        return A.challenger_bonus(g, c) > 0
    if kw == "resist":
        return A.resist(g, c) > 0
    return c.card.kw(kw.capitalize()) is not None



# ---------------------------------------------------------------------
# Static-ability holders: the permanents that have any "static" entries,
# cached per board. Scans of static abilities iterate these instead of the
# whole board, so cards without static abilities cost nothing.
# ---------------------------------------------------------------------
class _StaticHolders:
    """Permanents with static entries, in board order (the same order as
    g.my_chars / g.my_locs / g.items, filtered)."""
    __slots__ = ("key", "all_chars", "chars", "locs", "items", "opp")

    def uids(self):
        return ([c.uid for c in self.all_chars],
                [[c.uid for c in x] for x in self.chars],
                [[lo.uid for lo in x] for x in self.locs],
                [[i.uid for i in x] for x in self.items])


def _build_static_holders(g, key):
    h = _StaticHolders()
    h.key = key
    n = g.n
    h.all_chars = [c for c in g.chars.values() if entries_for(c.card.name, "static")]
    h.chars = [[] for _ in range(n)]
    for c in h.all_chars:
        h.chars[c.owner].append(c)
    h.locs = [[] for _ in range(n)]
    for lo in g.locs.values():
        if entries_for(lo.card.name, "static"):
            h.locs[lo.owner].append(lo)
    h.items = [[i for i in g.items[q] if entries_for(i.card.name, "static")]
               for q in range(n)]
    h.opp = {}
    return h


def static_holders(g):
    """The permanents with static abilities, rebuilt only when the board
    changes (the game's shared board version; see state._BoardVersion
    and Game.set_card). With LORCANA_CHECK_CACHE=1 every call
    also rebuilds from scratch and checks the cache against it."""
    key = g._board_v.n
    h = g._static_cache
    if h is None or h.key != key:
        h = _build_static_holders(g, key)
        g._static_cache = h
    elif _CHECK:
        fresh = _build_static_holders(g, key)
        if fresh.uids() != h.uids():
            raise CheckFailure("static_holders cache is stale: the board "
                               "changed without a version bump")
    return h


def static_opp_chars(g, p):
    """Opposing characters with static abilities, in g.opp_chars(p) order."""
    h = static_holders(g)
    if g.n == 2:
        return h.chars[1 - p]
    key = ("c", p)
    if key not in h.opp:
        h.opp[key] = [c for q in g.opponents(p) for c in h.chars[q]]
    return h.opp[key]


def static_opp_locs(g, p):
    """Opposing locations with static abilities, in g.opp_locs(p) order."""
    h = static_holders(g)
    if g.n == 2:
        return h.locs[1 - p]
    key = ("l", p)
    if key not in h.opp:
        h.opp[key] = [lo for q in g.opponents(p) for lo in h.locs[q]]
    return h.opp[key]


# Bound at the bottom: these modules import schema themselves.
from .. import abilities  # noqa: E402
from .. import abilities as A  # noqa: E402
