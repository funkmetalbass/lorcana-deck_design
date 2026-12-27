"""Effects that draw, discard, mill, look at, reveal, search for, shuffle or
scry cards: the deck, the hand, and the top and bottom of the deck.
"""
from ..tables import effect
from ..core import (
    _card_matches, _char_matches, _obj_is_char, _opp_players, _src,
    apply_effect, check_condition, has_classification,
)
from ..statics import discard_protected, discard_protected_always
from ..dispatch import (
    _ink_facedown, dispatch_card_under, dispatch_self_mill, note_card_under,
)
from .common import _card_value, _under_pile


@effect("draw")
def _eff_draw(g, p, ctx, eff):
    """Draw N. "amount_if" + "if" swap in a larger amount when a condition
    holds (Everyone Knows Juanita: 3 instead of 2 with 10+ in discard)."""
    n = eff.get("amount", 1)
    if eff.get("if") is not None and check_condition(g, p, ctx, eff["if"]):
        n = eff.get("amount_if", n)
    g.draw(p, n)


@effect("opponent_discard")
def _eff_opponent_discard(g, p, ctx, eff):
    for opp in _opp_players(g, p, ctx, "each"):
        if discard_protected(g, opp) \
                or discard_protected_always(g, opp):   # Magica, Kronk
            continue
        for _ in range(eff.get("amount", 1)):
            if g.players[opp].hand:
                c = abilities._worst_hand_card(g, opp)
                g.players[opp].hand.remove(c)
                g.discard_card(opp, c)
                g.emit(f"schema: P{opp} discards {c.name}")


@effect("look_at_top")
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


@effect("draw_then_discard")
def _eff_draw_then_discard(g, p, ctx, eff):
    """Draw N, then choose and discard N (Violet Parr HEROIC SYNERGY).
    Drawing first matters: the new card is a legal discard."""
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


@effect("discard_to_bottom")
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


@effect("discard_hand_then_return")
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


@effect("draw_per_card_under")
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


@effect("draw_then_discard_random")
def _eff_draw_then_discard_random(g, p, ctx, eff):
    """Draw N, then discard one at random (Dangerous Plan). The engine has no
    randomness source here beyond the seeded rng, so the worst card is
    discarded -- a slightly favourable approximation, noted deliberately."""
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


@effect("mill_self")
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


@effect("opponent_discard_per_card_under")
def _eff_opponent_discard_per_card_under(g, p, ctx, eff):
    """Each opponent discards one card for each card under this character
    (Goofy - Ghost of Jacob Marley GRAVE OUTCOME)."""
    ch = ctx.get("char") or ctx.get("source")
    if ch is None:
        return
    n = len(getattr(ch, "boosted", [])) + len(getattr(ch, "under", []))
    if n:
        apply_effect(g, p, ctx, {"type": "opponent_discard", "amount": n})


@effect("reveal_hand")
def _eff_reveal_hand(g, p, ctx, eff):
    """Chosen player reveals their hand. The engine has perfect information
    internally, so this is informational only and has no mechanical effect."""
    q = g.target_opponent(p)
    if q is not None:
        g.emit(f"schema: P{q} reveals their hand "
               f"({len(g.players[q].hand)} cards)")


@effect("discard_to_damage")
def _eff_discard_to_damage(g, p, ctx, eff):
    """Discard a card as a cost to deal damage (David Xanatos). Skipped when
    the hand is empty, so the damage is never free."""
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


@effect("reveal_top_play_or_discard")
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


@effect("shuffle_reveal_play")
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


@effect("reveal_hand_discard_type")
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


@effect("discard_to_bottom_for_lore")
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


@effect("dig_reveal_to_hand")
def _eff_dig_reveal_to_hand(g, p, ctx, eff):
    """Look at the top N, reveal one matching card to hand, bottom the rest
    (Amazu's Inkcaster). A filtered variant of look_at_top."""
    apply_effect(g, p, ctx, {"type": "look_at_top",
                             "count": eff.get("count", 4),
                             "destination": "hand",
                             "filter": eff.get("filter")})


@effect("draw_per_damage_then_banish")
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


@effect("each_player_draw")
def _eff_each_player_draw(g, p, ctx, eff):
    """Each player draws N, active player first (Miriam Mendelsohn)."""
    n = eff.get("amount", 1)
    for who in g.seat_order(p):
        g.draw(who, n)
    g.emit(f"schema: each player draws {n}")


