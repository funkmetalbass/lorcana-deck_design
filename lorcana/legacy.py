"""Ability pieces added for the Sets 1-8 (Infinity) card pool.

Same contract as schema.py: effects take (g, p, ctx, eff), conditions take
(g, p, ctx, cond), and both are registered into schema's tables when this
module is imported (schema.py imports it at the bottom). The hook functions
near the end are called from engine.py / abilities.py / schema.py at the
points named in their docstrings; each one returns a neutral value when no
card in play uses it, so games without these cards play out unchanged.

Heuristic choices follow the rest of the engine: "chosen opposing" goes
through abilities._best_opp_char (Ward, on-chosen triggers), "chosen
character of yours" picks your best fit.
"""
from . import schema as S
from . import abilities as A

_EFF = {}
_COND = {}


def effect(name):
    def deco(fn):
        _EFF[name] = fn
        return fn
    return deco


def condition(name):
    def deco(fn):
        _COND[name] = fn
        return fn
    return deco


def _src(ctx):
    return ctx.get("source") or ctx.get("char")


def _statics(g, objs, etype):
    """(src, entry, eff) for every static entry of type etype on objs."""
    for src in objs:
        for e in S.entries_for(src.card.name, "static"):
            eff = e.get("effect", {})
            if eff.get("type") == etype:
                yield src, e, eff


def _live(g, src, e):
    return S.check_condition(g, src.owner,
                             {"card": src.card,
                              "char": src if S._obj_is_char(src) else None,
                              "source": src},
                             e.get("condition"))


def _all_perms(g, p):
    return list(g.my_chars(p)) + list(g.items[p]) + list(g.my_locs(p))


# ---------------------------------------------------------------------
# Effects
# ---------------------------------------------------------------------
@effect("heal_then_draw_per")
def _heal_then_draw_per(g, p, ctx, eff):
    """Remove up to N damage from one of your characters; draw a card for
    each 1 damage removed (Rapunzel - Gifted with Healing)."""
    pool = [c for c in g.my_chars(p) if c.damage > 0
            and S._char_matches(g, c, eff.get("filter"))]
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


def _matches(g, c, filt):
    """Character filter: schema._char_matches plus the keys below (which
    _char_matches also accepts, via extra_matches)."""
    return S._char_matches(g, c, filt)


EXTRA_KEYS = ("exerted", "ready", "keyword", "classification_any", "shifted",
              "challenged_this_turn", "undamaged", "granted_classification")


def extra_matches(g, c, filt):
    """The filter keys Sets 1-8 cards added to _char_matches."""
    if filt.get("exerted") and not c.exerted:
        return False
    if filt.get("ready") and c.exerted:
        return False
    if filt.get("keyword") and not _has_kw(g, c, filt["keyword"]):
        return False
    if filt.get("classification_any") and not any(
            S.has_classification(g, c, x) for x in filt["classification_any"]):
        return False
    if filt.get("shifted") and not c.under:
        return False
    if filt.get("challenged_this_turn") \
            and ("was_challenged", c.uid) not in g.turn_flags:
        return False
    if filt.get("undamaged") and c.damage > 0:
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
        return S.has_singer(g, c)
    if kw == "challenger":
        return A.challenger_bonus(g, c) > 0
    if kw == "resist":
        return A.resist(g, c) > 0
    return c.card.kw(kw.capitalize()) is not None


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


@effect("each_discard_hand_draw")
def _each_discard_hand_draw(g, p, ctx, eff):
    """Each player discards their hand and draws N (A Whole New World)."""
    for q in g.seat_order(p):
        pl = g.players[q]
        for c in list(pl.hand):
            pl.hand.remove(c)
            g.discard_card(q, c)
        g.draw(q, eff.get("amount", 7))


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


@effect("buff_own_bonus_if")
def _buff_own_bonus_if(g, p, ctx, eff):
    """Chosen character gets +N <stat> this turn, more if it matches a filter
    (Vicious Betrayal: +3 for a Villain; Stolen Scimitar: +2 for Aladdin).
    Heuristic: your ready character that ends up strongest."""
    pool = [c for c in g.my_chars(p) if not c.exerted] or list(g.my_chars(p))
    if not pool:
        return
    filt = eff.get("bonus_filter") or {}

    def amt(c):
        return eff.get("amount_if", eff.get("amount", 1)) \
            if _matches(g, c, filt) else eff.get("amount", 1)
    tgt = max(pool, key=lambda c: (g.eff_strength(c) + amt(c), g.eff_lore(c)))
    g.effects.append({"kind": eff.get("stat", "str"), "target": tgt.uid,
                      "amount": amt(tgt),
                      "until": "eot" if eff.get("duration", "eot") == "eot" else p})
    g.emit(f"schema: {tgt.card.base_name} {amt(tgt):+d} {eff.get('stat', 'str')}")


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


