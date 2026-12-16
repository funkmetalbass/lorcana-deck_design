"""Effects that gain, lose or drain lore.
"""
from ..tables import effect
from ..core import _opp_players, _src, apply_effect
from ..statics import lore_protected
from ..conditions import _cards_under
from .common import _return_own


@effect("gain_lore")
def _eff_gain_lore(g, p, ctx, eff):
    g.gain_lore(p, eff.get("amount", 1), f"{ctx.get('card').base_name} (schema)")


@effect("gain_lore_equal_to_exerted")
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


@effect("opponent_lose_lore")
def _eff_opponent_lose_lore(g, p, ctx, eff):
    for opp in _opp_players(g, p, ctx, "each"):
        if legacy.lore_protected(g, opp):         # Koda - Talkative Cub
            continue
        amt = min(eff.get("amount", 1), g.players[opp].lore)
        if amt:
            g.players[opp].lore -= amt
            g.emit(f"schema: P{opp} loses {amt} lore")


@effect("gain_lore_equal_strength")
def _eff_gain_lore_equal_strength(g, p, ctx, eff):
    """Gain lore equal to this character's Strength, capped
    (Mulan - Resourceful Recruit)."""
    ch = ctx.get("char")
    if ch is None:
        return
    amount = min(g.eff_strength(ch), eff.get("max", 99))
    if amount > 0:
        g.gain_lore(p, amount)


@effect("opponent_lose_lore_per_damage")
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


@effect("drain_then_draw_per_lore")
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


@effect("each_player_gain_lore")
def _eff_each_player_gain_lore(g, p, ctx, eff):
    """Each player gains N lore, the active player first (I2I)."""
    n = eff.get("amount", 1)
    for who in g.seat_order(p):
        g.gain_lore(who, n)
        if g.winner is not None:
            return


@effect("gain_lore_healed")
def _eff_gain_lore_healed(g, p, ctx, eff):
    """Gain 1 lore for each 1 damage removed (Isabela Madrigal - Caring
    Cultivator DO NO WRONG)."""
    n = ctx.get("healed", 0)
    if n:
        g.gain_lore(p, n, "DO NO WRONG")


@effect("lore_from_discard_bottom")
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


@effect("lore_to_char_with_under")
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


@effect("gain_lore_count")
def _gain_lore_count(g, p, ctx, eff):
    """Gain N lore for each X (Pack Tactics: damaged opposing character)."""
    per = eff.get("per")
    if per == "opposing_damaged":
        n = sum(1 for c in g.opp_chars(p) if c.damage > 0)
    elif per == "your_characters":
        n = len(list(g.my_chars(p)))
    elif per == "own_undamaged_other":
        me = _src(ctx)
        n = sum(1 for c in g.my_chars(p) if c.damage == 0
                and c.uid != getattr(me, "uid", None))
    elif per == "self_damage":
        me = _src(ctx)
        n = getattr(me, "damage", 0) or 0
    elif per == "own_damaged_other":
        me = _src(ctx)
        n = sum(1 for c in g.my_chars(p) if c.damage > 0
                and (me is None or c.uid != getattr(me, "uid", None)))
    elif per == "your_classification":
        n = sum(1 for c in g.my_chars(p)
                if S.has_classification(g, c, eff.get("classification")))
    else:
        n = 0
    n *= eff.get("amount", 1)
    if n:
        g.gain_lore(p, n, "count")


@effect("drain_if_ahead")
def _drain_if_ahead(g, p, ctx, eff):
    """Each opponent with more lore than you loses N (Lady Tremaine -
    Overbearing Matriarch)."""
    me = g.players[p].lore
    for q in g.opponents(p):
        if lore_protected(g, q):
            continue
        if g.players[q].lore > me:
            amt = min(eff.get("amount", 1), g.players[q].lore)
            g.players[q].lore -= amt
            g.emit(f"schema: P{q} loses {amt} lore")


@effect("gain_lore_item_cost")
def _gain_lore_item_cost(g, p, ctx, eff):
    """Gain lore equal to the cost of one of your items in play (Magica De
    Spell - The Midas Touch). Picks the costliest."""
    if g.items[p]:
        n = max(i.card.cost for i in g.items[p])
        if n:
            g.gain_lore(p, n, "item cost")


