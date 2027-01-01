"""Effects that deal, put, move or remove damage, heal, and banish.
"""
from ..tables import effect
from ..entries import entries_for
from ..core import (
    _char_matches, _matches, _obj_is_char, _opp_players, _resolve_target,
    _src, apply_effect, check_condition, has_classification,
)
from ..statics import item_has_ward
from ..dispatch import _ink_facedown


@effect("deal_damage")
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


@effect("banish_all")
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


@effect("banish_location")
def _eff_banish_location(g, p, ctx, eff):
    """Banish chosen opposing location (Battering Ram BREAK THROUGH)."""
    locs = list(g.opp_locs(p))
    if not locs:
        return
    tgt = max(locs, key=lambda l: (g.loc_lore(l), l.card.cost))
    g.emit(f"schema: banishes location {tgt.card.base_name}")
    g.banish_loc(tgt)


@effect("opponent_banish_own")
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


@effect("banish_chosen")
def _eff_banish_chosen(g, p, ctx, eff):
    """Banish a chosen opposing character (Dragon Fire)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.emit(f"schema: banishes {tgt.card.base_name}(P{tgt.owner})")
    g.banish_char(tgt, cause="effect")


@effect("banish_target")
def _eff_banish_target(g, p, ctx, eff):
    """Banish the character carried in ctx (the challenger, for
    Kuzco NO TOUCHY!)."""
    tgt = ctx.get("char")
    if tgt is None or tgt.uid not in g.chars:
        return
    g.emit(f"schema: banishes {tgt.card.base_name}(P{tgt.owner})")
    g.banish_char(tgt, cause="effect")


@effect("damage_conditional")
def _eff_damage_conditional(g, p, ctx, eff):
    """Deal N damage, or M instead when a condition holds
    (Helga Sinclair - Prepared for Anything)."""
    amount = eff.get("amount", 1)
    if check_condition(g, p, ctx, eff.get("upgrade_if")):
        amount = eff.get("upgraded_amount", amount)
    apply_effect(g, p, ctx, {"type": "deal_damage", "amount": amount,
                             "target": eff.get("target", "chosen_opposing"),
                             "filter": eff.get("filter")})


@effect("banish_same_name")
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


@effect("damage_counter_each_opposing")
def _eff_damage_counter_each_opposing(g, p, ctx, eff):
    """Put N damage counters on every opposing character (Bellwether
    VENDETTA). Counters are not damage dealt, so Resist does not apply."""
    n = eff.get("amount", 1)
    for c in list(g.opp_chars(p)):
        if c.uid in g.chars:
            g.deal_damage(c, n, apply_resist=False)
            if g.winner is not None:
                return


@effect("damage_each")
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


@effect("banish_all_locations")
def _eff_banish_all_locations(g, p, ctx, eff):
    for loc in list(g.locs.values()):
        g.banish_loc(loc)


@effect("banish_item")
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


@effect("deal_damage_multi")
def _eff_deal_damage_multi(g, p, ctx, eff):
    """Deal N damage to up to COUNT different chosen characters
    (Robin Hood EXPERT SHOT). "Up to" tolerates fewer targets."""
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


@effect("banish_all_items")
def _eff_banish_all_items(g, p, ctx, eff):
    """Banish every item in play, both sides (I Find 'Em, I Flatten 'Em)."""
    n = 0
    for who in range(g.n):
        for it in list(g.items[who]):
            g.banish_item(it)
            n += 1
    g.emit(f"schema: banishes {n} item(s)")


@effect("banish_up_to_source_strength")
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


@effect("move_damage_to_other_location")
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


@effect("mirror_damage")
def _eff_mirror_damage(g, p, ctx, eff):
    """Deal the damage just dealt to up to N other chosen characters
    (Mulan - Elite Archer). The amount comes from ctx, so it tracks whatever
    was actually dealt rather than a fixed number."""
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


@effect("banish_own_record_name")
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


@effect("banish_own_to_draw")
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


@effect("banish_own_then")
def _eff_banish_own_then(g, p, ctx, eff):
    """Banish another of your characters; if you do, run a follow-on effect
    (Sid Phillips PLAYTIME'S OVER). "prefer": a classification whose banish
    is worth 2 lore more (Lyle Tiberius Rourke - In It for Himself)."""
    me = ctx.get("char")
    pool = [c for c in g.my_chars(p)
            if (me is None or c.uid != me.uid)
            and _char_matches(g, c, eff.get("filter"))]
    if not pool:
        return
    prefer = eff.get("prefer")
    victim = min(pool, key=lambda c: (
        g.eff_lore(c) - (2 if prefer in c.card.classifications else 0),
        g.eff_strength(c), c.card.cost))
    ctx["banished_card"] = victim.card
    g.emit(f"schema: banishes own {victim.card.base_name}")
    g.banish_char(victim, cause="effect")
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


@effect("banish_up_to_total_strength")
def _eff_banish_up_to_total_strength(g, p, ctx, eff):
    """Banish any number of chosen opposing characters whose total Strength
    is at most N (The Leviathan). Greedy: take the strongest that still
    fits, which maximises what is removed."""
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


@effect("move_damage")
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


@effect("damage_own_chosen")
def _eff_damage_own_chosen(g, p, ctx, eff):
    """Deal N damage to chosen character of yours, as a drawback (Cruella De
    Vil - Furious Shopper). Heuristic: one that survives it with the most
    Willpower to spare; if none does, the one worth least."""
    mine = list(g.my_chars(p))
    if not mine:
        return
    n = eff.get("amount", 1)
    left = {c.uid: g.eff_willpower(c) - c.damage - n for c in mine}
    tgt = max(mine, key=lambda c: (left[c.uid] > 0, left[c.uid])
              if left[c.uid] > 0 else (False, -g.eff_lore(c) * 10 - c.card.cost))
    g.deal_damage(tgt, n)


@effect("move_own_damage_to_opposing")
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


@effect("heal_chosen")
def _eff_heal_chosen(g, p, ctx, eff):
    """Remove up to N damage from chosen character (Judy Hopps - Helpful
    Officer). Heuristic: your most-damaged character."""
    pool = [c for c in g.my_chars(p) if c.damage > 0
            and _char_matches(g, c, eff.get("filter"))]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (c.damage, g.eff_lore(c)))
    g.remove_damage(tgt, eff.get("amount", 2))


@effect("move_damage_to_opposing")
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


@effect("banish_own_item_then")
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


@effect("self_ping_draw")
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


@effect("banish_item_then_ink")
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


@effect("damage_more_if_damaged")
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


@effect("heal_many_for_lore")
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


@effect("heal_then")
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


@effect("banish_self")
def _eff_banish_self(g, p, ctx, eff):
    me = ctx.get("source") if _obj_is_char(ctx.get("source")) else ctx.get("char")
    if me is not None and me.uid in g.chars:
        g.emit(f"schema: {me.card.base_name} banishes itself")
        g.banish_char(me, cause="effect")


@effect("banish_chosen_class")
def _eff_banish_chosen_class(g, p, ctx, eff):
    """Banish chosen character of a classification (The Weedwhacker
    CLEAR-CUT: Vineling)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: has_classification(gg, c, eff.get("classification")))
    if tgt is not None:
        g.banish_char(tgt, cause="effect")