@effect("buff_yours_filtered")
def _buff_yours_filtered(g, p, ctx, eff):
    """Your characters matching a filter get +N <stat> (this turn, or until
    the start of your next turn). exclude_self skips the ability's source,
    which in a watcher is ctx["source"], not the triggering character
    (Mulan - Imperial Soldier: your OTHER characters +1 Lore)."""
    me = _src(ctx)
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    n = 0
    for c in g.my_chars(p):
        if eff.get("exclude_self") and me is not None \
                and c.uid == getattr(me, "uid", None):
            continue
        if not _matches(g, c, eff.get("filter")):
            continue
        for stat, amt in (eff.get("grants") or
                          {eff.get("stat", "str"): eff.get("amount", 1)}).items():
            g.effects.append({"kind": stat, "target": c.uid, "amount": amt,
                              "until": until})
        n += 1
    g.emit(f"schema: {n} of your characters buffed")


@effect("reveal_top_play_free")
def _reveal_top_play_free(g, p, ctx, eff):
    """Reveal the top card; if it matches, you may play it for free
    (optionally exerted); otherwise it stays on top (Mufasa - Betrayed
    Leader, Mulan - Reflecting)."""
    pl = g.players[p]
    if not pl.deck:
        return
    top = pl.deck[-1]
    if not S._card_matches(top, eff.get("filter")):
        g.emit(f"schema: reveals {top.name}, leaves it on top")
        return
    pl.deck.pop()
    g.emit(f"schema: reveals and plays {top.name} for free")
    g._play_card(p, top, {}, free=True)
    if eff.get("exerted") and top.is_character:
        obj = next((c for c in g.my_chars(p) if c.card is top), None)
        if obj is not None:
            obj.exerted = True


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


@effect("debuff_multi")
def _debuff_multi(g, p, ctx, eff):
    """Up to N chosen opposing characters get -X <stat> (Painting the Roses
    Red). Heuristic: the strongest ones."""
    picked = []
    for _ in range(eff.get("count", 2)):
        tgt = A._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in picked,
            key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
        if tgt is None:
            break
        picked.append(tgt.uid)
        g.effects.append({"kind": eff.get("stat", "str"), "target": tgt.uid,
                          "amount": -eff.get("amount", 1),
                          "until": "eot" if eff.get("duration", "eot") == "eot"
                          else p})


def _return_own(g, p, ch):
    g.chars.pop(ch.uid, None)
    g.players[p].hand.append(ch.card)
    g.players[p].discard.extend(list(ch.under) + list(ch.boosted))
    g.emit(f"schema: returns own {ch.card.base_name} to hand")
    note_returned(g, ch)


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


@effect("exert_own_then")
def _exert_own_then(g, p, ctx, eff):
    """Exert one of your ready characters as a cost, then run 'then'
    (Binding Contract). Heuristic: your ready character that matters
    least (lowest Lore, then Strength)."""
    me = _src(ctx)
    pool = [c for c in g.my_chars(p) if not c.exerted
            and (me is None or c.uid != getattr(me, "uid", None))]
    if not pool:
        return
    c = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    c.exerted = True
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


@effect("opponent_discard_hand")
def _opponent_discard_hand(g, p, ctx, eff):
    """The triggering character's player discards their hand (Belle -
    Hidden Archer: the challenging character's player)."""
    ch = ctx.get("char")
    qs = [ch.owner] if ch is not None and ch.owner != p \
        else S._opp_players(g, p, ctx, "each")
    for q in qs:
        for c in list(g.players[q].hand):
            g.players[q].hand.remove(c)
            g.discard_card(q, c)
        g.emit(f"schema: P{q} discards their hand")


@effect("discard_two_or_action")
def _discard_two_or_action(g, p, ctx, eff):
    """Each opponent chooses and discards either 2 cards or 1 action card
    (Lucifer - Cunning Cat). Their choice: one action if they have one and
    more than one card, else two cards."""
    for q in S._opp_players(g, p, ctx, "each"):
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
    g._play_card(p, h, {}, free=True)


@effect("gain_lore_count")
def _gain_lore_count(g, p, ctx, eff):
    """Gain N lore for each X (Pack Tactics: damaged opposing character)."""
    per = eff.get("per")
    if per == "opposing_damaged":
        n = sum(1 for c in g.opp_chars(p) if c.damage > 0)
    elif per == "your_characters":
        n = len(list(g.my_chars(p)))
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
        if g.players[q].lore > me:
            amt = min(eff.get("amount", 1), g.players[q].lore)
            g.players[q].lore -= amt
            g.emit(f"schema: P{q} loses {amt} lore")


