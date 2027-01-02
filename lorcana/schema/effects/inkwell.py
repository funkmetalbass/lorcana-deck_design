"""Effects that put cards into an inkwell (whatever else they do first), add
ink, or give ink drops.
"""
from ..tables import effect
from ..entries import entries_for
from ..core import _card_matches, _char_matches, _opp_players
from ..statics import item_has_ward
from ..dispatch import _ink_facedown
from .common import _card_value, _under_pile


@effect("put_top_into_inkwell")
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


@effect("gain_ink_drop")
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


@effect("ink_all_cheap")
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


@effect("ink_from_hand")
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


@effect("ink_chosen")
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


@effect("look3_ink_top_bottom")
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


@effect("banished_to_inkwell")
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


@effect("ink_own_chosen")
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


@effect("each_player_ink_top")
def _eff_each_player_ink_top(g, p, ctx, eff):
    """Each player puts the top N cards of their deck into their inkwell
    (Power Surge; Laugh Canister: you, then the opponent may)."""
    for q in g.seat_order(p):
        for _ in range(eff.get("count", 1)):
            if g.players[q].deck:
                _ink_facedown(g, q, g.players[q].deck.pop())


@effect("permanent_to_inkwell")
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


@effect("each_ink_two_chars")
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


@effect("discard_to_inkwell")
def _eff_discard_to_inkwell(g, p, ctx, eff):
    """Put a card from your discard into your inkwell facedown and exerted
    (Jiminy Cricket - Ghost of Christmas Past). Heuristic: the cheapest."""
    pl = g.players[p]
    if not pl.discard:
        return
    c = min(pl.discard, key=lambda c: c.cost)
    pl.discard.remove(c)
    _ink_facedown(g, p, c)


@effect("under_to_inkwell")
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


@effect("banished_card_to_inkwell")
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


@effect("each_ink_char")
def _each_ink_char(g, p, ctx, eff):
    """Each player chooses one of their characters and puts it into their
    inkwell facedown and exerted (Falling Down the Rabbit Hole). Each
    picks their least valuable."""
    for q in g.seat_order(p):
        pool = list(g.my_chars(q))
        if not pool:
            continue
        c = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c), c.card.cost))
        g.chars.pop(c.uid, None)
        g.players[q].discard.extend(list(c.under) + list(c.boosted))
        _ink_facedown(g, q, c.card)
        g.emit(f"schema: P{q} inks {c.card.base_name}")


@effect("banished_item_to_inkwell")
def _banished_item_to_inkwell(g, p, ctx, eff):
    """Put the banished item card from your discard into your inkwell
    facedown and exerted (Tinker Bell - Very Clever Fairy)."""
    it = ctx.get("item")
    if it is None:
        return
    pl = g.players[p]
    if it.card in pl.discard:
        pl.discard.remove(it.card)
        _ink_facedown(g, p, it.card)


@effect("banished_loc_to_inkwell")
def _banished_loc_to_inkwell(g, p, ctx, eff):
    """Put the banished location card into your inkwell facedown and exerted
    (Triton - Young Prince)."""
    loc = ctx.get("loc")
    pl = g.players[p]
    if loc is not None and loc.card in pl.discard:
        pl.discard.remove(loc.card)
        _ink_facedown(g, p, loc.card)


@effect("discard_char_to_inkwell")
def _discard_char_to_inkwell(g, p, ctx, eff):
    """Put a character card from your discard into your inkwell facedown and
    exerted (Great Stone Dragon). The cheapest."""
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter") or CHAR_F)]
    if pool:
        c = min(pool, key=lambda c: c.cost)
        pl.discard.remove(c)
        _ink_facedown(g, p, c)


CHAR_F = {"card_type": "character"}


@effect("mufasa_ink")
def _mufasa_ink(g, p, ctx, eff):
    """Exert all cards in your inkwell, then return N cards at random from
    your inkwell to your hand (Mufasa - Ruler of Pride Rock)."""
    pl = g.players[p]
    pl.ink_well = 0
    for _ in range(min(eff.get("count", 2), len(pl.ink_cards))):
        c = pl.ink_cards.pop(g.rng.randrange(len(pl.ink_cards)))
        pl.ink_total -= 1
        pl.hand.append(c)


