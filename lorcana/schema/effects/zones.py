"""Effects that move cards between zones and places: return to hand, move
characters to locations, put cards under others, attach.
"""
import re

from ..tables import effect
from ..entries import entries_for
from ..core import (
    _card_matches, _char_matches, _obj_is_char, _opp_players, _src,
    apply_effect, has_classification,
)
from ..statics import item_has_ward
from ..dispatch import (
    dispatch_card_under, note_card_under, note_returned, note_rfd,
)
from .common import _best_location, _move_char_to, _return_own, _under_pile


@effect("return_to_hand")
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
    g.leave_play(tgt, "hand")
    g.emit(f"schema: returns {tgt.card.base_name}(P{tgt.owner}) to hand")
    note_returned(g, tgt)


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
    obj, _ = max(cands, key=lambda t: t[0].card.cost)
    owner = obj.owner
    g.leave_play(obj, "hand")
    g.emit(f"schema: returns {obj.card.base_name}(P{owner}) to hand")
    note_returned(g, obj)
    if eff.get("then_owner_draws"):
        # Edna Mode - Fashion Designer: "its player draws a card"
        g.draw(owner, eff["then_owner_draws"])


@effect("return_from_discard")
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
        note_rfd(g, p, pick)               # Fix-It Felix - PSH


@effect("return_cards_under")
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


@effect("move_other_here")
def _eff_move_other_here(g, p, ctx, eff):
    """Move one of your other characters to the location in ctx, for free
    (Goofy - Set for Adventure FAMILY VACATION)."""
    me = ctx.get("char")
    loc = ctx.get("loc")
    if loc is None:
        return
    pool = [c for c in g.my_chars(p)
            if c.location != loc.uid
            and (me is None or c.uid != me.uid)
            and abilities.can_move_to_locations(g, c)]
    if not pool:
        return
    buddy = max(pool, key=lambda c: g.eff_lore(c))
    buddy.location = loc.uid
    g.emit(f"schema: moves {buddy.card.base_name} to {loc.card.base_name}")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("put_top_under_source")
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


@effect("put_top_under_self")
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


@effect("move_self_to_location")
def _eff_move_self_to_location(g, p, ctx, eff):
    """Move this character to one of your locations for free
    (Colonel Hathi HUP, TWO, THREE, FOUR)."""
    ch = ctx.get("char")
    locs = list(g.my_locs(p))
    if ch is None or not locs or not abilities.can_move_to_locations(g, ch):
        return
    loc = max(locs, key=lambda l: g.loc_lore(l))
    ch.location = loc.uid
    g.emit(f"schema: moves {ch.card.base_name} to {loc.card.base_name}")


@effect("put_top_under_boosted")
def _eff_put_top_under_boosted(g, p, ctx, eff):
    """Put the top card of your deck facedown under one of your permanents
    with Boost (Emily Quackfaster RECOMMENDED READING)."""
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


@effect("move_two_to_location")
def _eff_move_two_to_location(g, p, ctx, eff):
    """Move this character and one other to the same location, for free
    (Russell - Junior Wilderness Explorer)."""
    me = ctx.get("char")
    locs = list(g.my_locs(p))
    if me is None or not locs:
        return
    loc = max(locs, key=lambda l: g.loc_lore(l))
    others = [c for c in g.my_chars(p)
              if c.uid != me.uid and c.location != loc.uid
              and abilities.can_move_to_locations(g, c)]
    moved = []
    if abilities.can_move_to_locations(g, me):
        me.location = loc.uid
        moved.append(me.card.base_name)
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
    if moved:
        g.emit(f"schema: moves {', '.join(moved)} to {loc.card.base_name}")


@effect("attach_to_location")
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


@effect("return_self_to_hand")
def _eff_return_self_to_hand(g, p, ctx, eff):
    """Return the source permanent to its owner's hand."""
    src = ctx.get("source")
    if src is None:
        return
    if src not in g.items[p] and getattr(src, "uid", None) not in g.locs:
        return
    g.leave_play(src, "hand")
    g.emit(f"schema: returns {src.card.base_name} to hand")