@effect("self_damage_then")
def _self_damage_then(g, p, ctx, eff):
    """Deal N damage to chosen character of yours to run 'then' (Teeth and
    Ambitions). Heuristic: a character that survives it, least valuable
    first; else your least valuable."""
    n = eff.get("amount", 2)
    pool = list(g.my_chars(p))
    if not pool:
        return
    safe = [c for c in pool if g.eff_willpower(c) - c.damage > n]
    c = min(safe or pool, key=lambda c: (g.eff_lore(c), c.card.cost))
    ctx.setdefault("damaged_uids", set()).add(c.uid)
    g.deal_damage(c, n)
    if eff.get("then") and g.winner is None:
        S.apply_effect(g, p, ctx, eff["then"])


@effect("buff_per_damage")
def _buff_per_damage(g, p, ctx, eff):
    """Chosen character gets +1 Strength this turn for each 1 damage on them
    (Sword in the Stone). Heuristic: your ready character with the most
    damage."""
    pool = [c for c in g.my_chars(p) if c.damage > 0]
    if not pool:
        return
    c = max(pool, key=lambda c: (not c.exerted, c.damage))
    g.effects.append({"kind": "str", "target": c.uid,
                      "amount": c.damage * eff.get("amount", 1), "until": "eot"})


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
        S._ink_facedown(g, q, c.card)
        g.emit(f"schema: P{q} inks {c.card.base_name}")


@effect("heal_source")
def _heal_source(g, p, ctx, eff):
    """Remove up to N damage from the ability's own character, also from a
    watcher (King Louie - Jungle VIP)."""
    me = _src(ctx)
    if me is not None and S._obj_is_char(me) and me.uid in g.chars:
        g.remove_damage(me, eff.get("amount", 1))


@effect("heal_multi")
def _heal_multi(g, p, ctx, eff):
    """Remove N damage each from up to M chosen characters (Gumbo Pot)."""
    pool = sorted([c for c in g.my_chars(p) if c.damage > 0],
                  key=lambda c: (g.eff_lore(c), c.damage), reverse=True)
    for c in pool[:eff.get("count", 2)]:
        g.remove_damage(c, eff.get("amount", 1))


# ---------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------
@condition("hand_has_type")
def _hand_has_type(g, p, ctx, cond):
    return any(S._card_matches(c, cond.get("filter")) for c in g.players[p].hand)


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


# ---------------------------------------------------------------------
# Hooks (called from the engine)
# ---------------------------------------------------------------------
def static_count(g, ch, per, eff):
    """Extra 'per' multipliers for static_self_stat (schema.static_self_stat
    falls through to this). Returns None for an unknown 'per'."""
    p = ch.owner
    if per == "other_classification":
        return sum(1 for c in g.my_chars(p) if c.uid != ch.uid
                   and S.has_classification(g, c, eff.get("classification")))
    if per == "items_in_play":
        return len(g.items[p])
    if per == "other_characters":
        return sum(1 for c in g.my_chars(p) if c.uid != ch.uid)
    if per == "damage_on_self":
        return ch.damage
    if per == "cards_in_hand":
        return len(g.players[p].hand)
    if per == "opposing_damaged":
        return sum(1 for c in g.opp_chars(p) if c.damage > 0)
    if per == "locations_in_play":
        return len(list(g.my_locs(p)))
    return None


def opponents_cant_quest(g, ch):
    """A permanent of an opponent stopping this character from questing
    (Mother Gothel - Selfish Manipulator, while exerted)."""
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, _all_perms(g, q), "opposing_cant_quest"):
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def opposing_aura_keyword(g, ch, kw):
    """A keyword an opponent's permanent forces onto this character
    (Captain Hook - Ruthless Pirate: Evasive characters gain Reckless)."""
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, _all_perms(g, q), "opposing_aura_keyword"):
            if eff.get("keyword", "").lower() != kw:
                continue
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def blocks_challenge(g, attacker, defender):
    """Can't-challenge restrictions that depend on the attacker
    (Captain Hook - Thinking a Happy Thought: characters with cost 3 or less
    can't challenge this character; Gantu: ... your characters)."""
    for src, e, eff in _statics(g, _all_perms(g, defender.owner),
                                "challenge_protection"):
        scope = eff.get("scope", "self")
        if scope == "self" and src is not defender:
            continue
        if scope == "others" and src is defender:
            continue
        if scope == "classification" and not S.has_classification(
                g, defender, eff.get("classification")):
            continue
        if not _matches(g, attacker, eff.get("attacker_filter")):
            continue
        if _live(g, src, e):
            return True
    return False