@effect("extra_ink_turn")
def _extra_ink_turn(g, p, ctx, eff):
    """This turn, you may put an additional card into your inkwell (Sail the
    Azurite Sea)."""
    g.effects.append({"kind": "extra_ink", "target": None, "owner": p,
                      "amount": eff.get("amount", 1), "until": "eot"})


@effect("action_to_inkwell")
def _action_to_inkwell(g, p, ctx, eff):
    """'Then, put this card into your inkwell facedown and exerted' (We Could
    Be Immortals): done once the action reaches the discard."""
    card = ctx.get("card")
    if card is not None:
        g.turn_flags.add(("action_to_ink", p, card.name))


@effect("ink_geyser")
def _ink_geyser(g, p, ctx, eff):
    """Each player exerts all the cards in their inkwell, then each player
    with more than 3 returns cards at random until they have 3 (Ink
    Geyser)."""
    for q in g.seat_order(p):
        pl = g.players[q]
        pl.ink_well = 0
        while len(pl.ink_cards) > eff.get("keep", 3):
            c = pl.ink_cards.pop(g.rng.randrange(len(pl.ink_cards)))
            pl.ink_total -= 1
            pl.hand.append(c)


@effect("ink_hand")
def _ink_hand(g, p, ctx, eff):
    """Put all cards from your hand into your inkwell facedown and exerted
    (Heihei - Expanded Consciousness)."""
    pl = g.players[p]
    for c in list(pl.hand):
        if c not in pl.hand:    # an inkwell watcher already took it from hand
            continue
        pl.hand.remove(c)
        _ink_facedown(g, p, c)


@effect("look2_ink_one_top")
def _look2_ink_one_top(g, p, ctx, eff):
    """Look at the top 2; one into your inkwell facedown and exerted, the
    other on top (Kida - Creative Thinker)."""
    pl = g.players[p]
    n = min(2, len(pl.deck))
    if not n:
        return
    looked = sorted([pl.deck.pop() for _ in range(n)],
                    key=lambda c: _card_value(g, p, c))
    _ink_facedown(g, p, looked.pop(0))
    pl.deck.extend(looked)


@effect("banished_char_to_inkwell")
def _banished_char_to_inkwell(g, p, ctx, eff):
    """Put the banished character's card into your inkwell facedown and
    exerted (Pepper - Quick-Thinking Puppy)."""
    ch = ctx.get("char")
    pl = g.players[p]
    if ch is not None and ch.card in pl.discard:
        pl.discard.remove(ch.card)
        _ink_facedown(g, p, ch.card)


@effect("discard_all_to_inkwell")
def _discard_all_to_inkwell(g, p, ctx, eff):
    """Put all matching cards from your discard into your inkwell facedown and
    exerted (Perdita - Determined Mother: Puppy character cards)."""
    pl = g.players[p]
    for c in [c for c in pl.discard if _card_matches(c, eff.get("filter"))]:
        pl.discard.remove(c)
        _ink_facedown(g, p, c)


@effect("opponents_ink_top")
def _opponents_ink_top(g, p, ctx, eff):
    for q in _opp_players(g, p, ctx, "each"):
        pl = g.players[q]
        if pl.deck:
            _ink_facedown(g, q, pl.deck.pop())


@effect("swap_hand_inkwell")
def _eff_swap_hand_inkwell(g, p, ctx, eff):
    """Swap your hand with your inkwell, then put the top card of your deck
    into your inkwell and exert all of it (Moana - Versatile Voyager
    UNPREDICTABLE WATERS). Skipped when fewer than "min_ink" cards would be
    left in the inkwell; above that the choice is left to search."""
    pl = g.players[p]
    if len(pl.hand) + 1 < eff.get("min_ink", 3):
        return
    pl.hand, pl.ink_cards = list(pl.ink_cards), list(pl.hand)
    new = len(pl.ink_cards)
    pl.ink_total, pl.ink_well = new, 0
    g.emit(f"schema: P{p} swaps hand and inkwell "
           f"({len(pl.hand)} in hand, {new} in inkwell)")
    for _ in range(new):
        g.card_inked(p)
    if pl.deck:
        _ink_facedown(g, p, pl.deck.pop())
    pl.ink_well = 0


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