@effect("return_own_exerted_for_lore")
def _eff_return_own_exerted_for_lore(g, p, ctx, eff):
    """Return one of your exerted characters to hand to gain lore
    (Family Fishing Pole). Picks the least valuable exerted body."""
    pool = [c for c in g.my_chars(p) if c.exerted]
    if not pool:
        return
    tgt = min(pool, key=lambda c: (g.eff_lore(c), c.card.cost))
    g.leave_play(tgt, "hand")
    g.emit(f"schema: returns {tgt.card.base_name} to hand")
    if eff.get("lore"):
        g.gain_lore(p, eff["lore"])


@effect("cards_under_to_hand")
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


@effect("return_from_inkwell")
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


@effect("return_song_played")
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


@effect("free_move_to_location")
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
        movers = [c for c in g.my_chars(p) if c.location != loc.uid
                  and abilities.can_move_to_locations(g, c)]
        if not movers:
            continue
        ch = max(movers, key=lambda c: (c.location is None, c.exerted,
                                        g.eff_lore(c)))
        ch.location = loc.uid
        g.emit(f"schema: {ch.card.base_name} moves to {loc.card.base_name} "
               f"(free)")
        abilities.on_move(g, ch, loc)
        return


@effect("return_two_if_cheap")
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
        g.leave_play(c, "hand")
    g.emit(f"schema: returns {a.card.base_name} and {b.card.base_name} to hand")


@effect("move_self_free")
def _eff_move_self_free(g, p, ctx, eff):
    """Move this character to a location for free, firing move triggers
    (Arthur - Merlin's Assistant, Chief Bogo, Heihei). "other": must be a
    different location than the current one; "classification" restricts
    the destination (Hyperia City)."""
    ch = ctx.get("char") or ctx.get("source")
    if ch is None or not _obj_is_char(ch) or ch.uid not in g.chars \
            or not abilities.can_move_to_locations(g, ch):
        return
    loc = _best_location(g, p, exclude=ch.location,
                         classification=eff.get("classification"))
    if loc is None:
        return
    _move_char_to(g, ch, loc)
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


@effect("roxanne_move")
def _eff_roxanne_move(g, p, ctx, eff):
    """Move this character and one of your other characters to the same
    location for free; the other gets +1 Lore this turn (Roxanne)."""
    me = ctx.get("char")
    loc = _best_location(g, p)
    if me is None or loc is None:
        return
    others = [c for c in g.my_chars(p) if c.uid != me.uid
              and c.location != loc.uid
              and abilities.can_move_to_locations(g, c)]
    if not others:
        return
    other = max(others, key=lambda c: (not c.exerted and g.is_dry(c),
                                       g.eff_lore(c)))
    if me.location != loc.uid and abilities.can_move_to_locations(g, me):
        _move_char_to(g, me, loc)
    _move_char_to(g, other, loc)
    g.effects.append({"kind": "lore", "target": other.uid, "amount": 1,
                      "until": "eot"})


@effect("return_from_discard_then")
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


@effect("return_to_hand_multi")
def _eff_return_to_hand_multi(g, p, ctx, eff):
    """Return up to N chosen characters/items/locations (Narrow Escape)."""
    for _ in range(eff.get("count", 2)):
        before = (len(g.chars), len(g.all_items()), len(g.locs))
        _eff_return_to_hand(g, p, ctx, eff)
        after = (len(g.chars), len(g.all_items()), len(g.locs))
        if before == after:
            return


@effect("return_own_then")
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
    g.leave_play(tgt, "hand")
    g.emit(f"schema: returns own {tgt.card.base_name} to hand")
    note_returned(g, tgt)
    then = eff.get("then")
    if then and (not eff.get("then_if_classification")
                 or eff["then_if_classification"] in tgt.card.classifications):
        apply_effect(g, p, ctx, then)


@effect("return_char_maybe_play")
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