def extra_ink_allowance(g, p):
    """Additional inkwell plays allowed this turn (Belle - Strange but
    Special)."""
    n = 0
    for src, e, eff in _statics(g, _all_perms(g, p), "extra_ink"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def can_ink_again(g, p):
    used = sum(1 for f in g.turn_flags
               if isinstance(f, tuple) and len(f) == 2 and f[0] == "inked_extra")
    return used < extra_ink_allowance(g, p)


def note_ink(g, p):
    """Record an ink play: the first uses the normal once-per-turn ink,
    later ones use an extra allowance."""
    if "inked" in g.turn_flags:
        used = sum(1 for f in g.turn_flags if isinstance(f, tuple)
                   and len(f) == 2 and f[0] == "inked_extra")
        g.turn_flags.add(("inked_extra", used))


def cost_reduction_class(g, p, card):
    """'You pay N less to play <classification> characters' from your
    permanents (Mickey Mouse - Wayward Sorcerer: Broom)."""
    total = 0
    for src, e, eff in _statics(g, _all_perms(g, p), "team_cost_reduction"):
        want = eff.get("classification")
        if not want or want not in card.classifications:
            continue
        if eff.get("card_type") == "character" and not card.is_character:
            continue
        if _live(g, src, e):
            total += eff.get("amount", 1)
    return total


def dispatch_challenger_banished(g, attacker, defender):
    """'When this character challenges and is banished' (Prince Phillip -
    Dragonslayer). ctx["char"] is the challenged character."""
    ents = S.entries_for(attacker.card.name, "on_challenger_banished")
    if ents:
        S._run(g, attacker.owner,
               {"card": attacker.card, "char": defender, "source": attacker},
               ents)


def note_returned(g, ch):
    """A character went from play to its owner's hand. 'Whenever one of your
    other characters is returned to your hand from play' watchers (Merlin -
    Shapeshifter). Fired by the schema return effects."""
    for src in list(g.my_chars(ch.owner)):
        if src.uid == ch.uid:
            continue
        ents = S.entries_for(src.card.name, "on_ally_returned")
        if ents:
            S._run(g, ch.owner, {"card": src.card, "char": ch, "source": src},
                   ents)


def dispatch_readied(g, chars):
    """'Whenever you ready this character' (Christopher Robin - Adventurer),
    fired for the characters the ready step readied."""
    for ch in chars:
        if ch.uid not in g.chars:
            continue
        ents = S.entries_for(ch.card.name, "on_ready_self")
        if ents:
            S._run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch},
                   ents)


def dispatch_damaged(g, ch):
    """'Whenever an opposing character is damaged' watchers (Beast -
    Relentless). Called after damage lands, from deal_damage and from
    challenge damage."""
    for q in g.opponents(ch.owner):
        for src in list(g.my_chars(q)):
            ents = S.entries_for(src.card.name, "on_opposing_damaged")
            if ents:
                S._run(g, q, {"card": src.card, "char": ch, "source": src},
                       ents)


def dispatch_discard(g, p, card):
    """'Whenever your opponent discards' watchers (Prince John - Greediest
    of All), one call per card."""
    for q in g.opponents(p):
        for src in list(g.my_chars(q)) + list(g.items[q]):
            ents = S.entries_for(src.card.name, "on_opponent_discard")
            if ents:
                S._run(g, q, {"card": src.card,
                              "char": src if S._obj_is_char(src) else None,
                              "source": src}, ents)


def redirect_damage(g, ch, amount):
    """Beast - Selfless Protector SHIELD ANOTHER: damage another of your
    characters would be dealt goes onto him as damage counters instead
    (after the victim's Resist). Returns what the victim still takes."""
    for src, e, eff in _statics(g, list(g.my_chars(ch.owner)),
                                "redirect_damage_to_self"):
        if src.uid == ch.uid or not _live(g, src, e):
            continue
        n = max(0, amount - g.eff_resist(ch))
        if n:
            src.damage += n
            g.emit(f"{src.card.base_name} takes {n} damage for {ch.card.base_name}")
            g.check_banish(src)
        return 0
    return amount


S._EFFECTS.update(_EFF)
S._CONDITIONS.update(_COND)

STATIC_TYPES = {"opposing_cant_quest", "opposing_aura_keyword",
                "challenge_protection", "extra_ink", "redirect_damage_to_self"}