@effect("heal_self_or_chosen")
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


@effect("banish_self_item_then")
def _eff_banish_self_item_then(g, p, ctx, eff):
    """Banish this item; then run a follow-up (Safety Rope PACK IT UP)."""
    src = ctx.get("source")
    if src is None or src not in g.items[p]:
        return
    g.banish_item(src)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("damage_each_own_other")
def _eff_damage_each_own_other(g, p, ctx, eff):
    """Deal N damage to each of your other characters (Pepa Madrigal -
    Calm Before the Storm STORMY WEATHER)."""
    me = ctx.get("char")
    for c in list(g.my_chars(p)):
        if me is not None and c.uid == me.uid:
            continue
        if c.uid in g.chars:
            g.deal_damage(c, eff.get("amount", 1))


@effect("casa_heal")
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


@effect("heal_then_discount")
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


@effect("heal_each_own")
def _eff_heal_each_own(g, p, ctx, eff):
    """Remove up to N damage from each of your characters (Piglet - Cocoa
    Maker SPECIAL RECIPE)."""
    for c in list(g.my_chars(p)):
        if c.damage:
            g.remove_damage(c, eff.get("amount", 2))


@effect("banish_then_opp_reveal")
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
            g._play_card(q, c, {}, free=True, from_hand=False)
        else:
            pl.deck.insert(0, c)