@effect("self_to_deck_top")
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


@effect("reveal_and_play")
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


@effect("discard_type_then_draw")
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


@effect("hand_to_n")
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


@effect("look_top_hand_ink")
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


@effect("look_top_ink_and_place")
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


@effect("bottom_chosen")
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


@effect("opp_discard_to_bottom")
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


@effect("cycle_hand")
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


@effect("reveal_top_take_type")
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


@effect("opp_discard_all_type")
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


@effect("bottom_from_discard_or_banish_self")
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


@effect("draw_if_name_match")
def _eff_draw_if_name_match(g, p, ctx, eff):
    """Choose another character and reveal a character card in hand with the
    same name: draw a card (Rapunzel - Outgoing Artist PICTURE PERFECT)."""
    me = ctx.get("char")
    names = {c.card.base_name for c in g.chars.values()
             if me is None or c.uid != me.uid}
    if any(c.is_character and c.base_name in names
           for c in g.players[p].hand):
        g.draw(p, 1)


@effect("reveal_top_maybe_hand")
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


@effect("opponent_discard_or_drop")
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


@effect("look_top_take_rest_discard")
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


@effect("scry_one")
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


@effect("each_reveal_highest")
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


@effect("draw2_discard_play_location")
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


def _distinct_inks(g, p):
    inks = set()
    for c in g.my_chars(p):
        inks |= set(c.card.ink_types)
    return len(inks)


@effect("draw_per_ink")
def _eff_draw_per_ink(g, p, ctx, eff):
    """Chosen player draws a card for each different ink type of characters
    you have in play (With a Few Good Friends; chosen player = you)."""
    g.draw(p, _distinct_inks(g, p))


@effect("discard_type_then")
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


@effect("char_from_discard_to_top")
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


