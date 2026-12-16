"""Effects that ready or exert characters and items, keep them from readying,
or have characters enter play exerted.
"""
from ..tables import effect
from ..core import (
    _char_matches, _matches, _obj_is_char, _opp_players, _src,
    apply_effect, has_classification,
)
from ..activated import activated_entries
from ..statics import item_has_ward


@effect("exert_all_inkwell")
def _eff_exert_all_inkwell(g, p, ctx, eff):
    """Exert every card in your inkwell (Sulley, Scream Canister)."""
    pl = g.players[p]
    if pl.ink_well:
        # Ink drops are counters, not cards: they are not exerted.
        g.emit(f"schema: exerts {pl.ink_well} inkwell card(s)")
        pl.ink_well = 0


@effect("exert_all_opposing")
def _eff_exert_all_opposing(g, p, ctx, eff):
    """Exert every opposing character matching a filter (Ghostly Tale).
    Mass and non-targeted, so it bypasses Ward on purpose."""
    n = 0
    for c in list(g.opp_chars(p)):
        if not c.exerted and _char_matches(g, c, eff.get("filter")):
            g.exert(c)
            n += 1
    g.emit(f"schema: exerts {n} opposing character(s)")


@effect("ready_chosen")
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


@effect("ready_self")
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


@effect("exert_chosen")
def _eff_exert_chosen(g, p, ctx, eff):
    """Exert a chosen opposing character (Boomer - Has the Beak)."""
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: not c.exerted
        and _char_matches(gg, c, eff.get("filter")))
    if tgt is None:
        return
    g.exert(tgt)
    g.emit(f"schema: exerts {tgt.card.base_name}(P{tgt.owner})")


@effect("enter_exerted_for")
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


@effect("ready_chosen_then_grant")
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


@effect("ready_singers")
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


@effect("no_ready_chosen")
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


@effect("ready_chosen_locked")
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


@effect("no_ready_exerted_opposing")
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


@effect("ready_inkwell")
def _eff_ready_inkwell(g, p, ctx, eff):
    """Ready all cards in your inkwell (Belle & Beast INSPIRING DANCE)."""
    pl = g.players[p]
    pl.ink_well = pl.ink_total


@effect("ready_others_no_quest")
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


@effect("exert_own_except")
def _eff_exert_own_except(g, p, ctx, eff):
    """Exert all your characters not named X (Mor'du FEROCIOUS ROAR)."""
    for c in g.my_chars(p):
        if c.card.base_name != eff.get("name"):
            c.exerted = True


@effect("ready_item")
def _eff_ready_item(g, p, ctx, eff):
    """Ready chosen item of yours (Edna Mode - Super Suit Designer).
    Heuristic: the costliest exerted item."""
    pool = [i for i in g.items[p] if i.exerted]
    if pool:
        max(pool, key=lambda i: i.card.cost).exerted = False


@effect("ready_limit")
def _eff_ready_limit(g, p, ctx, eff):
    """Each opponent can't ready more than N of their characters at the
    start of their next turn (Marshmallow - Cranky Climber ICY BLAST)."""
    for q in g.opponents(p):
        g.effects.append({"kind": "ready_limit", "target": None,
                          "amount": eff.get("amount", 1), "victim": q,
                          "until": None})


@effect("ready_here_locked")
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


@effect("opp_exerts_one")
def _eff_opp_exerts_one(g, p, ctx, eff):
    """Each opponent chooses and exerts one of their ready characters
    (Gwythaint, Swooping Strike). They choose their least valuable one."""
    pool = [c for c in g.opp_chars(p) if not c.exerted]
    if pool:
        g.exert(min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c))))


@effect("exert_no_ready")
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


@effect("exert_played_draw")
def _eff_exert_played_draw(g, p, ctx, eff):
    """You may exert the character just played to draw a card (Stitch - Rock
    Star ADORING FANS). Always: a fresh character can't quest yet."""
    ch = ctx.get("char")
    if ch is None or ch.exerted or ch.uid not in g.chars:
        return
    ch.exerted = True
    g.draw(p, 1)