@effect("heal_then_draw_per")
def _heal_then_draw_per(g, p, ctx, eff):
    """Remove up to N damage from one of your characters; draw a card for
    each 1 damage removed (Rapunzel - Gifted with Healing)."""
    pool = [c for c in g.my_chars(p) if c.damage > 0
            and _char_matches(g, c, eff.get("filter"))]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (min(c.damage, eff.get("amount", 3)),
                                   g.eff_lore(c)))
    n = g.remove_damage(tgt, eff.get("amount", 3))
    if n and eff.get("draw_per", True):
        g.draw(p, n)


@effect("heal_each_filtered")
def _heal_each_filtered(g, p, ctx, eff):
    """Remove up to N damage from each of your characters matching a filter
    (Goofy - Musketeer: each of your Musketeer characters)."""
    for c in list(g.my_chars(p)):
        if c.damage and _matches(g, c, eff.get("filter")):
            g.remove_damage(c, eff.get("amount", 2))


@effect("self_damage_then")
def _self_damage_then(g, p, ctx, eff):
    """Deal N damage to chosen character of yours to run 'then' (Teeth and
    Ambitions). Heuristic: a character that survives it, least valuable
    first; else your least valuable."""
    n = eff.get("amount", 2)
    me = _src(ctx)
    pool = [c for c in g.my_chars(p)
            if not (eff.get("exclude_self") and c.uid == getattr(me, "uid", None))]
    if not pool:
        return
    safe = [c for c in pool if g.eff_willpower(c) - c.damage > n]
    c = min(safe or pool, key=lambda c: (g.eff_lore(c), c.card.cost))
    ctx.setdefault("damaged_uids", set()).add(c.uid)
    g.deal_damage(c, n)
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


@effect("heal_source")
def _heal_source(g, p, ctx, eff):
    """Remove up to N damage from the ability's own character, also from a
    watcher (King Louie - Jungle VIP)."""
    me = _src(ctx)
    if me is not None and _obj_is_char(me) and me.uid in g.chars:
        g.remove_damage(me, eff.get("amount", 1))


@effect("heal_multi")
def _heal_multi(g, p, ctx, eff):
    """Remove N damage each from up to M chosen characters (Gumbo Pot)."""
    pool = sorted([c for c in g.my_chars(p) if c.damage > 0],
                  key=lambda c: (g.eff_lore(c), c.damage), reverse=True)
    for c in pool[:eff.get("count", 2)]:
        g.remove_damage(c, eff.get("amount", 1))


@effect("heal_location")
def _heal_location(g, p, ctx, eff):
    """Remove up to N damage from chosen location of yours (Quick Patch)."""
    locs = [l for l in g.my_locs(p) if l.damage > 0]
    if locs:
        l = max(locs, key=lambda l: l.damage)
        l.damage = max(0, l.damage - eff.get("amount", 2))


@effect("banish_source_then")
def _banish_source_then(g, p, ctx, eff):
    """Banish this character to run 'then' (Chernabog's Followers)."""
    me = _src(ctx)
    if me is None or not _obj_is_char(me) or me.uid not in g.chars:
        return
    g.banish_char(me, cause="effect")
    if eff.get("then") and g.winner is None:
        apply_effect(g, p, ctx, eff["then"])