@effect("banished_to_hand")
def _eff_banished_to_hand(g, p, ctx, eff):
    """Return this banished card from your discard to your hand
    (Snow White - Merry as the Morning NEVER FORGOTTEN)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card in pl.discard:
        pl.discard.remove(card)
        pl.hand.append(card)


@effect("tutor_then")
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


@effect("each_shuffle_chars_from_discard")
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


@effect("scry_player")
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


@effect("discard_to_inkwell_each")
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


@effect("look2_top_bottom")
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


@effect("scry_to_discard")
def _eff_scry_to_discard(g, p, ctx, eff):
    """Look at the top card; leave it or put it into your discard
    (Shepherd's Journal MARGIN NOTES)."""
    pl = g.players[p]
    if pl.deck and _card_value(g, p, pl.deck[-1]) < 2:
        c = pl.deck.pop()
        pl.discard.append(c)
        dispatch_self_mill(g, p, [c])


@effect("hand_reset_banish_item")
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


@effect("top_under_self")
def _eff_top_under_self(g, p, ctx, eff):
    """Put the top card of your deck facedown under this character (Morty
    Fieldmouse HOLIDAY SPIRIT)."""
    me = ctx.get("source")
    pl = g.players[p]
    if me is None or not _obj_is_char(me) or not pl.deck:
        return
    _under_pile(me).append(pl.deck.pop())
    dispatch_card_under(g, p, me, False)


@effect("discard_or_banish_self_item")
def _eff_discard_or_banish_self_item(g, p, ctx, eff):
    """Containment Unit POWER SUPPLY: choose and discard a card or banish
    this item. Heuristic: discard while the lock holds something and you
    have 2+ cards; otherwise let the item go."""
    src = ctx.get("source")
    pl = g.players[p]
    holding = (any(e["kind"] == "contained" and e.get("source_uid") == getattr(src, "uid", None)
                  and e["target"] in g.chars for e in g.effects) if g.effects else False)
    if holding and len(pl.hand) >= 2:
        c = abilities._worst_hand_card(g, p)
        pl.hand.remove(c)
        g.discard_card(p, c)
    elif src is not None and src in g.items[p]:
        g.banish_item(src)


@effect("top_under_played")
def _eff_top_under_played(g, p, ctx, eff):
    """Put the top card of your deck facedown under the character or
    location just played (Scrooge McDuck - Cavern Prospector)."""
    obj = ctx.get("played_obj") or ctx.get("char")
    pl = g.players[p]
    if obj is None or not pl.deck:
        return
    _under_pile(obj).append(pl.deck.pop())
    dispatch_card_under(g, p, obj, False)


@effect("reveal_play_exerted")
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


@effect("song_to_top")
def _eff_song_to_top(g, p, ctx, eff):
    """Put a song card from your discard on the top of your deck (Gazelle).
    Heuristic: the most expensive."""
    pl = g.players[p]
    pool = [c for c in pl.discard if getattr(c, "is_song", False)]
    if pool:
        c = max(pool, key=lambda c: c.cost)
        pl.discard.remove(c)
        pl.deck.append(c)


@effect("most_cards_discard")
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


@effect("shuffle_from_discard")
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


@effect("item_from_discard_by_detective")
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


@effect("look4_one_top")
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


@effect("look_take_each")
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


@effect("name_and_reveal")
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


@effect("shuffle_self_draw")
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


@effect("item_to_hand")
def _eff_item_to_hand(g, p, ctx, eff):
    """Return this item to your hand (The Magic Feather GROUNDED)."""
    src = ctx.get("source")
    if src is not None and src in g.items[p]:
        g.items[p].remove(src)
        g.players[p].hand.append(src.card)


@effect("reorder_top")
def _eff_reorder_top(g, p, ctx, eff):
    """Look at the top N and put them back in any order (The Queen - Mirror
    Seeker). Castable cards first, costliest first."""
    pl = g.players[p]
    n = min(eff.get("count", 3), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    looked.sort(key=lambda c: (c.cost <= pl.ink_total + 1, c.cost))
    pl.deck.extend(looked)           # best ends on top (end of list)


@effect("scar_draw")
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


@effect("each_discard_hand_draw")
def _each_discard_hand_draw(g, p, ctx, eff):
    """Each player discards their hand and draws N (A Whole New World)."""
    for q in g.seat_order(p):
        pl = g.players[q]
        for c in list(pl.hand):
            pl.hand.remove(c)
            g.discard_card(q, c)
        g.draw(q, eff.get("amount", 7))


@effect("reveal_top_play_free")
def _reveal_top_play_free(g, p, ctx, eff):
    """Reveal the top card; if it matches, you may play it for free
    (optionally exerted); otherwise it stays on top (Mufasa - Betrayed
    Leader, Mulan - Reflecting)."""
    pl = g.players[p]
    if not pl.deck:
        return
    top = pl.deck[-1]
    if not _card_matches(top, eff.get("filter")):
        if eff.get("else_bottom"):
            pl.deck.insert(0, pl.deck.pop())
        g.emit(f"schema: reveals {top.name}, no play")
        return
    pl.deck.pop()
    g.emit(f"schema: reveals and plays {top.name} for free")
    g._play_card(p, top, {}, free=True)
    if eff.get("exerted"):
        obj = next((c for c in list(g.my_chars(p)) + list(g.items[p])
                    if c.card is top), None)
        if obj is not None:
            obj.exerted = True


@effect("shuffle_char_draw")
def _shuffle_char_draw(g, p, ctx, eff):
    """Shuffle another chosen character card into its player's deck; that
    player draws N (Yzma - Scary Beyond All Reason). Heuristic: the best
    opposing character."""
    me = _src(ctx)
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: me is None
                           or c.uid != getattr(me, "uid", None))
    if tgt is None:
        return
    q = tgt.owner
    g.chars.pop(tgt.uid, None)
    pl = g.players[q]
    pl.deck.append(tgt.card)
    pl.discard.extend(list(tgt.under) + list(tgt.boosted))
    g.rng.shuffle(pl.deck)
    g.emit(f"schema: shuffles {tgt.card.base_name} into P{q}'s deck")
    g.draw(q, eff.get("amount", 2))


@effect("opponent_discard_hand")
def _opponent_discard_hand(g, p, ctx, eff):
    """The triggering character's player discards their hand (Belle -
    Hidden Archer: the challenging character's player)."""
    ch = ctx.get("char")
    qs = [ch.owner] if ch is not None and ch.owner != p \
        else _opp_players(g, p, ctx, "each")
    for q in qs:
        if discard_protected(g, q) or discard_protected_always(g, q):
            continue
        for c in list(g.players[q].hand):
            g.players[q].hand.remove(c)
            g.discard_card(q, c)
        g.emit(f"schema: P{q} discards their hand")


@effect("discard_two_or_action")
def _discard_two_or_action(g, p, ctx, eff):
    """Each opponent chooses and discards either 2 cards or 1 action card
    (Lucifer - Cunning Cat). Their choice: one action if they have one and
    more than one card, else two cards."""
    for q in _opp_players(g, p, ctx, "each"):
        hand = g.players[q].hand
        acts_ = [c for c in hand if c.is_action]
        if acts_ and len(hand) > 1:
            pick = [min(acts_, key=lambda c: c.cost)]
        else:
            pick = []
            for _ in range(min(2, len(hand))):
                c = A._worst_hand_card(g, q)
                hand.remove(c)
                pick.append(c)
            hand.extend(pick)
        for c in pick:
            hand.remove(c)
            g.discard_card(q, c)
            g.emit(f"schema: P{q} discards {c.name}")


@effect("discard_char_for_lore")
def _discard_char_for_lore(g, p, ctx, eff):
    """Choose and discard a character card; gain lore equal to its Lore
    (The Queen - Disguised Peddler). Heuristic: the highest-Lore one."""
    hand = g.players[p].hand
    pool = [c for c in hand if c.is_character]
    if not pool:
        return
    c = max(pool, key=lambda c: (c.lore, -c.cost))
    hand.remove(c)
    g.discard_card(p, c)
    if c.lore:
        g.gain_lore(p, c.lore, "discarded character's Lore")


@effect("shuffle_discard_into_deck")
def _shuffle_discard_into_deck(g, p, ctx, eff):
    """Shuffle every matching card from your discard into your deck
    (Chernabog - Evildoer: character cards; Magic Broom - Swift Cleaner:
    Broom cards)."""
    pl = g.players[p]
    moved = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    if not moved:
        return
    for c in moved:
        pl.discard.remove(c)
        pl.deck.append(c)
    g.rng.shuffle(pl.deck)
    g.emit(f"schema: shuffles {len(moved)} card(s) from discard into deck")


@effect("shuffle_self_into_deck")
def _shuffle_self_into_deck(g, p, ctx, eff):
    """Shuffle this card from your discard into your deck (Pua)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card in pl.discard:
        pl.discard.remove(card)
        pl.deck.append(card)
        g.rng.shuffle(pl.deck)


@effect("draw_per_here")
def _draw_per_here(g, p, ctx, eff):
    """Draw a card for each of your characters at this location (The Queen's
    Castle - Mirror Chamber)."""
    loc = _src(ctx)
    n = sum(1 for c in g.my_chars(p) if c.location == getattr(loc, "uid", -1))
    if n:
        g.draw(p, n)


@effect("discard_to_top")
def _discard_to_top(g, p, ctx, eff):
    """Put a matching card from your discard on the top of your deck (Gyro
    Gearloose - Gadget Whiz: an item card). Picks the costliest."""
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    if pool:
        c = max(pool, key=lambda c: c.cost)
        pl.discard.remove(c)
        pl.deck.append(c)


@effect("tutor_to_top")
def _tutor_to_top(g, p, ctx, eff):
    """Search your deck for a matching card, reveal it, shuffle, and put it
    on top (Alma Madrigal - Family Matriarch). Picks the costliest."""
    pl = g.players[p]
    pool = [c for c in pl.deck if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    pl.deck.remove(c)
    g.rng.shuffle(pl.deck)
    pl.deck.append(c)
    g.emit(f"schema: tutors {c.name} to the top")


@effect("draw_count")
def _draw_count(g, p, ctx, eff):
    """Draw a card for each of your characters matching a filter (Mickey
    Mouse - Musketeer Captain: each character with Bodyguard)."""
    pool = g.opp_chars(p) if eff.get("side") == "opposing" else g.my_chars(p)
    n = sum(1 for c in pool if _char_matches(g, c, eff.get("filter")))
    if n:
        g.draw(p, n)


@effect("discard_or_banish_self")
def _discard_or_banish_self(g, p, ctx, eff):
    """Choose and discard a card or banish this character (Megara -
    Captivating Cynic). Discards when there is a card to spare."""
    if g.players[p].hand:
        c = A._worst_hand_card(g, p)
        g.players[p].hand.remove(c)
        g.discard_card(p, c)
        return
    me = _src(ctx)
    if me is not None and _obj_is_char(me):
        g.banish_char(me, cause="effect")


@effect("look_take_item_maybe_play")
def _look_take_item_maybe_play(g, p, ctx, eff):
    """Look at the top N; take an item into hand, or play it for free
    exerted if it costs 3 or less; the rest go to the bottom (The Queen -
    Diviner)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    items = [c for c in looked if c.is_item]
    if items:
        c = max(items, key=lambda c: c.cost)
        looked.remove(c)
        if c.cost <= eff.get("play_max", 3):
            g._play_card(p, c, {}, free=True)
            obj = next((i for i in g.items[p] if i.card is c), None)
            if obj is not None:
                obj.exerted = True
        else:
            pl.hand.append(c)
    for c in looked:
        pl.deck.insert(0, c)


@effect("opp_reveal_top_char")
def _opp_reveal_top_char(g, p, ctx, eff):
    """Each opponent reveals the top card of their deck; a character card
    goes to their hand, anything else to the bottom (Daisy Duck - Donald's
    Date)."""
    for q in _opp_players(g, p, ctx, "each"):
        pl = g.players[q]
        if not pl.deck:
            continue
        c = pl.deck.pop()
        if c.is_character:
            pl.hand.append(c)
        else:
            pl.deck.insert(0, c)


@effect("opponents_draw")
def _opponents_draw(g, p, ctx, eff):
    for q in _opp_players(g, p, ctx, "each"):
        g.draw(q, eff.get("amount", 1))


@effect("draw_to_match")
def _draw_to_match(g, p, ctx, eff):
    """If chosen opponent has more cards in hand than you, draw until you
    have the same number (Clarabelle, Remember Who You Are)."""
    most = max((len(g.players[q].hand) for q in g.opponents(p)), default=0)
    n = most - len(g.players[p].hand)
    if n > 0:
        g.draw(p, n)


@effect("draw_then_top")
def _draw_then_top(g, p, ctx, eff):
    """Draw N, then put M cards from your hand on the top of your deck
    (Hypnotic Deduction). Puts back the worst cards."""
    pl = g.players[p]
    g.draw(p, eff.get("amount", 3))
    for _ in range(min(eff.get("put", 2), len(pl.hand))):
        c = A._worst_hand_card(g, p)
        pl.hand.remove(c)
        pl.deck.append(c)


@effect("look_play_rest_discard")
def _look_play_rest_discard(g, p, ctx, eff):
    """Look at the top N; you may play a matching card for free; the rest go
    to your discard (Robin Hood - Sharpshooter)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    pool = [c for c in looked if _card_matches(c, eff.get("filter"))]
    pick = max(pool, key=lambda c: c.cost) if pool else None
    rest = [c for c in looked if c is not pick]
    if eff.get("rest") == "bottom":
        for c in rest:
            pl.deck.insert(0, c)
    else:
        pl.discard.extend(rest)
        dispatch_self_mill(g, p, rest)
    if pick is not None:
        g._play_card(p, pick, {}, free=True)


@effect("draw_then_bottom")
def _draw_then_bottom(g, p, ctx, eff):
    """Draw N, then put M cards from your hand on the bottom of your deck
    (King Candy - Sweet Abomination)."""
    pl = g.players[p]
    g.draw(p, eff.get("amount", 2))
    for _ in range(min(eff.get("put", 1), len(pl.hand))):
        c = A._worst_hand_card(g, p)
        pl.hand.remove(c)
        pl.deck.insert(0, c)


@effect("tutor_to_hand")
def _tutor_to_hand(g, p, ctx, eff):
    """Search your deck for any (matching) card, put it into your hand, then
    shuffle (Merlin - Intellectual Visionary). Takes the costliest one
    castable next turn."""
    pl = g.players[p]
    pool = [c for c in pl.deck if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    cap = pl.ink_total + 1
    c = max(pool, key=lambda c: (c.cost <= cap, c.cost))
    pl.deck.remove(c)
    pl.hand.append(c)
    g.rng.shuffle(pl.deck)


@effect("discard_hand_draw")
def _discard_hand_draw(g, p, ctx, eff):
    """Discard your hand to draw N (Doc - Bold Knight)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        g.discard_card(p, c)
    g.draw(p, eff.get("amount", 2))


@effect("reveal_chain")
def _reveal_chain(g, p, ctx, eff):
    """Reveal the top card; while it matches put it into your hand and
    repeat; else put it on the top or bottom (Sisu - Uniting Dragon)."""
    pl = g.players[p]
    while pl.deck:
        top = pl.deck[-1]
        if _card_matches(top, eff.get("filter")):
            pl.hand.append(pl.deck.pop())
            continue
        if _card_value(g, p, top) < 2:
            pl.deck.insert(0, pl.deck.pop())
        break


@effect("opponents_mill")
def _opponents_mill(g, p, ctx, eff):
    """Each opponent puts the top N cards of their deck into their discard
    (A Very Merry Unbirthday, Mad Hatter's Teapot)."""
    for q in _opp_players(g, p, ctx, "each"):
        pl = g.players[q]
        cards = [pl.deck.pop() for _ in range(min(eff.get("amount", 1), len(pl.deck)))]
        pl.discard.extend(cards)
        if cards:
            dispatch_self_mill(g, q, cards)


@effect("hand_to_bottom")
def _hand_to_bottom(g, p, ctx, eff):
    """Put all the cards in your hand on the bottom of your deck (Genie -
    Wonderful Trickster)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        pl.deck.insert(0, c)


@effect("name_and_reveal_ink")
def _name_and_reveal_ink(g, p, ctx, eff):
    """Name a card, reveal the top card; if it's the named card, put it into
    your inkwell facedown and exerted (Merlin - Clever Clairvoyant). Names
    the most common card left in the deck."""
    pl = g.players[p]
    if not pl.deck:
        return
    counts = {}
    for c in pl.deck:
        counts[c.name] = counts.get(c.name, 0) + 1
    named_ = max(counts, key=lambda n: counts[n])
    if pl.deck[-1].name == named_:
        _ink_facedown(g, p, pl.deck.pop())


@effect("draw_discard_per_other")
def _draw_discard_per_other(g, p, ctx, eff):
    """Draw a card for each other character you have in play, then choose
    and discard that many (Tramp - Street-Smart Dog)."""
    me = _src(ctx)
    n = sum(1 for c in g.my_chars(p) if c.uid != getattr(me, "uid", None))
    if not n:
        return
    g.draw(p, n)
    for _ in range(min(n, len(g.players[p].hand))):
        c = A._worst_hand_card(g, p)
        g.players[p].hand.remove(c)
        g.discard_card(p, c)


@effect("each_player_discard")
def _each_player_discard(g, p, ctx, eff):
    """Each player chooses and discards N cards (Kuzco - Panicked Llama)."""
    for q in g.seat_order(p):
        if q != p and (discard_protected(g, q) or discard_protected_always(g, q)):
            continue
        for _ in range(min(eff.get("amount", 1), len(g.players[q].hand))):
            c = A._worst_hand_card(g, q)
            g.players[q].hand.remove(c)
            g.discard_card(q, c)


@effect("bottom_opp_discard_lore")
def _bottom_opp_discard_lore(g, p, ctx, eff):
    """Choose 3 cards from chosen opponent's discard and put them on the
    bottom of their deck to gain 3 lore; 4 if any were Princesses (The
    Queen - Jealous Beauty)."""
    q = g.target_opponent(p)
    if q is None:
        return
    pl = g.players[q]
    n = eff.get("count", 3)
    if len(pl.discard) < n:
        return
    pick = sorted(pl.discard, key=lambda c: (
        c.is_character and "Princess" in c.classifications, c.cost), reverse=True)[:n]
    for c in pick:
        pl.discard.remove(c)
        pl.deck.insert(0, c)
    princess = any(c.is_character and "Princess" in c.classifications for c in pick)
    g.gain_lore(p, eff.get("amount_if", 4) if princess else eff.get("amount", 3),
                "discard to bottom")


@effect("discard_own_hand")
def _discard_own_hand(g, p, ctx, eff):
    """Discard your hand (Shere Khan - Infamous Tiger)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        g.discard_card(p, c)


@effect("opponents_discard_random")
def _opponents_discard_random(g, p, ctx, eff):
    for q in _opp_players(g, p, ctx, "each"):
        if discard_protected(g, q) or discard_protected_always(g, q):
            continue
        hand = g.players[q].hand
        if hand:
            c = hand[g.rng.randrange(len(hand))]
            hand.remove(c)
            g.discard_card(q, c)


@effect("bottom_items_lore")
def _bottom_items_lore(g, p, ctx, eff):
    """Put up to N item cards from your discard on the bottom of your deck to
    gain 1 lore for each (Belle - Mechanic Extraordinaire)."""
    pl = g.players[p]
    items = [c for c in pl.discard if c.is_item][:eff.get("count", 3)]
    for c in items:
        pl.discard.remove(c)
        pl.deck.insert(0, c)
    if items:
        g.gain_lore(p, len(items), "items to bottom")


@effect("look_n_one_top")
def _look_n_one_top(g, p, ctx, eff):
    """Look at the top N of your deck; one on top, the rest on the bottom
    (Water Has Memory)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    if not n:
        return
    looked = sorted([pl.deck.pop() for _ in range(n)],
                    key=lambda c: _card_value(g, p, c))
    best = looked.pop()
    for c in looked:
        pl.deck.insert(0, c)
    pl.deck.append(best)


@effect("opp_bottom_own_then_draw")
def _opp_bottom_own_then_draw(g, p, ctx, eff):
    """Each opponent chooses one of their characters and puts it on the bottom
    of their deck; then each opponent may draw a card (Kuzco - Impulsive
    Llama)."""
    for q in _opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(q))
        if pool:
            c = min(pool, key=lambda c: (g.eff_lore(c), c.card.cost))
            g.chars.pop(c.uid, None)
            g.players[q].deck.insert(0, c.card)
            g.players[q].discard.extend(list(c.under) + list(c.boosted))
        g.draw(q, 1)


@effect("draw_discard_play_class")
def _draw_discard_play_class(g, p, ctx, eff):
    """Draw a card, then choose and discard a card; if it's a matching
    character card, you may play it for free (Jafar - High Sultan of
    Lorcana: an Illusion)."""
    pl = g.players[p]
    g.draw(p, 1)
    if not pl.hand:
        return
    hits = [c for c in pl.hand if _card_matches(c, eff.get("filter"))]
    c = max(hits, key=lambda c: c.cost) if hits else A._worst_hand_card(g, p)
    pl.hand.remove(c)
    g.discard_card(p, c)
    if hits and c in pl.discard:
        pl.discard.remove(c)
        g._play_card(p, c, {}, free=True)


@effect("discard_items_lore")
def _discard_items_lore(g, p, ctx, eff):
    """Choose and discard any number of item cards to gain 1 lore for each
    (Geppetto - Skilled Craftsman). Discards items it can't afford soon."""
    pl = g.players[p]
    items = [c for c in pl.hand if c.is_item
             and (c.cost > pl.ink_total + 1 or len(pl.hand) > 4)]
    for c in items:
        pl.hand.remove(c)
        g.discard_card(p, c)
    if items:
        g.gain_lore(p, len(items), "item cards discarded")


@effect("top_to_hand_or_bottom")
def _top_to_hand_or_bottom(g, p, ctx, eff):
    """Look at the top card; if it matches, put it into your hand, otherwise
    on the bottom (Television Set)."""
    pl = g.players[p]
    if not pl.deck:
        return
    c = pl.deck.pop()
    if _card_matches(c, eff.get("filter")):
        pl.hand.append(c)
    else:
        pl.deck.insert(0, c)


@effect("look_top_named_under")
def _eff_look_top_named_under(g, p, ctx, eff):
    """Look at the top N; put every character card with this name facedown
    under the source, the rest on the bottom (Madam Mim - Filling the Whole
    Shop GROWING SPITE). Always: more cards under her are never worse."""
    me = ctx.get("source")
    if me is None or not _obj_is_char(me):
        return
    pl = g.players[p]
    looked = [pl.deck.pop() for _ in range(min(eff.get("count", 4), len(pl.deck)))]
    hits = [c for c in looked if c.is_character and c.base_name == eff["name"]]
    for c in looked:
        if c not in hits:
            pl.deck.insert(0, c)
    for c in hits:
        _under_pile(me).append(c)
        note_card_under(g, p, me)
        dispatch_card_under(g, p, me, False)
    g.emit(f"schema: puts {len(hits)} card(s) under {me.card.base_name}")


@effect("each_hand_to_n")
def _eff_each_hand_to_n(g, p, ctx, eff):
    """Each player with more than N cards in hand chooses and discards down
    to N (Shere Khan - Ruthless Tycoon ARTIFICIAL SCARCITY)."""
    for q in g.seat_order(p):
        if q != p and (discard_protected(g, q) or discard_protected_always(g, q)):
            continue
        _eff_hand_to_n(g, p, dict(ctx, turn_player=q),
                       {"count": eff.get("count", 3), "no_draw": True})


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
from ... import abilities as A  # noqa: E402