@effect("return_loc_card")
def _eff_return_loc_card(g, p, ctx, eff):
    """Return this banished location's card from your discard to your hand
    (The Frozen Vine PERSISTENT PROBLEM)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card in pl.discard:
        pl.discard.remove(card)
        pl.hand.append(card)


@effect("return_banished_then_discard")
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


@effect("return_banished_char_to_hand")
def _return_banished_char_to_hand(g, p, ctx, eff):
    """Return the character a watcher saw banished from your discard to your
    hand (Dr. Facilier - Agent Provocateur, Mickey Mouse - Wayward
    Sorcerer)."""
    ch = ctx.get("char")
    if ch is None:
        return
    pl = g.players[ch.owner]
    if ch.card in pl.discard:
        pl.discard.remove(ch.card)
        pl.hand.append(ch.card)
        g.emit(f"schema: {ch.card.base_name} returns to hand")


@effect("mim_bounce")
def _mim_bounce(g, p, ctx, eff):
    """'Banish her or return another N chosen characters of yours to your
    hand' (Madam Mim - Fox / Snake / Purple Dragon). Heuristic: return
    when you have N others worth less than her (exerted ones first, then
    the cheapest), else banish her."""
    me = _src(ctx)
    n = eff.get("count", 1)
    others = [c for c in g.my_chars(p)
              if me is None or c.uid != getattr(me, "uid", None)]
    if len(others) >= n:
        others.sort(key=lambda c: (not c.exerted, c.card.cost, g.eff_lore(c)))
        for c in others[:n]:
            _return_own(g, p, c)
        return
    if me is not None and me.uid in g.chars:
        g.emit(f"schema: {me.card.base_name} banishes herself")
        g.banish_char(me, cause="effect")


@effect("bounce_play_cheaper")
def _bounce_play_cheaper(g, p, ctx, eff):
    """Return chosen character of yours to your hand to play another
    character with the same cost or less for free (Bibbidi Bobbidi Boo).
    Heuristic: the pairing with the costliest replacement; ties return an
    exerted character."""
    hand = g.players[p].hand
    best = None
    for c in g.my_chars(p):
        opts = [h for h in hand if h.is_character and h.cost <= c.card.cost]
        if not opts:
            continue
        h = max(opts, key=lambda h: h.cost)
        key = (h.cost, c.exerted, -c.card.cost)
        if best is None or key > best[0]:
            best = (key, c, h)
    if best is None:
        return
    _, c, h = best
    _return_own(g, p, c)
    hand.remove(h)
    g.emit(f"schema: plays {h.name} for free")
    g._play_card(p, h, {}, free=True, from_hand=False)


@effect("return_item_by_strength")
def _return_item_by_strength(g, p, ctx, eff):
    """Return chosen item with cost up to this character's Strength to its
    player's hand (Magica De Spell - Thieving Sorceress). Heuristic: the
    costliest opposing item."""
    me = _src(ctx)
    cap = g.eff_strength(me) if me is not None and _obj_is_char(me) else 0
    cands = [i for q in g.opponents(p) for i in g.items[q]
             if i.card.cost <= cap and not item_has_ward(g, i)]
    if not cands:
        return
    it = max(cands, key=lambda i: i.card.cost)
    g.leave_play(it, "hand")
    g.emit(f"schema: returns {it.card.base_name} to P{it.owner}'s hand")


@effect("return_all_opposing")
def _return_all_opposing(g, p, ctx, eff):
    """Return all opposing characters to their players' hands (Milo Thatch -
    King of Atlantis)."""
    for c in list(g.opp_chars(p)):
        g.leave_play(c, "hand")
        note_returned(g, c)


@effect("move_self_to_played")
def _move_self_to_played(g, p, ctx, eff):
    """Move this character to the location just played, for free (Jim
    Hawkins - Space Traveler)."""
    me = _src(ctx)
    loc = ctx.get("played_obj")
    if me is None or loc is None or loc.uid not in g.locs \
            or not _obj_is_char(me) or me.location == loc.uid \
            or not abilities.can_move_to_locations(g, me):
        return
    _move_char_to(g, me, loc)


@effect("move_n_to_location")
def _move_n_to_location(g, p, ctx, eff):
    """Move up to N characters of yours to the same location for free
    (Voyage). Heuristic: the highest-Lore location; movers not there yet,
    ones at no location first."""
    locs = list(g.my_locs(p))
    if not locs:
        return
    loc = max(locs, key=lambda l: (g.loc_lore(l), g.eff_loc_willpower(l)))
    movers = sorted([c for c in g.my_chars(p) if c.location != loc.uid
                     and abilities.can_move_to_locations(g, c)],
                    key=lambda c: (c.location is None, g.eff_lore(c)),
                    reverse=True)
    moved = movers[:eff.get("count", 2)]
    for c in moved:
        _move_char_to(g, c, loc)
    if eff.get("lore_per") and moved:
        g.gain_lore(p, eff["lore_per"] * len(moved), "characters moved")


@effect("opp_return_one")
def _opp_return_one(g, p, ctx, eff):
    """Each opponent chooses one of their characters and returns it to their
    hand (Gunther - Interior Designer). They pick their cheapest."""
    for q in _opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(q))
        if pool:
            c = min(pool, key=lambda c: (c.card.cost, g.eff_lore(c)))
            g.leave_play(c, "hand")
            note_returned(g, c)


@effect("bounce_discard_random")
def _bounce_discard_random(g, p, ctx, eff):
    """Return chosen character to their player's hand, then that player
    discards a card at random (We Don't Talk About Bruno)."""
    tgt = A._best_opp_char(g, p)
    if tgt is None:
        return
    q = tgt.owner
    g.leave_play(tgt, "hand")
    note_returned(g, tgt)
    hand = g.players[q].hand
    if hand:
        c = hand[g.rng.randrange(len(hand))]
        hand.remove(c)
        g.discard_card(q, c)


@effect("return_all_named")
def _return_all_named(g, p, ctx, eff):
    """Name a card; return all character cards with that name from your
    discard to your hand (Blast from Your Past). Names the most common."""
    pl = g.players[p]
    counts = {}
    for c in pl.discard:
        if c.is_character:
            counts[c.name] = counts.get(c.name, 0) + 1
    if not counts:
        return
    name = max(counts, key=lambda n: counts[n])
    for c in [c for c in pl.discard if c.name == name]:
        pl.discard.remove(c)
        pl.hand.append(c)


@effect("move_here_to_other")
def _move_here_to_other(g, p, ctx, eff):
    """Exert chosen character here and deal them N damage to move them to
    another location for free (Sugar Rush Speedway - Starting Line)."""
    loc = ctx.get("source")
    pool = [c for c in g.my_chars(p) if c.location == getattr(loc, "uid", -1)
            and not c.exerted and g.eff_willpower(c) - c.damage > eff.get("amount", 1)
            and abilities.can_move_to_locations(g, c)]
    others = [l for l in g.my_locs(p) if l is not loc]
    if not pool or not others:
        return
    c = max(pool, key=lambda c: g.eff_lore(c))
    c.exerted = True
    g.deal_damage(c, eff.get("amount", 1))
    if c.uid in g.chars:
        _move_char_to(g, c, max(others, key=lambda l: g.loc_lore(l)))


@effect("move_char_here_to_other")
def _move_char_here_to_other(g, p, ctx, eff):
    """Move a character of yours from this location to another of your
    locations for free, then run 'then' ("If you do": only when one moved).
    Carl's House - Flying High, MOVING DAY.

    The AI's choice: a character here that has already acted (exerted)
    first, then the most lore; the destination is _best_location's pick
    (an unused move-here trigger, then lore, then willpower)."""
    loc = ctx.get("source")
    here = getattr(loc, "uid", None)
    pool = [c for c in g.my_chars(p) if c.location == here
            and abilities.can_move_to_locations(g, c)]
    if not pool:
        return
    dest = _best_location(g, p, exclude=here)
    if dest is None:
        return
    c = max(pool, key=lambda c: (c.exerted, g.eff_lore(c), c.card.cost))
    _move_char_to(g, c, dest, f"({loc.card.base_name})")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("return_all_exerted")
def _return_all_exerted(g, p, ctx, eff):
    """Return all other exerted characters to their players' hands (Jasmine -
    Royal Commodore)."""
    me = _src(ctx)
    for c in list(g.chars.values()):
        if c.exerted and (me is None or c.uid != getattr(me, "uid", None)):
            g.leave_play(c, "hand")
            note_returned(g, c)


@effect("return_own_item_then")
def _return_own_item_then(g, p, ctx, eff):
    """Return one of your items to your hand to run 'then' (Yokai -
    Enigmatic Inventor). The cheapest exerted / used one."""
    items = list(g.items[p])
    if not items:
        return
    it = min(items, key=lambda i: (not i.exerted, i.card.cost))
    g.leave_play(it, "hand")
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("return_banished_discard_random")
def _return_banished_discard_random(g, p, ctx, eff):
    """Return the banished card to its player's hand, then that player
    discards a card at random (Yzma - Above It All)."""
    ch = ctx.get("char")
    if ch is None:
        return
    q = ch.owner
    pl = g.players[q]
    if ch.card not in pl.discard:
        return
    pl.discard.remove(ch.card)
    pl.hand.append(ch.card)
    if pl.hand:
        c = pl.hand[g.rng.randrange(len(pl.hand))]
        pl.hand.remove(c)
        g.discard_card(q, c)


@effect("bounce_self")
def _bounce_self(g, p, ctx, eff):
    """Return this character to your hand (Bambi - Little Prince)."""
    me = _src(ctx)
    if me is not None and _obj_is_char(me) and me.uid in g.chars:
        _return_own(g, p, me)


@effect("move_one_each_draw")
def _move_one_each_draw(g, p, ctx, eff):
    """Move 1 damage counter from each damaged character you have to chosen
    opposing character; draw a card for each moved (Everybody's Got a
    Weakness)."""
    tgt = A._best_opp_char(g, p)
    if tgt is None:
        return
    moved = 0
    for c in list(g.my_chars(p)):
        if c.damage and tgt.uid in g.chars:
            moved += g.move_damage(c, tgt, 1)
    if moved:
        g.draw(p, moved)


_UNDER_PAYOFF = re.compile(r"cards? (?:from )?under (?:him|her|it|them|this)\b")


@effect("put_under_from_ally")
def _eff_put_under_from_ally(g, p, ctx, eff):
    """Put a card from under one of your other characters under this one
    (Heihei - Giant Rooster PECKING ORDER). Heuristic donor: one with no use
    for its cards, then the lowest Lore."""
    me = ctx.get("source")
    donors = [c for c in g.my_chars(p) if (c.under or c.boosted)
              and (me is None or c.uid != me.uid)]
    if me is None or not donors:
        return
    donor = min(donors, key=lambda c: (
        bool(_UNDER_PAYOFF.search(re.sub(r"\([^)]*\)", "", c.card.text))),
        g.eff_lore(c)))
    card = donor.boosted.pop() if donor.boosted else donor.under.pop(0)
    _under_pile(me).append(card)
    g.emit(f"schema: moves a card from under {donor.card.base_name} to under "
           f"{me.card.base_name}")
    note_card_under(g, p, me)
    dispatch_card_under(g, p, me, False)
    g.check_banish(donor)              # Hydra shrinks when it loses a card


@effect("top_under_chosen")
def _eff_top_under_chosen(g, p, ctx, eff):
    """Put the top card of your deck facedown under chosen character of yours
    (Barley Lightfoot - Inspiring Paladin ADVENTURE'S CALL). Heuristic: one
    that uses the cards under it, then the highest Lore."""
    pl = g.players[p]
    mine = list(g.my_chars(p))
    if not pl.deck or not mine:
        return
    tgt = max(mine, key=lambda c: (
        bool(_UNDER_PAYOFF.search(re.sub(r"\([^)]*\)", "", c.card.text))),
        g.eff_lore(c), g.eff_strength(c)))
    _under_pile(tgt).append(pl.deck.pop())
    g.emit(f"schema: puts a card under {tgt.card.base_name}")
    note_card_under(g, p, tgt)
    dispatch_card_under(g, p, tgt, False)


@effect("put_under_from_discard")
def _eff_put_under_from_discard(g, p, ctx, eff):
    """Put a matching card from your discard facedown under this character
    (Ian Lightfoot - Giant Wizard LEARNING CURVE). The cheapest match, so the
    better ones stay in the discard for cards that get them back."""
    me = ctx.get("source")
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    if me is None or not pool:
        return
    card = min(pool, key=lambda c: c.cost)
    pl.discard.remove(card)
    _under_pile(me).append(card)
    g.emit(f"schema: puts {card.name} from discard under {me.card.base_name}")
    note_card_under(g, p, me)
    dispatch_card_under(g, p, me, False)


@effect("put_banished_under_source")
def _eff_put_banished_under_source(g, p, ctx, eff):
    """Put the character card that was just banished from your discard
    facedown under the source location (Phantasmal River JOURNEY'S END)."""
    loc, ch = ctx.get("source"), ctx.get("char")
    pl = g.players[p]
    if loc is None or ch is None or ch.card not in pl.discard:
        return
    pl.discard.remove(ch.card)
    _under_pile(loc).append(ch.card)
    g.emit(f"schema: puts {ch.card.base_name} under {loc.card.base_name}")
    note_card_under(g, p, loc)
    dispatch_card_under(g, p, loc, False)


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
from ... import abilities as A  # noqa: E402