@effect("deal_damage_ctx_amount")
def _deal_damage_ctx_amount(g, p, ctx, eff):
    """Deal damage equal to the damage just dealt (Hydra - Deadly Serpent)."""
    n = ctx.get("damage_amount", 0)
    if n > 0:
        hit = ctx.get("char")
        tgt = A._best_opp_char(
            g, p, cond=lambda gg, c: not (eff.get("exclude_triggering")
                                          and hit is not None and c.uid == hit.uid))
        if tgt is not None:
            g.deal_damage(tgt, n)


@effect("divebomb")
def _divebomb(g, p, ctx, eff):
    """Banish one of your Reckless characters to banish chosen character with
    less Strength (Divebomb). Heuristic: the pairing that removes the most
    valuable opposing character for the cheapest of yours."""
    best = None
    for mine_ in g.my_chars(p):
        if not A.has_reckless(g, mine_):
            continue
        s = g.eff_strength(mine_)
        tgt = A._best_opp_char(g, p, cond=lambda gg, c: gg.eff_strength(c) < s,
                               notify=False)
        if tgt is None:
            continue
        key = (g.eff_lore(tgt) + tgt.card.cost, -mine_.card.cost)
        if best is None or key > best[0]:
            best = (key, mine_)
    if best is None:
        return
    s = g.eff_strength(best[1])
    g.banish_char(best[1], cause="effect")
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: gg.eff_strength(c) < s)
    if tgt is not None:
        g.banish_char(tgt, cause="effect")


@effect("damage_char_or_loc")
def _damage_char_or_loc(g, p, ctx, eff):
    """Deal N damage to chosen character or location (And Then Along Came
    Zeus, Ba-Boom!). Heuristic: a character it banishes, else a location it
    banishes, else the best character, else the best location."""
    n = eff.get("amount", 2)

    def dies(c):
        return g.eff_willpower(c) - c.damage <= max(0, n - g.eff_resist(c))
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: dies(c), notify=False)
    if tgt is not None:
        tgt = A._best_opp_char(g, p, cond=lambda gg, c: dies(c))
        g.deal_damage(tgt, n)
        return
    locs = list(g.opp_locs(p))
    kill = [l for l in locs if g.eff_loc_willpower(l) - l.damage <= n]
    if kill:
        g.damage_loc(max(kill, key=lambda l: g.loc_lore(l)), n)
        return
    tgt = A._best_opp_char(g, p)
    if tgt is not None:
        g.deal_damage(tgt, n)
    elif locs:
        g.damage_loc(max(locs, key=lambda l: g.loc_lore(l)), n)


@effect("banish_loc_or_item")
def _banish_loc_or_item(g, p, ctx, eff):
    """Banish chosen location or item (Rise of the Titans). Heuristic: the
    costliest opposing one."""
    cands = [("loc", l) for l in g.opp_locs(p)] + \
        [("item", i) for q in g.opponents(p) for i in g.items[q]
         if not item_has_ward(g, i)]
    if not cands:
        return
    kind, obj = max(cands, key=lambda t: t[1].card.cost)
    if kind == "loc":
        g.banish_loc(obj)
    else:
        g.banish_item(obj)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("damage_damaged_char_or_loc")
def _damage_damaged_char_or_loc(g, p, ctx, eff):
    """Deal N damage to chosen damaged character or location (Robin's
    Bow)."""
    n = eff.get("amount", 1)
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: c.damage > 0)
    if tgt is not None:
        g.deal_damage(tgt, n)
        return
    locs = list(g.opp_locs(p))
    if locs:
        g.damage_loc(max(locs, key=lambda l: (l.damage, g.loc_lore(l))), n)