@effect("gain_lore_loc")
def _gain_lore_loc(g, p, ctx, eff):
    """Gain lore equal to the Lore of the location just moved to (Peter Pan -
    Lost Boy Leader)."""
    loc = ctx.get("loc")
    if loc is not None:
        n = g.loc_lore(loc)
        if n:
            g.gain_lore(p, n, "location's Lore")


@effect("gain_lore_best_char")
def _gain_lore_best_char(g, p, ctx, eff):
    """Choose a character of yours and gain lore equal to their Lore (Lucky
    Dime)."""
    pool = list(g.my_chars(p))
    if pool:
        n = max(g.eff_lore(c) for c in pool)
        if n:
            g.gain_lore(p, n, "character's Lore")


@effect("gain_lore_by_attacker_strength")
def _gain_lore_by_attacker_strength(g, p, ctx, eff):
    """Snuggly Duckling: 1 lore for a challenger with 3+ Strength, 3 with
    6+."""
    ch = ctx.get("char")
    if ch is None:
        return
    s_ = g.eff_strength(ch)
    if s_ >= 6:
        g.gain_lore(p, 3, "ROUTINE RUCKUS")
    elif s_ >= 3:
        g.gain_lore(p, 1, "ROUTINE RUCKUS")


@effect("lore_from_other_then_return")
def _lore_from_other_then_return(g, p, ctx, eff):
    """Gain lore equal to the Lore of chosen other character of yours, then
    return that character to your hand (Camilo Madrigal - Family Copycat).
    Picks the highest Lore, cheapest to replay."""
    me = _src(ctx)
    pool = [c for c in g.my_chars(p) if me is None or c.uid != getattr(me, "uid", None)]
    if not pool:
        return
    c = max(pool, key=lambda c: (g.eff_lore(c), -c.card.cost))
    n = g.eff_lore(c)
    if n:
        g.gain_lore(p, n, "copied Lore")
    _return_own(g, p, c)


@effect("gain_lore_tiers")
def _gain_lore_tiers(g, p, ctx, eff):
    """Maximus - Team Champion: 2 lore with a 5+ Strength character, 5 with a
    10+ one."""
    s_ = max((g.eff_strength(c) for c in g.my_chars(p)), default=0)
    for need, amt in sorted(eff.get("tiers", [[5, 2], [10, 5]]), reverse=True):
        if s_ >= need:
            g.gain_lore(p, amt, "tiers")
            return


@effect("drain_gain")
def _drain_gain(g, p, ctx, eff):
    """Each opponent loses N lore and you gain the lore lost (The Sword
    Released)."""
    lost = 0
    for q in S._opp_players(g, p, ctx, "each"):
        if lore_protected(g, q):
            continue
        amt = min(eff.get("amount", 1), g.players[q].lore)
        g.players[q].lore -= amt
        lost += amt
    if lost:
        g.gain_lore(p, lost, "lore lost")


@effect("gain_lore_opp_damage")
def _gain_lore_opp_damage(g, p, ctx, eff):
    """Gain lore equal to the damage on chosen opposing character (Go Go
    Tomago - Darting Dynamo)."""
    tgt = A._best_opp_char(g, p, key=lambda c: c.damage)
    if tgt is not None and tgt.damage:
        g.gain_lore(p, tgt.damage, "damage on chosen character")


@effect("gain_lore_opp_lore")
def _gain_lore_opp_lore(g, p, ctx, eff):
    """Gain lore equal to the Lore of chosen opposing character (Abu -
    Illusory Pachyderm)."""
    tgt = A._best_opp_char(g, p)
    if tgt is not None and g.eff_lore(tgt):
        g.gain_lore(p, g.eff_lore(tgt), "opposing character's Lore")


@effect("lore_then_banish")
def _lore_then_banish(g, p, ctx, eff):
    """Gain lore equal to the damage on chosen character, then banish them
    (Most Everyone's Mad Here). The most damaged opposing character."""
    tgt = A._best_opp_char(g, p, key=lambda c: (c.damage, g.eff_lore(c)))
    if tgt is None:
        return
    if tgt.damage:
        g.gain_lore(p, tgt.damage, "damage on chosen character")
    g.banish_char(tgt, cause="effect")


# Bound at the bottom: these modules import schema themselves.
from ... import abilities as A  # noqa: E402
from ... import legacy  # noqa: E402
from ... import schema as S  # noqa: E402