@effect("ready_class_no_quest")
def _eff_ready_class_no_quest(g, p, ctx, eff):
    """Ready your other exerted characters of a classification; they can't
    quest for the rest of this turn (Moana - Of Motunui)."""
    me = ctx.get("char")
    for c in g.my_chars(p):
        if c.exerted and (me is None or c.uid != me.uid) \
                and has_classification(g, c, eff.get("classification")):
            c.exerted = False
            g.turn_flags.add(("no_quest", c.uid))


@effect("exert_many_no_ready")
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


@effect("exert_and_pump")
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


@effect("exert_or_banish_if")
def _exert_or_banish_if(g, p, ctx, eff):
    """Exert chosen character; if it matches a filter, banish it instead
    (Poisoned Apple: a Princess). Heuristic: a matching opposing character
    if there is one, else the best ready one to exert."""
    filt = eff.get("banish_filter") or {}
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: _matches(gg, c, filt))
    if tgt is not None:
        g.emit(f"schema: banishes {tgt.card.base_name}")
        g.banish_char(tgt, cause="effect")
        return
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: not c.exerted)
    if tgt is not None:
        g.exert(tgt)
        g.emit(f"schema: exerts {tgt.card.base_name}")


@effect("ready_yours_filtered")
def _ready_yours_filtered(g, p, ctx, eff):
    """Ready your characters matching a filter; optionally they can't quest
    for the rest of this turn (Scar - Shameless Firebrand)."""
    me = _src(ctx)
    for c in g.my_chars(p):
        if eff.get("exclude_self") and me is not None \
                and c.uid == getattr(me, "uid", None):
            continue
        if c.exerted and _matches(g, c, eff.get("filter")):
            c.exerted = False
            if eff.get("no_quest"):
                g.turn_flags.add(("no_quest", c.uid))


@effect("exert_own_then")
def _exert_own_then(g, p, ctx, eff):
    """Exert one of your ready characters as a cost, then run 'then'
    (Binding Contract). Heuristic: your ready character that matters
    least (lowest Lore, then Strength)."""
    me = _src(ctx)
    pool = [c for c in g.my_chars(p) if not c.exerted
            and (me is None or c.uid != getattr(me, "uid", None))
            and _char_matches(g, c, eff.get("filter"))]
    if not pool:
        return
    c = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    c.exerted = True
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("exert_same_name")
def _exert_same_name(g, p, ctx, eff):
    """Exert chosen opposing character and all other opposing characters
    with the same name (Alice - Tea Alchemist). Heuristic: the name that
    exerts the most ready characters."""
    tgt = A._best_opp_char(
        g, p, cond=lambda gg, c: not c.exerted,
        key=lambda c: (sum(1 for o in g.opp_chars(p) if not o.exerted
                           and o.card.base_name == c.card.base_name),
                       g.eff_lore(c)))
    if tgt is None:
        return
    for c in list(g.opp_chars(p)):
        if c.card.base_name == tgt.card.base_name:
            g.exert(c)


@effect("ready_here_others")
def _ready_here_others(g, p, ctx, eff):
    """Ready all your other characters at this character's location; they
    can't quest this turn (Moana - Born Leader)."""
    me = _src(ctx)
    if me is None or getattr(me, "location", None) is None:
        return
    for c in g.my_chars(p):
        if c.uid != me.uid and c.location == me.location and c.exerted:
            c.exerted = False
            g.turn_flags.add(("no_quest", c.uid))