@effect("punisher")
def _punisher(g, p, ctx, eff):
    """Each opponent may choose and discard a card; for each who doesn't,
    you gain lore / draw (Sign the Scroll, Ursula's Trickery). An opponent
    with a card in hand discards their worst one."""
    for q in _opp_players(g, p, ctx, "each"):
        if g.players[q].hand:
            c = A._worst_hand_card(g, q)
            g.players[q].hand.remove(c)
            g.discard_card(q, c)
            continue
        if eff.get("lore"):
            g.gain_lore(p, eff["lore"], "punisher")
        if eff.get("draw"):
            g.draw(p, eff["draw"])


@effect("banish_item_owner_lore")
def _banish_item_owner_lore(g, p, ctx, eff):
    """Banish chosen item; its player gains N lore (Glean). Prefers an
    opposing item."""
    cands = [i for q in g.opponents(p) for i in g.items[q]
             if not item_has_ward(g, i)]
    if not cands:
        cands = list(g.items[p])
    if not cands:
        return
    it = max(cands, key=lambda i: (i.owner != p, i.card.cost))
    g.banish_item(it)
    g.gain_lore(it.owner, eff.get("amount", 2), "Glean")


@effect("heal_triggering")
def _heal_triggering(g, p, ctx, eff):
    """Remove up to N damage from the triggering character, more if it
    matches a filter (Winter Camp - Medical Tent: 4 for a Hero)."""
    ch = ctx.get("char")
    if ch is None or ch.uid not in g.chars:
        return
    n = eff.get("amount", 2)
    if eff.get("bonus_filter") and _char_matches(g, ch, eff["bonus_filter"]):
        n = eff.get("amount_if", n)
    g.remove_damage(ch, n)


@effect("damage_count")
def _damage_count(g, p, ctx, eff):
    """Deal damage to chosen character equal to the number of your
    characters matching a filter (Mickey Mouse - Playful Sorcerer)."""
    me = _src(ctx)
    n = sum(1 for c in g.my_chars(p) if _char_matches(g, c, eff.get("filter"))
            and not (eff.get("exclude_self") and c.uid == getattr(me, "uid", None)))
    if n:
        tgt = A._best_opp_char(g, p)
        if tgt is not None:
            g.deal_damage(tgt, n)


@effect("opp_damage_own")
def _opp_damage_own(g, p, ctx, eff):
    """Each opponent chooses one of their characters and deals N damage to
    them (Triton's Decree). They pick one that survives, else their least
    valuable."""
    n = eff.get("amount", 2)
    for q in _opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(q))
        if not pool:
            continue
        safe = [c for c in pool if g.eff_willpower(c) - c.damage > n]
        c = min(safe or pool, key=lambda c: (g.eff_lore(c), c.card.cost))
        g.deal_damage(c, n)


@effect("heal_ready_locked")
def _heal_ready_locked(g, p, ctx, eff):
    """Remove up to N damage from chosen character and ready them; they
    can't quest or challenge for the rest of this turn (Try Everything)."""
    pool = list(g.my_chars(p))
    if not pool:
        return
    c = max(pool, key=lambda c: (c.damage > 0 and c.exerted, c.damage, c.exerted))
    g.remove_damage(c, eff.get("amount", 3))
    c.exerted = False
    g.turn_flags.add(("no_quest", c.uid))
    g.effects.append({"kind": "no_challenge", "target": c.uid, "amount": 0,
                      "until": "eot"})


@effect("banish_source_loc_then")
def _banish_source_loc_then(g, p, ctx, eff):
    """Banish this location to run 'then' (Pride Lands - Jungle Oasis)."""
    loc = ctx.get("source")
    if loc is None or loc.uid not in g.locs:
        return
    g.banish_loc(loc)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("self_damage_buff")
