"""Effects that play cards (from hand, discard, deck or inkwell, often for
free), change costs, or shift.
"""
from ..tables import effect
from ..core import _card_matches, _src
from .common import _move_char_to


@effect("cost_reduce")
def _eff_cost_reduce(g, p, ctx, eff):
    g.discounts.append({"owner": p, "amount": eff.get("amount", 1),
                        "filt": eff.get("filter", "character")})


@effect("play_from_discard")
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
    g._play_card(p, pick, {}, free=True, from_hand=False)


@effect("play_from_hand_free")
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


@effect("play_from_discard_then_bottom")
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
    g._play_card(p, pick, {}, free=True, from_hand=False)
    # actions resolve into the discard; move it to the bottom instead
    if pick in pl.discard:
        pl.discard.remove(pick)
        pl.deck.insert(0, pick)


@effect("play_self_from_discard")
def _eff_play_self_from_discard(g, p, ctx, eff):
    """Play the card in ctx from your discard (Mother Gothel MUMMY'S BACK).
    Costs are paid normally unless the entry says otherwise; "exerted": it
    enters play exerted (Hydra - Many-Headed Monster REGROW)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card is None or card not in pl.discard:
        return
    free = bool(eff.get("free"))
    if not free and g.play_cost(p, card) > pl.ink_ready:
        return
    pl.discard.remove(card)
    g.emit(f"schema: plays {card.name} from discard")
    g._play_card(p, card, {"exerted": True} if eff.get("exerted") else {},
                 free=free, from_hand=False)


@effect("play_same_name_free")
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


@effect("allow_play_from_discard")
def _eff_allow_play_from_discard(g, p, ctx, eff):
    """Remember Me: for the rest of this turn you may play characters from
    your discard (engine.legal_actions exposes them as "play_discard")."""
    g.turn_flags.add(("play_from_discard", p))
    g.emit("schema: may play characters from discard this turn")


@effect("on_milled_play_self")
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
    g._play_card(p, card, {}, free=True, from_hand=False)


@effect("cost_reduce_name_pair")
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


@effect("play_location_free")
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
    g._play_card(p, c, {}, free=True, from_hand=zone == "hand")
    loc = next((l for l in g.my_locs(p) if l.card is c), None)
    if loc is None:
        return
    for uid in list(getattr(g, "singers", []) or []):
        ch = g.chars.get(uid)
        if ch is not None and abilities.can_move_to_locations(g, ch):
            _move_char_to(g, ch, loc, "(singer)")


@effect("shift_discount")
def _eff_shift_discount(g, p, ctx, eff):
    """You pay N less for the next character you shift this turn
    (Mrs. Incredible - Created by the Vine TORRENT)."""
    g.discounts.append({"owner": p, "amount": eff.get("amount", 1),
                        "filt": "shift"})


@effect("shift_from_discard")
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
    g._play_card(p, c, pd, free=True, from_hand=False)


@effect("play_char_free")
def _eff_play_char_free(g, p, ctx, eff):
    """Play a character from hand for free (Mickey Mouse - Trumpeter).
    The costliest one."""
    _eff_play_from_hand_free(g, p, ctx, {"filter": {"card_type": "character"}})


@effect("cost_reduce_per")
def _cost_reduce_per(g, p, ctx, eff):
    """'You pay N less for the next <type> you play this turn', N counted
    now (Zero to Hero: the characters you have in play)."""
    per = eff.get("per")
    if per == "your_characters":
        n = len(list(g.my_chars(p)))
    else:
        n = 0
    n *= eff.get("amount", 1)
    if n > 0:
        g.discounts.append({"owner": p, "amount": n,
                            "filt": eff.get("filter", "character")})


@effect("replay_sung_song")
def _replay_sung_song(g, p, ctx, eff):
    """Play the song this character just sang again from your discard for
    free, then put it on the bottom of your deck (Ursula - Deceiver of
    All)."""
    song = ctx.get("song")
    pl = g.players[p]
    if song is None or song not in pl.discard:
        return
    pl.discard.remove(song)
    g.emit(f"schema: plays {song.name} again from discard")
    g._play_card(p, song, {}, free=True, from_hand=False)
    if song in pl.discard:
        pl.discard.remove(song)
        pl.deck.insert(0, song)


@effect("play_item_free_hand_or_discard")
def _play_item_free_hand_or_discard(g, p, ctx, eff):
    """Play an item from your hand or discard with cost N or less for free,
    exerted (Prince John - Gold Lover)."""
    pl = g.players[p]
    cap = eff.get("max_cost", 5)
    pool = [(c, "hand") for c in pl.hand if c.is_item and c.cost <= cap] + \
        [(c, "discard") for c in pl.discard if c.is_item and c.cost <= cap]
    if not pool:
        return
    c, zone = max(pool, key=lambda t: t[0].cost)
    if zone == "discard":
        pl.discard.remove(c)
    g._play_card(p, c, {}, free=True, from_hand=zone == "hand")
    obj = next((i for i in g.items[p] if i.card is c), None)
    if obj is not None:
        obj.exerted = True


@effect("play_same_name_as_self")
def _play_same_name_as_self(g, p, ctx, eff):
    """Play a character with the same name as this character for free
    (Bad-Anon - Villain Support Center's granted ability)."""
    me = _src(ctx)
    if me is None:
        return
    pool = [c for c in g.players[p].hand if c.is_character
            and c.base_name == me.card.base_name]
    if pool:
        g._play_card(p, max(pool, key=lambda c: c.cost), {}, free=True)


@effect("play_self_from_discard_exerted")
def _play_self_from_discard_exerted(g, p, ctx, eff):
    """Play this card from your discard; it enters play exerted (Lilo -
    Escape Artist)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card not in pl.discard:
        return
    pl.discard.remove(card)
    g._play_card(p, card, {"exerted": True}, from_hand=False) \
        if pl.ink_ready >= g.play_cost(p, card) else pl.discard.append(card)


@effect("play_from_inkwell")
def _play_from_inkwell(g, p, ctx, eff):
    """Look at the cards in your inkwell; you may play a matching card from
    there for free (Pongo - Dear Old Dad: a Puppy character)."""
    pl = g.players[p]
    pool = [c for c in pl.ink_cards if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    pl.ink_cards.remove(c)
    pl.ink_total -= 1
    if pl.ink_well > pl.ink_total:
        pl.ink_well = pl.ink_total
    g._play_card(p, c, {}, free=True, from_hand=False)


@effect("each_play_char_free")
def _each_play_char_free(g, p, ctx, eff):
    """Each player may reveal a character card from their hand and play it
    for free (The Return of Hercules). Each plays their costliest."""
    for q in g.seat_order(p):
        pool = [c for c in g.players[q].hand if c.is_character]
        if pool:
            c = max(pool, key=lambda c: c.cost)
            g._play_card(q, c, {}, free=True)
            if g.winner is not None:
                return


@effect("play_or_shift_free")
def _eff_play_or_shift_free(g, p, ctx, eff):
    """Play or shift a matching character from your hand for free (Scar -
    Undisputed Ruler DEMAND RESPECT). Heuristic: the most expensive one;
    shifted if that upgrades a cheaper character that can still act this
    turn, else played as a new body."""
    pl = g.players[p]
    pool = [c for c in pl.hand if c.is_character
            and _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    pick = max(pool, key=lambda c: c.cost)
    params = {}
    for opt in abilities.play_param_options(g, p, pick):
        pd = dict(opt)
        base = g.chars.get(pd.get("shift"))
        if base is None or pd.get("drop_shift") or pd.get("alt_shift") \
                or pd.get("discard_shift") or pd.get("temporary"):
            continue
        if not base.exerted and g.is_dry(base) and base.card.cost < pick.cost:
            params = pd
            break
    g.emit(f"schema: {'shifts' if params else 'plays'} {pick.name} (free)")
    g._play_card(p, pick, params, free=True)


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