@effect("ready_at_location_lore")
def _ready_at_location_lore(g, p, ctx, eff):
    """Ready chosen character of yours at a location; they can't quest this
    turn; gain lore equal to that location's Lore (I've Got a Dream)."""
    pool = [c for c in g.my_chars(p) if c.location is not None
            and c.location in g.locs]
    if not pool:
        return
    c = max(pool, key=lambda c: (c.exerted, g.loc_lore(g.locs[c.location])))
    c.exerted = False
    g.turn_flags.add(("no_quest", c.uid))
    n = g.loc_lore(g.locs[c.location]) if eff.get("lore", True) else 0
    if n:
        g.gain_lore(p, n, "location's Lore")


@effect("ready_all_damage")
def _ready_all_damage(g, p, ctx, eff):
    """Ready all your characters and deal N damage to each; they can't quest
    this turn (On Your Feet! Now!)."""
    for c in list(g.my_chars(p)):
        c.exerted = False
        g.turn_flags.add(("no_quest", c.uid))
    for c in list(g.my_chars(p)):
        if c.uid in g.chars:
            g.deal_damage(c, eff.get("amount", 1))


@effect("ready_source_item")
def _ready_source_item(g, p, ctx, eff):
    """Ready this item (Robin's Bow A BIT OF A LARK)."""
    it = ctx.get("source")
    if it is not None and hasattr(it, "exerted") and not _obj_is_char(it):
        it.exerted = False


@effect("opp_exert_one_no_ready")
def _opp_exert_one_no_ready(g, p, ctx, eff):
    """Each opponent chooses and exerts one of their characters; those can't
    ready at the start of their next turn (Ursula's Plan). They pick their
    least valuable ready character."""
    for q in _opp_players(g, p, ctx, "each"):
        pool = [c for c in g.my_chars(q) if not c.exerted] or list(g.my_chars(q))
        if not pool:
            continue
        c = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
        g.exert(c)
        g.effects.append({"kind": "no_ready", "target": c.uid, "amount": 0,
                          "until": None})


@effect("exert_item_then")
def _exert_item_then(g, p, ctx, eff):
    """Exert one of your ready items as a cost, then run 'then' (Aurora -
    Lore Guardian ROYAL INVENTORY)."""
    pool = [i for i in g.items[p] if not i.exerted]
    if not pool:
        return
    it = min(pool, key=lambda i: (bool(activated_entries(i.card.name)), i.card.cost))
    it.exerted = True
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("lock_ready_while_source")
def _lock_ready_while_source(g, p, ctx, eff):
    """Choose an exerted character; while this location is in play it can't
    ready at the start of its turn (Elsa's Ice Palace)."""
    src = ctx.get("source")
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: c.exerted)
    if tgt is None or src is None:
        return
    g.effects.append({"kind": "no_ready_while", "target": tgt.uid,
                      "src": src.uid, "amount": 0, "until": None})


@effect("ready_then_if")
def _ready_then_if(g, p, ctx, eff):
    """Ready chosen character of yours (can't quest this turn); if it matches
    a filter, run 'then' (Evil Comes Prepared: a Villain -> gain 1 lore)."""
    pool = [c for c in g.my_chars(p) if c.exerted]
    if not pool:
        return
    bonus = eff.get("if_filter")
    c = max(pool, key=lambda c: (bool(bonus and _char_matches(g, c, bonus)),
                                 g.eff_strength(c)))
    c.exerted = False
    g.turn_flags.add(("no_quest", c.uid))
    if bonus and _char_matches(g, c, bonus) and eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("exert_self")
def _exert_self(g, p, ctx, eff):
    """This character becomes exerted (Dale - Friend in Need enters play
    exerted unless you have Chip)."""
    me = _src(ctx)
    if me is not None and _obj_is_char(me):
        me.exerted = True


@effect("ready_self_locked")
def _ready_self_locked(g, p, ctx, eff):
    """Ready this character; it can't quest or challenge for the rest of
    this turn (Mr. Litwak - Arcade Owner)."""
    me = _src(ctx)
    if me is None or not _obj_is_char(me):
        return
    me.exerted = False
    g.turn_flags.add(("no_quest", me.uid))
    g.effects.append({"kind": "no_challenge", "target": me.uid, "amount": 0,
                      "until": "eot"})