def _self_damage_buff(g, p, ctx, eff):
    """Deal N damage to chosen character of yours; they gain keywords / stat
    this turn (Break Free: Rush and +1 Strength). Prefers a character played
    this turn that survives it."""
    n = eff.get("amount", 1)
    pool = [c for c in g.my_chars(p) if g.eff_willpower(c) - c.damage > n]
    if not pool:
        return
    c = max(pool, key=lambda c: (not g.is_dry(c) and not c.exerted,
                                 not c.exerted, g.eff_strength(c)))
    g.deal_damage(c, n)
    if c.uid not in g.chars:
        return
    for k, amt in (eff.get("grants") or {}).items():
        g.effects.append({"kind": k, "target": c.uid, "amount": amt, "until": "eot"})


@effect("banish_items_draw")
def _banish_items_draw(g, p, ctx, eff):
    """Banish any number of your items, then draw a card for each (Royal
    Tantrum). Banishes exerted items and ones with no ongoing ability."""
    items = [i for i in g.items[p]
             if i.exerted or not entries_for(i.card.name, "static")]
    for i in items:
        g.banish_item(i)
    if items:
        g.draw(p, len(items))


@effect("damage_by_moved")
def _damage_by_moved(g, p, ctx, eff):
    """Deal N damage to chosen character, more if the moved character matches
    a filter (Seven Dwarfs' Mine: 2 for a Knight)."""
    ch = ctx.get("char")
    n = eff.get("amount", 1)
    if ch is not None and eff.get("bonus_filter") \
            and _char_matches(g, ch, eff["bonus_filter"]):
        n = eff.get("amount_if", n)
    tgt = A._best_opp_char(g, p)
    if tgt is not None:
        g.deal_damage(tgt, n)


@effect("damage_ready_other")
def _damage_ready_other(g, p, ctx, eff):
    """Deal N damage to one of your other characters; if you do, ready it;
    it can't quest this turn (John Silver - Ferocious Friend). Picks an
    exerted one that survives."""
    me = _src(ctx)
    n = eff.get("amount", 1)
    pool = [c for c in g.my_chars(p) if c.exerted
            and c.uid != getattr(me, "uid", None)
            and g.eff_willpower(c) - c.damage > n]
    if not pool:
        return
    c = max(pool, key=lambda c: g.eff_strength(c))
    g.deal_damage(c, n)
    if c.uid in g.chars:
        c.exerted = False
        g.turn_flags.add(("no_quest", c.uid))


@effect("heal_then_lore_per")
def _heal_then_lore_per(g, p, ctx, eff):
    """Remove up to N damage from another chosen character of yours; gain 1
    lore for each 1 removed (Baymax - Armored Companion)."""
    me = _src(ctx)
    pool = [c for c in g.my_chars(p) if c.damage > 0
            and c.uid != getattr(me, "uid", None)]
    if not pool:
        return
    c = max(pool, key=lambda c: c.damage)
    n = g.remove_damage(c, eff.get("amount", 2))
    if n:
        g.gain_lore(p, n, "damage removed")


@effect("damage_char_or_loc_here")
def _damage_char_or_loc_here(g, p, ctx, eff):
    """Deal damage to chosen character or location equal to the number of
    your characters here (Treasure Mountain)."""
    loc = ctx.get("source")
    n = sum(1 for c in g.my_chars(p) if c.location == getattr(loc, "uid", -1))
    if n:
        apply_effect(g, p, ctx, {"type": "damage_char_or_loc", "amount": n})


@effect("move_damage_from_here")
def _move_damage_from_here(g, p, ctx, eff):
    """Move N damage counters from chosen character here to chosen opposing
    character (Mystical Tree)."""
    loc = ctx.get("source")
    pool = [c for c in g.my_chars(p) if c.damage > 0
            and c.location == getattr(loc, "uid", -1)]
    if not pool:
        return
    src = max(pool, key=lambda c: c.damage)
    tgt = A._best_opp_char(g, p)
    if tgt is not None:
        g.move_damage(src, tgt, eff.get("amount", 1))