@effect("exert_discard_lock")
def _exert_discard_lock(g, p, ctx, eff):
    """Exert chosen character; then you may discard a card so it can't ready
    at the start of its next turn (Lose the Way). Discards when it has a
    spare card."""
    tgt = A._best_opp_char(g, p, cond=lambda gg, c: not c.exerted) \
        or A._best_opp_char(g, p)
    if tgt is None:
        return
    g.exert(tgt)
    if len(g.players[p].hand) >= 2:
        c = A._worst_hand_card(g, p)
        g.players[p].hand.remove(c)
        g.discard_card(p, c)
        g.effects.append({"kind": "no_ready", "target": tgt.uid, "amount": 0,
                          "until": None})


@effect("exert_item_no_ready")
def _exert_item_no_ready(g, p, ctx, eff):
    """Exert chosen opposing item; it can't ready at the start of its next
    turn (Heihei - Not-So-Tricky Chicken). The costliest ready one."""
    cands = [i for q in g.opponents(p) for i in g.items[q]
             if not i.exerted and not item_has_ward(g, i)]
    if not cands:
        return
    it = max(cands, key=lambda i: i.card.cost)
    it.exerted = True
    g.effects.append({"kind": "no_ready", "target": it.uid, "amount": 0, "until": None})


@effect("exert_own_deal_strength")
def _exert_own_deal_strength(g, p, ctx, eff):
    """Exert one of your characters to deal damage equal to their Strength
    to chosen character (Ambush!). Uses your strongest ready character."""
    pool = [c for c in g.my_chars(p) if not c.exerted]
    if not pool:
        return
    c = max(pool, key=lambda c: g.eff_strength(c))
    n = g.eff_strength(c)
    c.exerted = True
    tgt = A._best_opp_char(g, p)
    if tgt is not None and n > 0:
        g.deal_damage(tgt, n)


@effect("ready_heal_other")
def _ready_heal_other(g, p, ctx, eff):
    """Ready another chosen character of yours and remove all damage from
    them (Kenai - Protective Brother)."""
    me = _src(ctx)
    pool = [c for c in g.my_chars(p) if c.uid != getattr(me, "uid", None)
            and (c.exerted or c.damage)]
    if not pool:
        return
    c = max(pool, key=lambda c: (c.damage, c.exerted, g.eff_strength(c)))
    c.exerted = False
    g.remove_damage(c, c.damage)


@effect("ready_triggering")
def _ready_triggering(g, p, ctx, eff):
    """Ready the triggering character (Alma Madrigal - Accepting Grandmother:
    the singers)."""
    ids = list(getattr(g, "singers", []) or [])
    ch = ctx.get("char")
    if ch is not None and ch.uid not in ids:
        ids.append(ch.uid)
    for uid in ids:
        c = g.chars.get(uid)
        if c is not None and c.owner == p:
            c.exerted = False


@effect("no_ready_multi")
def _no_ready_multi(g, p, ctx, eff):
    """Up to N chosen characters can't ready at the start of their next turn
    (They Never Come Back). Exerted opponents first."""
    picked = []
    for _ in range(eff.get("count", 2)):
        tgt = A._best_opp_char(g, p, cond=lambda gg, c: c.uid not in picked,
                               key=lambda c: (c.exerted, g.eff_lore(c)))
        if tgt is None:
            break
        picked.append(tgt.uid)
        g.effects.append({"kind": "no_ready", "target": tgt.uid, "amount": 0,
                          "until": None})


@effect("exert_triggering_then")
def _exert_triggering_then(g, p, ctx, eff):
    """Exert the character just played to run 'then' (Tinker Bell -
    Insistent Fairy: gain 2 lore)."""
    ch = ctx.get("char")
    if ch is None or ch.uid not in g.chars or ch.exerted:
        return
    ch.exerted = True
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
from ... import abilities as A  # noqa: E402