@effect("heal_grant")
def _heal_grant(g, p, ctx, eff):
    """Remove up to N damage from chosen character; they gain keywords
    (Penny - Bolt's Person: Resist +1 until the start of your next turn)."""
    pool = list(g.my_chars(p))
    if not pool:
        return
    c = max(pool, key=lambda c: (c.damage, g.eff_lore(c)))
    g.remove_damage(c, eff.get("amount", 2))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    for k, amt in (eff.get("grants") or {}).items():
        g.effects.append({"kind": k, "target": c.uid, "amount": amt, "until": until})


@effect("put_damage_triggering")
def _put_damage_triggering(g, p, ctx, eff):
    """Put N damage counters on the triggering character (Queen of Hearts -
    Unpredictable Bully). Counters are placed, not dealt."""
    ch = ctx.get("char")
    if ch is None or ch.uid not in g.chars:
        return
    ch.damage += eff.get("amount", 1)
    g.check_banish(ch)


@effect("banish_own_items_then")
def _banish_own_items_then(g, p, ctx, eff):
    """Banish N of your items to run 'then' (Beast - Frustrated Designer)."""
    n = eff.get("count", 2)
    items = sorted(g.items[p], key=lambda i: (bool(entries_for(i.card.name, "static")),
                                               i.card.cost))
    if len(items) < n:
        return
    for it in items[:n]:
        g.banish_item(it)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("damage_all_chars")
def _damage_all_chars(g, p, ctx, eff):
    """Deal N damage to each character in play (Lyle Tiberius Rourke -
    Crystallized Mercenary)."""
    for c in list(g.chars.values()):
        if c.uid in g.chars:
            g.deal_damage(c, eff.get("amount", 2))
            if g.winner is not None:
                return


@effect("heal_each_ready")
def _heal_each_ready(g, p, ctx, eff):
    """Remove up to N damage from each of your other characters; ready each
    one you removed damage from (Goofy - Groundbreaking Chef)."""
    me = _src(ctx)
    for c in list(g.my_chars(p)):
        if c.uid == getattr(me, "uid", None) or not c.damage:
            continue
        if g.remove_damage(c, eff.get("amount", 1)):
            c.exerted = False


@effect("self_damage_grant")
def _self_damage_grant(g, p, ctx, eff):
    """Deal N damage to another chosen character of yours to give that
    character keywords / a granted trigger this turn (Mother Gothel - Knows
    What's Best)."""
    me = _src(ctx)
    n = eff.get("amount", 2)
    pool = [c for c in g.my_chars(p) if c.uid != getattr(me, "uid", None)
            and g.eff_willpower(c) - c.damage > n and not c.exerted]
    if not pool:
        return
    c = max(pool, key=lambda c: g.eff_strength(c))
    g.deal_damage(c, n)
    if c.uid not in g.chars:
        return
    for k, amt in (eff.get("grants") or {}).items():
        g.effects.append({"kind": k, "target": c.uid, "amount": amt, "until": "eot"})
    if eff.get("trigger"):
        g.effects.append({
            "kind": "granted_trigger", "target": None, "amount": 0, "owner": p,
            "classification": None, "granted_target": c.uid, "granted_once": False,
            "granted_trigger": eff["trigger"], "granted_effect": eff.get("effect"),
            "granted_condition": eff.get("granted_condition"), "until": "eot"})


@effect("damage_counter_all_others")
def _damage_counter_all_others(g, p, ctx, eff):
    """Put N damage counters on each other character in play (Alice - Clumsy
    as Can Be)."""
    me = _src(ctx)
    for c in list(g.chars.values()):
        if c.uid != getattr(me, "uid", None) and c.uid in g.chars:
            c.damage += eff.get("amount", 1)
            g.check_banish(c)


@effect("banish_opposing_items")
def _banish_opposing_items(g, p, ctx, eff):
    for q in g.opponents(p):
        for it in list(g.items[q]):
            g.banish_item(it)


@effect("banish_opposing_locations")
def _banish_opposing_locations(g, p, ctx, eff):
    for loc in list(g.opp_locs(p)):
        g.banish_loc(loc)


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
from ... import abilities as A  # noqa: E402
