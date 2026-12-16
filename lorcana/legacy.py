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
from .checkmode import ENABLED as _CHECK, CheckFailure

# What legacy.py registers (tools/golden_trace.py --coverage reports on it).
# Registration itself goes through schema's @effect / @condition, which raise
# if a type is registered twice.
_EFF = {}
_COND = {}


def effect(name):
    def deco(fn):
        _EFF[name] = fn
        return S.effect(name)(fn)
    return deco


def condition(name):
    def deco(fn):
        _COND[name] = fn
        return S.condition(name)(fn)
    return deco


def _src(ctx):
    return ctx.get("source") or ctx.get("char")


_TRIG_IDX = None
_STYPE_IDX = None
_EMPTY = frozenset()


def _build_index():
    """Card names by trigger and by static effect type, from the merged
    registry. The hooks below run on hot paths (legal_actions, strength,
    every damage / draw / play), so they skip cards that can't match before
    asking schema.entries_for."""
    global _TRIG_IDX, _STYPE_IDX
    trig, stype = {}, {}
    for name, ents in S.registry().items():
        if not isinstance(ents, list):
            continue
        for e in ents:
            if not isinstance(e, dict) or not e.get("trigger"):
                continue
            trig.setdefault(e["trigger"], set()).add(name)
            if e["trigger"] == "static":
                t = (e.get("effect") or {}).get("type")
                stype.setdefault(t, set()).add(name)
    _TRIG_IDX = {k: frozenset(v) for k, v in trig.items()}
    _STYPE_IDX = {k: frozenset(v) for k, v in stype.items()}


_USES = None


def _collect(x, out):
    if isinstance(x, dict):
        t = x.get("type")
        if isinstance(t, str):
            out.add(t)
        tr = x.get("trigger")
        if isinstance(tr, str):
            out.add(tr)
        for v in x.values():
            _collect(v, out)
    elif isinstance(x, list):
        for v in x:
            _collect(v, out)


def active_keys(names):
    """Every trigger, effect type and condition type used by these cards'
    ability entries. A game's hooks for anything outside this set return
    their neutral value at once."""
    global _USES
    if _USES is None:
        _USES = {}
        for n, ents in S.registry().items():
            if isinstance(ents, list):
                out = set()
                _collect(ents, out)
                _USES[n] = out
    keys = set()
    for n in names:
        keys |= _USES.get(n, _EMPTY)
    return frozenset(keys)


def register_names(g, names):
    """Widen a game's active keys for cards put into play outside its decks
    (test scaffolding)."""
    g._lg_active = g._lg_active | active_keys(names)


def _on(g, key):
    act = g.__dict__.get("_lg_active")
    if act is None or key in act:
        return True
    if _CHECK:
        _check_gate(g, key)
    return False


def _game_card_names(g):
    """Every card name anywhere in the game: board (and cards under or
    boosted), hands, decks, discards and inkwells."""
    names = set()
    for objs in (g.chars.values(), g.locs.values(),
                 [i for q in g.items for i in g.items[q]]):
        for o in objs:
            names.add(o.card.name)
            names.update(c.name for c in getattr(o, "under", ()))
            names.update(c.name for c in getattr(o, "boosted", ()))
    for pl in g.players:
        for zone in (pl.hand, pl.deck, pl.discard, pl.ink_cards):
            names.update(c.name for c in zone)
    return names


def _check_gate(g, key):
    """Check mode (LORCANA_CHECK_CACHE=1): the gate just skipped `key`, so no
    card in the game may use it. Raises if one does -- usually a test that put
    a card into a game without legacy.register_names."""
    users = sorted(n for n in _game_card_names(g) if key in active_keys({n}))
    if users:
        raise CheckFailure(
            f"Sets 1-8 hook {key!r} was skipped by the per-game gate, but "
            f"{', '.join(users[:5])} {'is' if len(users) == 1 else 'are'} in "
            f"this game. Cards put into a game outside its decks need "
            f"legacy.register_names(g, names).")


def _names_with(trigger):
    if _TRIG_IDX is None:
        _build_index()
    return _TRIG_IDX.get(trigger, _EMPTY)


def _names_static(etype):
    if _STYPE_IDX is None:
        _build_index()
    return _STYPE_IDX.get(etype, _EMPTY)


def _E(name, trigger):
    """schema.entries_for, short-circuited for names with no such trigger."""
    if name not in _names_with(trigger):
        return ()
    return S.entries_for(name, trigger)


def _SE(name, etype):
    """The static entries of one effect type on a card: [(entry, eff)]."""
    if name not in _names_static(etype):
        return ()
    return [(e, e.get("effect", {})) for e in S.entries_for(name, "static")
            if e.get("effect", {}).get("type") == etype]


def _statics(g, objs, etype):
    """(src, entry, eff) for every static entry of type etype on objs."""
    if not _on(g, etype):
        return
    names = _names_static(etype)
    if not names:
        return
    for src in objs:
        if src.card.name not in names:
            continue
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


_EXTRA_SET = frozenset(("exerted", "ready", "keyword", "classification_any",
                        "shifted", "challenged_this_turn", "undamaged",
                        "at_location", "no_keyword", "has_under", "challenging"))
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
            S.has_classification(g, c, x) for x in filt["classification_any"]):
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
    amount = eff.get("amount", 1)
    if amount == "source_strength":            # Olaf - Carrot Enthusiast
        amount = g.eff_strength(me) if me is not None and S._obj_is_char(me) else 0
    pool = [c for c in g.my_chars(p)
            if not (eff.get("exclude_self") and me is not None
                    and c.uid == getattr(me, "uid", None))
            and _matches(g, c, eff.get("filter"))]
    if eff.get("count"):                        # "chosen" -- the best quester
        pool = sorted(pool, key=lambda c: (not c.exerted, g.eff_lore(c)),
                      reverse=True)[:eff["count"]]
    for c in pool:
        for stat, amt in (eff.get("grants") or
                          {eff.get("stat", "str"): amount}).items():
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
            and (me is None or c.uid != getattr(me, "uid", None))
            and S._char_matches(g, c, eff.get("filter"))]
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


@effect("if")
def _if(g, p, ctx, eff):
    """Run 'then' only if 'condition' holds now (The Lamp's two halves)."""
    if S.check_condition(g, p, ctx, eff.get("condition")):
        if eff.get("then"):
            S.apply_effect(g, p, ctx, eff["then"])
    elif eff.get("else"):
        S.apply_effect(g, p, ctx, eff["else"])


@effect("shuffle_discard_into_deck")
def _shuffle_discard_into_deck(g, p, ctx, eff):
    """Shuffle every matching card from your discard into your deck
    (Chernabog - Evildoer: character cards; Magic Broom - Swift Cleaner:
    Broom cards)."""
    pl = g.players[p]
    moved = [c for c in pl.discard if S._card_matches(c, eff.get("filter"))]
    if not moved:
        return
    for c in moved:
        pl.discard.remove(c)
        pl.deck.append(c)
    g.rng.shuffle(pl.deck)
    g.emit(f"schema: shuffles {len(moved)} card(s) from discard into deck")


@effect("stat_all")
def _stat_all(g, p, ctx, eff):
    """Every character (side: all / yours / opposing) gets +N <stat>
    (Kida - Protector of Atlantis: all characters -3 Strength)."""
    owners = {"opposing": g.opponents(p), "yours": [p],
              "all": g.seat_order(p)}[eff.get("side", "all")]
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    for c in list(g.chars.values()):
        if c.owner in owners:
            g.effects.append({"kind": eff.get("stat", "str"), "target": c.uid,
                              "amount": eff.get("amount", -1), "until": until})


@effect("heal_location")
def _heal_location(g, p, ctx, eff):
    """Remove up to N damage from chosen location of yours (Quick Patch)."""
    locs = [l for l in g.my_locs(p) if l.damage > 0]
    if locs:
        l = max(locs, key=lambda l: l.damage)
        l.damage = max(0, l.damage - eff.get("amount", 2))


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


@effect("banish_source_then")
def _banish_source_then(g, p, ctx, eff):
    """Banish this character to run 'then' (Chernabog's Followers)."""
    me = _src(ctx)
    if me is None or not S._obj_is_char(me) or me.uid not in g.chars:
        return
    g.banish_char(me, cause="effect")
    if eff.get("then") and g.winner is None:
        S.apply_effect(g, p, ctx, eff["then"])



@effect("gain_lore_item_cost")
def _gain_lore_item_cost(g, p, ctx, eff):
    """Gain lore equal to the cost of one of your items in play (Magica De
    Spell - The Midas Touch). Picks the costliest."""
    if g.items[p]:
        n = max(i.card.cost for i in g.items[p])
        if n:
            g.gain_lore(p, n, "item cost")


@effect("return_item_by_strength")
def _return_item_by_strength(g, p, ctx, eff):
    """Return chosen item with cost up to this character's Strength to its
    player's hand (Magica De Spell - Thieving Sorceress). Heuristic: the
    costliest opposing item."""
    me = _src(ctx)
    cap = g.eff_strength(me) if me is not None and S._obj_is_char(me) else 0
    cands = [i for q in g.opponents(p) for i in g.items[q]
             if i.card.cost <= cap and not S.item_has_ward(g, i)]
    if not cands:
        return
    it = max(cands, key=lambda i: i.card.cost)
    g.items[it.owner].remove(it)
    g.players[it.owner].hand.append(it.card)
    g.emit(f"schema: returns {it.card.base_name} to P{it.owner}'s hand")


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



@effect("return_all_opposing")
def _return_all_opposing(g, p, ctx, eff):
    """Return all opposing characters to their players' hands (Milo Thatch -
    King of Atlantis)."""
    for c in list(g.opp_chars(p)):
        g.chars.pop(c.uid, None)
        g.players[c.owner].hand.append(c.card)
        g.players[c.owner].discard.extend(list(c.under) + list(c.boosted))
        note_returned(g, c)


@effect("gain_lore_loc")
def _gain_lore_loc(g, p, ctx, eff):
    """Gain lore equal to the Lore of the location just moved to (Peter Pan -
    Lost Boy Leader)."""
    loc = ctx.get("loc")
    if loc is not None:
        n = g.loc_lore(loc)
        if n:
            g.gain_lore(p, n, "location's Lore")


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


@effect("move_self_to_played")
def _move_self_to_played(g, p, ctx, eff):
    """Move this character to the location just played, for free (Jim
    Hawkins - Space Traveler)."""
    me = _src(ctx)
    loc = ctx.get("played_obj")
    if me is None or loc is None or loc.uid not in g.locs \
            or not S._obj_is_char(me) or me.location == loc.uid:
        return
    S._move_char_to(g, me, loc)


@effect("lose_keyword")
def _lose_keyword(g, p, ctx, eff):
    """This character loses a keyword this turn (Maui - Soaring Demigod
    loses Reckless)."""
    me = _src(ctx)
    if me is not None:
        g.effects.append({"kind": "lose_" + eff.get("keyword", "reckless"),
                          "target": me.uid, "amount": 0, "until": "eot"})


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


@effect("move_n_to_location")
def _move_n_to_location(g, p, ctx, eff):
    """Move up to N characters of yours to the same location for free
    (Voyage). Heuristic: the highest-Lore location; movers not there yet,
    ones at no location first."""
    locs = list(g.my_locs(p))
    if not locs:
        return
    loc = max(locs, key=lambda l: (g.loc_lore(l), g.eff_loc_willpower(l)))
    movers = sorted([c for c in g.my_chars(p) if c.location != loc.uid],
                    key=lambda c: (c.location is None, g.eff_lore(c)),
                    reverse=True)
    moved = movers[:eff.get("count", 2)]
    for c in moved:
        S._move_char_to(g, c, loc)
    if eff.get("lore_per") and moved:
        g.gain_lore(p, eff["lore_per"] * len(moved), "characters moved")


@effect("discard_to_top")
def _discard_to_top(g, p, ctx, eff):
    """Put a matching card from your discard on the top of your deck (Gyro
    Gearloose - Gadget Whiz: an item card). Picks the costliest."""
    pl = g.players[p]
    pool = [c for c in pl.discard if S._card_matches(c, eff.get("filter"))]
    if pool:
        c = max(pool, key=lambda c: c.cost)
        pl.discard.remove(c)
        pl.deck.append(c)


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
        S._ink_facedown(g, p, it.card)


@effect("gain_lore_best_char")
def _gain_lore_best_char(g, p, ctx, eff):
    """Choose a character of yours and gain lore equal to their Lore (Lucky
    Dime)."""
    pool = list(g.my_chars(p))
    if pool:
        n = max(g.eff_lore(c) for c in pool)
        if n:
            g.gain_lore(p, n, "character's Lore")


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


@effect("loc_challenge_buff")
def _loc_challenge_buff(g, p, ctx, eff):
    """Your characters get +N Strength while challenging a location this turn
    (Olympus Would Be That Way)."""
    g.effects.append({"kind": "loc_challenge_str", "target": None, "owner": p,
                      "amount": eff.get("amount", 3), "until": "eot"})


@effect("banish_loc_or_item")
def _banish_loc_or_item(g, p, ctx, eff):
    """Banish chosen location or item (Rise of the Titans). Heuristic: the
    costliest opposing one."""
    cands = [("loc", l) for l in g.opp_locs(p)] + \
        [("item", i) for q in g.opponents(p) for i in g.items[q]
         if not S.item_has_ward(g, i)]
    if not cands:
        return
    kind, obj = max(cands, key=lambda t: t[1].card.cost)
    if kind == "loc":
        g.banish_loc(obj)
    else:
        g.banish_item(obj)
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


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
    g._play_card(p, song, {}, free=True)
    if song in pl.discard:
        pl.discard.remove(song)
        pl.deck.insert(0, song)


@effect("ready_source_item")
def _ready_source_item(g, p, ctx, eff):
    """Ready this item (Robin's Bow A BIT OF A LARK)."""
    it = ctx.get("source")
    if it is not None and hasattr(it, "exerted") and not S._obj_is_char(it):
        it.exerted = False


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


@effect("tutor_to_top")
def _tutor_to_top(g, p, ctx, eff):
    """Search your deck for a matching card, reveal it, shuffle, and put it
    on top (Alma Madrigal - Family Matriarch). Picks the costliest."""
    pl = g.players[p]
    pool = [c for c in pl.deck if S._card_matches(c, eff.get("filter"))]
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
    n = sum(1 for c in pool if S._char_matches(g, c, eff.get("filter")))
    if n:
        g.draw(p, n)


@effect("punisher")
def _punisher(g, p, ctx, eff):
    """Each opponent may choose and discard a card; for each who doesn't,
    you gain lore / draw (Sign the Scroll, Ursula's Trickery). An opponent
    with a card in hand discards their worst one."""
    for q in S._opp_players(g, p, ctx, "each"):
        if g.players[q].hand:
            c = A._worst_hand_card(g, q)
            g.players[q].hand.remove(c)
            g.discard_card(q, c)
            continue
        if eff.get("lore"):
            g.gain_lore(p, eff["lore"], "punisher")
        if eff.get("draw"):
            g.draw(p, eff["draw"])


@effect("set_turn_flag")
def _set_turn_flag(g, p, ctx, eff):
    """Remember something about this source for the rest of the turn; read
    by the turn_flag condition (Noi - Acrobatic Baby)."""
    me = _src(ctx)
    g.turn_flags.add(("lflag", eff.get("flag"), getattr(me, "uid", None)))


@effect("others_no_quest")
def _others_no_quest(g, p, ctx, eff):
    """Your other characters can't quest for the rest of this turn
    (Isabela Madrigal - Golden Child)."""
    me = _src(ctx)
    for c in g.my_chars(p):
        if me is None or c.uid != getattr(me, "uid", None):
            g.turn_flags.add(("no_quest", c.uid))


@effect("opp_exert_one_no_ready")
def _opp_exert_one_no_ready(g, p, ctx, eff):
    """Each opponent chooses and exerts one of their characters; those can't
    ready at the start of their next turn (Ursula's Plan). They pick their
    least valuable ready character."""
    for q in S._opp_players(g, p, ctx, "each"):
        pool = [c for c in g.my_chars(q) if not c.exerted] or list(g.my_chars(q))
        if not pool:
            continue
        c = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
        g.exert(c)
        g.effects.append({"kind": "no_ready", "target": c.uid, "amount": 0,
                          "until": None})


@effect("buff_per_hand")
def _buff_per_hand(g, p, ctx, eff):
    """Chosen character gets +1 Strength this turn for each card in your
    hand (Triton's Trident)."""
    pool = [c for c in g.my_chars(p) if not c.exerted] or list(g.my_chars(p))
    if pool:
        c = max(pool, key=lambda c: g.eff_strength(c))
        g.effects.append({"kind": "str", "target": c.uid,
                          "amount": len(g.players[p].hand), "until": "eot"})


@effect("opp_return_one")
def _opp_return_one(g, p, ctx, eff):
    """Each opponent chooses one of their characters and returns it to their
    hand (Gunther - Interior Designer). They pick their cheapest."""
    for q in S._opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(q))
        if pool:
            c = min(pool, key=lambda c: (c.card.cost, g.eff_lore(c)))
            g.chars.pop(c.uid, None)
            g.players[q].hand.append(c.card)
            g.players[q].discard.extend(list(c.under) + list(c.boosted))
            note_returned(g, c)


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
    if me is not None and S._obj_is_char(me):
        g.banish_char(me, cause="effect")


@effect("noop")
def _noop(g, p, ctx, eff):
    """Hidden information the engine doesn't model (The Fates - Only One
    Eye: look at the top card of each opponent's deck)."""
    return


@effect("pump_by_chosen_strength")
def _pump_by_chosen_strength(g, p, ctx, eff):
    """This character gets +Strength equal to the Strength of chosen
    character this turn (Zeus - Mr. Lightning Bolts). Picks the strongest
    character in play."""
    me = _src(ctx)
    pool = [c for c in g.chars.values()]
    if me is None or not pool:
        return
    n = max(g.eff_strength(c) for c in pool)
    g.effects.append({"kind": "str", "target": me.uid, "amount": n,
                      "until": "eot"})


@effect("bounce_discard_random")
def _bounce_discard_random(g, p, ctx, eff):
    """Return chosen character to their player's hand, then that player
    discards a card at random (We Don't Talk About Bruno)."""
    tgt = A._best_opp_char(g, p)
    if tgt is None:
        return
    q = tgt.owner
    g.chars.pop(tgt.uid, None)
    g.players[q].hand.append(tgt.card)
    g.players[q].discard.extend(list(tgt.under) + list(tgt.boosted))
    note_returned(g, tgt)
    hand = g.players[q].hand
    if hand:
        c = hand[g.rng.randrange(len(hand))]
        hand.remove(c)
        g.discard_card(q, c)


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


@effect("exert_item_then")
def _exert_item_then(g, p, ctx, eff):
    """Exert one of your ready items as a cost, then run 'then' (Aurora -
    Lore Guardian ROYAL INVENTORY)."""
    pool = [i for i in g.items[p] if not i.exerted]
    if not pool:
        return
    it = min(pool, key=lambda i: (bool(S.activated_entries(i.card.name)), i.card.cost))
    it.exerted = True
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


@effect("banish_item_owner_lore")
def _banish_item_owner_lore(g, p, ctx, eff):
    """Banish chosen item; its player gains N lore (Glean). Prefers an
    opposing item."""
    cands = [i for q in g.opponents(p) for i in g.items[q]
             if not S.item_has_ward(g, i)]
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
    if eff.get("bonus_filter") and S._char_matches(g, ch, eff["bonus_filter"]):
        n = eff.get("amount_if", n)
    g.remove_damage(ch, n)


@effect("damage_count")
def _damage_count(g, p, ctx, eff):
    """Deal damage to chosen character equal to the number of your
    characters matching a filter (Mickey Mouse - Playful Sorcerer)."""
    me = _src(ctx)
    n = sum(1 for c in g.my_chars(p) if S._char_matches(g, c, eff.get("filter"))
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
    for q in S._opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(q))
        if not pool:
            continue
        safe = [c for c in pool if g.eff_willpower(c) - c.damage > n]
        c = min(safe or pool, key=lambda c: (g.eff_lore(c), c.card.cost))
        g.deal_damage(c, n)


@effect("buff_here")
def _buff_here(g, p, ctx, eff):
    """Chosen character at this location gets +N Strength this turn
    (Training Grounds)."""
    loc = _src(ctx)
    pool = [c for c in g.my_chars(p) if c.location == getattr(loc, "uid", -1)]
    if pool:
        c = max(pool, key=lambda c: (not c.exerted, g.eff_strength(c)))
        g.effects.append({"kind": eff.get("stat", "str"), "target": c.uid,
                          "amount": eff.get("amount", 1), "until": "eot"})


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


@effect("banished_loc_to_inkwell")
def _banished_loc_to_inkwell(g, p, ctx, eff):
    """Put the banished location card into your inkwell facedown and exerted
    (Triton - Young Prince)."""
    loc = ctx.get("loc")
    pl = g.players[p]
    if loc is not None and loc.card in pl.discard:
        pl.discard.remove(loc.card)
        S._ink_facedown(g, p, loc.card)


@effect("discard_char_to_inkwell")
def _discard_char_to_inkwell(g, p, ctx, eff):
    """Put a character card from your discard into your inkwell facedown and
    exerted (Great Stone Dragon). The cheapest."""
    pl = g.players[p]
    pool = [c for c in pl.discard if S._card_matches(c, eff.get("filter") or CHAR_F)]
    if pool:
        c = min(pool, key=lambda c: c.cost)
        pl.discard.remove(c)
        S._ink_facedown(g, p, c)


CHAR_F = {"card_type": "character"}


@effect("opp_reveal_top_char")
def _opp_reveal_top_char(g, p, ctx, eff):
    """Each opponent reveals the top card of their deck; a character card
    goes to their hand, anything else to the bottom (Daisy Duck - Donald's
    Date)."""
    for q in S._opp_players(g, p, ctx, "each"):
        pl = g.players[q]
        if not pl.deck:
            continue
        c = pl.deck.pop()
        if c.is_character:
            pl.hand.append(c)
        else:
            pl.deck.insert(0, c)


@effect("rfd_then_if")
def _rfd_then_if(g, p, ctx, eff):
    """Return a matching card from your discard to your hand; if it also
    matches 'if_filter', run 'then' (Wreck-It Ralph - Admiral Underpants:
    a Princess -> gain 2 lore). Prefers a card that triggers the bonus."""
    pl = g.players[p]
    pool = [c for c in pl.discard if S._card_matches(c, eff.get("filter"))]
    if not pool:
        return
    bonus = eff.get("if_filter")
    c = max(pool, key=lambda c: (bool(bonus and S._card_matches(c, bonus)), c.cost))
    pl.discard.remove(c)
    pl.hand.append(c)
    if bonus and S._card_matches(c, bonus) and eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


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


@effect("banish_source_loc_then")
def _banish_source_loc_then(g, p, ctx, eff):
    """Banish this location to run 'then' (Pride Lands - Jungle Oasis)."""
    loc = ctx.get("source")
    if loc is None or loc.uid not in g.locs:
        return
    g.banish_loc(loc)
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


@effect("repeat")
def _repeat(g, p, ctx, eff):
    """Run 'effect' once per counted thing (Maleficent - Formidable Queen:
    for each of your characters named Maleficent)."""
    filt = eff.get("per_own")
    n = sum(1 for c in g.my_chars(p) if S._char_matches(g, c, filt)) \
        if filt is not None else eff.get("times", 1)
    if not eff.get("effect"):
        return
    for _ in range(n):
        S.apply_effect(g, p, ctx, eff["effect"])
        if g.winner is not None:
            return


@effect("opponents_draw")
def _opponents_draw(g, p, ctx, eff):
    for q in S._opp_players(g, p, ctx, "each"):
        g.draw(q, eff.get("amount", 1))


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


@effect("we_know_the_way")
def _we_know_the_way(g, p, ctx, eff):
    """Shuffle chosen card from your discard into your deck, reveal the top
    card: same name -> play it free, else put it into your hand (We Know
    the Way). Shuffles the costliest card."""
    pl = g.players[p]
    if not pl.discard:
        return
    c = max(pl.discard, key=lambda c: c.cost)
    pl.discard.remove(c)
    pl.deck.append(c)
    g.rng.shuffle(pl.deck)
    top = pl.deck.pop()
    if top.name == c.name and not top.is_action:
        g._play_card(p, top, {}, free=True)
    elif top.name == c.name:
        g._play_card(p, top, {}, free=True)
    else:
        pl.hand.append(top)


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


@effect("gain_lore_tiers")
def _gain_lore_tiers(g, p, ctx, eff):
    """Maximus - Team Champion: 2 lore with a 5+ Strength character, 5 with a
    10+ one."""
    s_ = max((g.eff_strength(c) for c in g.my_chars(p)), default=0)
    for need, amt in sorted(eff.get("tiers", [[5, 2], [10, 5]]), reverse=True):
        if s_ >= need:
            g.gain_lore(p, amt, "tiers")
            return


@effect("look_play_rest_discard")
def _look_play_rest_discard(g, p, ctx, eff):
    """Look at the top N; you may play a matching card for free; the rest go
    to your discard (Robin Hood - Sharpshooter)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    pool = [c for c in looked if S._card_matches(c, eff.get("filter"))]
    pick = max(pool, key=lambda c: c.cost) if pool else None
    rest = [c for c in looked if c is not pick]
    if eff.get("rest") == "bottom":
        for c in rest:
            pl.deck.insert(0, c)
    else:
        pl.discard.extend(rest)
        S.dispatch_self_mill(g, p, rest)
    if pick is not None:
        g._play_card(p, pick, {}, free=True)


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


@effect("ready_then_if")
def _ready_then_if(g, p, ctx, eff):
    """Ready chosen character of yours (can't quest this turn); if it matches
    a filter, run 'then' (Evil Comes Prepared: a Villain -> gain 1 lore)."""
    pool = [c for c in g.my_chars(p) if c.exerted]
    if not pool:
        return
    bonus = eff.get("if_filter")
    c = max(pool, key=lambda c: (bool(bonus and S._char_matches(g, c, bonus)),
                                 g.eff_strength(c)))
    c.exerted = False
    g.turn_flags.add(("no_quest", c.uid))
    if bonus and S._char_matches(g, c, bonus) and eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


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


@effect("move_here_to_other")
def _move_here_to_other(g, p, ctx, eff):
    """Exert chosen character here and deal them N damage to move them to
    another location for free (Sugar Rush Speedway - Starting Line)."""
    loc = ctx.get("source")
    pool = [c for c in g.my_chars(p) if c.location == getattr(loc, "uid", -1)
            and not c.exerted and g.eff_willpower(c) - c.damage > eff.get("amount", 1)]
    others = [l for l in g.my_locs(p) if l is not loc]
    if not pool or not others:
        return
    c = max(pool, key=lambda c: g.eff_lore(c))
    c.exerted = True
    g.deal_damage(c, eff.get("amount", 1))
    if c.uid in g.chars:
        S._move_char_to(g, c, max(others, key=lambda l: g.loc_lore(l)))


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
    g._play_card(p, c, {}, free=True)
    obj = next((i for i in g.items[p] if i.card is c), None)
    if obj is not None:
        obj.exerted = True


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
    pool = [c for c in pl.deck if S._card_matches(c, eff.get("filter"))]
    if not pool:
        return
    cap = pl.ink_total + 1
    c = max(pool, key=lambda c: (c.cost <= cap, c.cost))
    pl.deck.remove(c)
    pl.hand.append(c)
    g.rng.shuffle(pl.deck)


@effect("banish_items_draw")
def _banish_items_draw(g, p, ctx, eff):
    """Banish any number of your items, then draw a card for each (Royal
    Tantrum). Banishes exerted items and ones with no ongoing ability."""
    items = [i for i in g.items[p]
             if i.exerted or not S.entries_for(i.card.name, "static")]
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
            and S._char_matches(g, ch, eff["bonus_filter"]):
        n = eff.get("amount_if", n)
    tgt = A._best_opp_char(g, p)
    if tgt is not None:
        g.deal_damage(tgt, n)


@effect("discard_hand_draw")
def _discard_hand_draw(g, p, ctx, eff):
    """Discard your hand to draw N (Doc - Bold Knight)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        g.discard_card(p, c)
    g.draw(p, eff.get("amount", 2))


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


@effect("grant_activation")
def _grant_activation(g, p, ctx, eff):
    """Your characters gain an activated ability this turn (Food Fight!:
    '[Exert], 1 Ink - Deal 1 damage to chosen character')."""
    me = _src(ctx)
    g.effects.append({"kind": "granted_activated", "target": None, "owner": p,
                      "amount": 0, "entry": eff.get("entry"),
                      "filter": eff.get("filter"), "until": "eot",
                      "exclude": getattr(me, "uid", None)
                      if eff.get("exclude_self") else None})


@effect("exert_self")
def _exert_self(g, p, ctx, eff):
    """This character becomes exerted (Dale - Friend in Need enters play
    exerted unless you have Chip)."""
    me = _src(ctx)
    if me is not None and S._obj_is_char(me):
        me.exerted = True


@effect("protect_chosen_own")
def _protect_chosen_own(g, p, ctx, eff):
    """Chosen character of yours can't be challenged until the start of your
    next turn (Kanga - Nurturing Mother, Safe and Sound). Picks your best
    exerted character (ready ones can't be challenged anyway)."""
    pool = list(g.my_chars(p))
    if not pool:
        return
    c = max(pool, key=lambda c: (c.exerted, g.eff_lore(c) + c.card.cost))
    g.effects.append({"kind": "protected", "target": c.uid, "amount": 0, "until": p})


@effect("ready_self_locked")
def _ready_self_locked(g, p, ctx, eff):
    """Ready this character; it can't quest or challenge for the rest of
    this turn (Mr. Litwak - Arcade Owner)."""
    me = _src(ctx)
    if me is None or not S._obj_is_char(me):
        return
    me.exerted = False
    g.turn_flags.add(("no_quest", me.uid))
    g.effects.append({"kind": "no_challenge", "target": me.uid, "amount": 0,
                      "until": "eot"})


@effect("debuff_count")
def _debuff_count(g, p, ctx, eff):
    """Chosen opposing character loses Strength equal to the number of your
    characters (Rescue Rangers Away!)."""
    n = len(list(g.my_chars(p)))
    tgt = A._best_opp_char(g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt is not None and n:
        g.effects.append({"kind": "str", "target": tgt.uid, "amount": -n,
                          "until": "eot" if eff.get("duration", "eot") == "eot" else p})


@effect("tax_or_debuff")
def _tax_or_debuff(g, p, ctx, eff):
    """The challenging character gets -N Strength this turn unless their
    player pays M Ink (Tiana - Restaurant Owner). They pay when they can."""
    atk = ctx.get("char")
    if atk is None or atk.uid not in g.chars:
        return
    q = atk.owner
    if g.players[q].ink_ready >= eff.get("ink", 3):
        g.pay_ink(q, eff.get("ink", 3))
        g.emit(f"P{q} pays {eff.get('ink', 3)} to avoid the penalty")
        return
    g.effects.append({"kind": "str", "target": atk.uid,
                      "amount": -eff.get("amount", 3), "until": "eot"})


@effect("reveal_chain")
def _reveal_chain(g, p, ctx, eff):
    """Reveal the top card; while it matches put it into your hand and
    repeat; else put it on the top or bottom (Sisu - Uniting Dragon)."""
    pl = g.players[p]
    while pl.deck:
        top = pl.deck[-1]
        if S._card_matches(top, eff.get("filter")):
            pl.hand.append(pl.deck.pop())
            continue
        if S._card_value(g, p, top) < 2:
            pl.deck.insert(0, pl.deck.pop())
        break


@effect("opponents_mill")
def _opponents_mill(g, p, ctx, eff):
    """Each opponent puts the top N cards of their deck into their discard
    (A Very Merry Unbirthday, Mad Hatter's Teapot)."""
    for q in S._opp_players(g, p, ctx, "each"):
        pl = g.players[q]
        cards = [pl.deck.pop() for _ in range(min(eff.get("amount", 1), len(pl.deck)))]
        pl.discard.extend(cards)
        if cards:
            S.dispatch_self_mill(g, q, cards)


@effect("hand_to_bottom")
def _hand_to_bottom(g, p, ctx, eff):
    """Put all the cards in your hand on the bottom of your deck (Genie -
    Wonderful Trickster)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        pl.deck.insert(0, c)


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


@effect("gain_lore_opp_damage")
def _gain_lore_opp_damage(g, p, ctx, eff):
    """Gain lore equal to the damage on chosen opposing character (Go Go
    Tomago - Darting Dynamo)."""
    tgt = A._best_opp_char(g, p, key=lambda c: c.damage)
    if tgt is not None and tgt.damage:
        g.gain_lore(p, tgt.damage, "damage on chosen character")


@effect("return_all_exerted")
def _return_all_exerted(g, p, ctx, eff):
    """Return all other exerted characters to their players' hands (Jasmine -
    Royal Commodore)."""
    me = _src(ctx)
    for c in list(g.chars.values()):
        if c.exerted and (me is None or c.uid != getattr(me, "uid", None)):
            g.chars.pop(c.uid, None)
            g.players[c.owner].hand.append(c.card)
            g.players[c.owner].discard.extend(list(c.under) + list(c.boosted))
            note_returned(g, c)


@effect("exert_item_no_ready")
def _exert_item_no_ready(g, p, ctx, eff):
    """Exert chosen opposing item; it can't ready at the start of its next
    turn (Heihei - Not-So-Tricky Chicken). The costliest ready one."""
    cands = [i for q in g.opponents(p) for i in g.items[q]
             if not i.exerted and not S.item_has_ward(g, i)]
    if not cands:
        return
    it = max(cands, key=lambda i: i.card.cost)
    it.exerted = True
    g.effects.append({"kind": "no_ready", "target": it.uid, "amount": 0, "until": None})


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


@effect("return_own_item_then")
def _return_own_item_then(g, p, ctx, eff):
    """Return one of your items to your hand to run 'then' (Yokai -
    Enigmatic Inventor). The cheapest exerted / used one."""
    items = list(g.items[p])
    if not items:
        return
    it = min(items, key=lambda i: (not i.exerted, i.card.cost))
    g.items[p].remove(it)
    g.players[p].hand.append(it.card)
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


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


@effect("debuff_per_named_items")
def _debuff_per_named_items(g, p, ctx, eff):
    """Chosen character gets -1 Strength this turn for each of your items
    with a name (Microbots)."""
    n = sum(1 for i in g.items[p] if i.card.base_name == eff.get("name"))
    tgt = A._best_opp_char(g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt is not None and n:
        g.effects.append({"kind": "str", "target": tgt.uid, "amount": -n,
                          "until": "eot"})


@effect("kakamora_chief")
def _kakamora_chief(g, p, ctx, eff):
    """Draw a card, then choose and discard a card to deal 1 damage to chosen
    character or location; 3 if a Pirate character card was discarded
    (Kakamora - Pirate Chief)."""
    g.draw(p, 1)
    hand = g.players[p].hand
    if not hand:
        return
    pir = [c for c in hand if c.is_character and "Pirate" in c.classifications]
    c = min(pir, key=lambda c: c.cost) if pir else A._worst_hand_card(g, p)
    hand.remove(c)
    g.discard_card(p, c)
    S.apply_effect(g, p, ctx, {"type": "damage_char_or_loc",
                               "amount": 3 if c in pir else 1})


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


@effect("damage_char_or_loc_here")
def _damage_char_or_loc_here(g, p, ctx, eff):
    """Deal damage to chosen character or location equal to the number of
    your characters here (Treasure Mountain)."""
    loc = ctx.get("source")
    n = sum(1 for c in g.my_chars(p) if c.location == getattr(loc, "uid", -1))
    if n:
        S.apply_effect(g, p, ctx, {"type": "damage_char_or_loc", "amount": n})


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


@effect("play_self_from_discard_exerted")
def _play_self_from_discard_exerted(g, p, ctx, eff):
    """Play this card from your discard; it enters play exerted (Lilo -
    Escape Artist)."""
    card = ctx.get("card")
    pl = g.players[p]
    if card not in pl.discard:
        return
    pl.discard.remove(card)
    g._play_card(p, card, {"exerted": True}, free=False) \
        if pl.ink_ready >= g.play_cost(p, card) else pl.discard.append(card)


@effect("protect_source")
def _protect_source(g, p, ctx, eff):
    """This character can't be challenged until the start of your next turn
    (Isabela Madrigal - In the Moment)."""
    me = _src(ctx)
    if me is not None and S._obj_is_char(me):
        g.effects.append({"kind": "protected", "target": me.uid, "amount": 0,
                          "until": p})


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
        S._ink_facedown(g, p, pl.deck.pop())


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


@effect("play_from_inkwell")
def _play_from_inkwell(g, p, ctx, eff):
    """Look at the cards in your inkwell; you may play a matching card from
    there for free (Pongo - Dear Old Dad: a Puppy character)."""
    pl = g.players[p]
    pool = [c for c in pl.ink_cards if S._card_matches(c, eff.get("filter"))]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    pl.ink_cards.remove(c)
    pl.ink_total -= 1
    if pl.ink_well > pl.ink_total:
        pl.ink_well = pl.ink_total
    g._play_card(p, c, {}, free=True)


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


@effect("debuff_by_source_lore")
def _debuff_by_source_lore(g, p, ctx, eff):
    """Chosen opposing character loses Strength equal to this character's
    Lore (Minnie Mouse - Storyteller)."""
    me = _src(ctx)
    n = g.eff_lore(me) if me is not None and S._obj_is_char(me) else 0
    tgt = A._best_opp_char(g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt is not None and n:
        g.effects.append({"kind": "str", "target": tgt.uid, "amount": -n,
                          "until": "eot" if eff.get("duration", "eot") == "eot" else p})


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


@effect("put_damage_triggering")
def _put_damage_triggering(g, p, ctx, eff):
    """Put N damage counters on the triggering character (Queen of Hearts -
    Unpredictable Bully). Counters are placed, not dealt."""
    ch = ctx.get("char")
    if ch is None or ch.uid not in g.chars:
        return
    ch.damage += eff.get("amount", 1)
    g.check_banish(ch)


@effect("discard_own_hand")
def _discard_own_hand(g, p, ctx, eff):
    """Discard your hand (Shere Khan - Infamous Tiger)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        g.discard_card(p, c)


@effect("opponents_discard_random")
def _opponents_discard_random(g, p, ctx, eff):
    for q in S._opp_players(g, p, ctx, "each"):
        if discard_protected(g, q) or discard_protected_always(g, q):
            continue
        hand = g.players[q].hand
        if hand:
            c = hand[g.rng.randrange(len(hand))]
            hand.remove(c)
            g.discard_card(q, c)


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


@effect("banish_own_items_then")
def _banish_own_items_then(g, p, ctx, eff):
    """Banish N of your items to run 'then' (Beast - Frustrated Designer)."""
    n = eff.get("count", 2)
    items = sorted(g.items[p], key=lambda i: (bool(S.entries_for(i.card.name, "static")),
                                               i.card.cost))
    if len(items) < n:
        return
    for it in items[:n]:
        g.banish_item(it)
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


@effect("maurice")
def _maurice(g, p, ctx, eff):
    """Banish chosen item of yours to draw a card; if it was Maurice's
    Machine, also banish chosen character with 2 Strength or less (Maurice -
    Unconventional Inventor)."""
    items = list(g.items[p])
    if not items:
        return
    machine = [i for i in items if i.card.base_name == "Maurice's Machine"]
    it = machine[0] if machine else min(items, key=lambda i: i.card.cost)
    g.banish_item(it)
    g.draw(p, 1)
    if machine:
        tgt = A._best_opp_char(g, p, cond=lambda gg, c: gg.eff_strength(c) <= 2)
        if tgt is not None:
            g.banish_char(tgt, cause="effect")


@effect("damage_all_chars")
def _damage_all_chars(g, p, ctx, eff):
    """Deal N damage to each character in play (Lyle Tiberius Rourke -
    Crystallized Mercenary)."""
    for c in list(g.chars.values()):
        if c.uid in g.chars:
            g.deal_damage(c, eff.get("amount", 2))
            if g.winner is not None:
                return


@effect("ink_hand")
def _ink_hand(g, p, ctx, eff):
    """Put all cards from your hand into your inkwell facedown and exerted
    (Heihei - Expanded Consciousness)."""
    pl = g.players[p]
    for c in list(pl.hand):
        pl.hand.remove(c)
        S._ink_facedown(g, p, c)


@effect("look2_ink_one_top")
def _look2_ink_one_top(g, p, ctx, eff):
    """Look at the top 2; one into your inkwell facedown and exerted, the
    other on top (Kida - Creative Thinker)."""
    pl = g.players[p]
    n = min(2, len(pl.deck))
    if not n:
        return
    looked = sorted([pl.deck.pop() for _ in range(n)],
                    key=lambda c: S._card_value(g, p, c))
    S._ink_facedown(g, p, looked.pop(0))
    pl.deck.extend(looked)


@effect("banished_char_to_inkwell")
def _banished_char_to_inkwell(g, p, ctx, eff):
    """Put the banished character's card into your inkwell facedown and
    exerted (Pepper - Quick-Thinking Puppy)."""
    ch = ctx.get("char")
    pl = g.players[p]
    if ch is not None and ch.card in pl.discard:
        pl.discard.remove(ch.card)
        S._ink_facedown(g, p, ch.card)


@effect("look_n_one_top")
def _look_n_one_top(g, p, ctx, eff):
    """Look at the top N of your deck; one on top, the rest on the bottom
    (Water Has Memory)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    if not n:
        return
    looked = sorted([pl.deck.pop() for _ in range(n)],
                    key=lambda c: S._card_value(g, p, c))
    best = looked.pop()
    for c in looked:
        pl.deck.insert(0, c)
    pl.deck.append(best)


@effect("protect_all_own")
def _protect_all_own(g, p, ctx, eff):
    """Your characters can't be challenged until the start of your next turn
    (Restoring Atlantis)."""
    for c in g.my_chars(p):
        g.effects.append({"kind": "protected", "target": c.uid, "amount": 0,
                          "until": p})


@effect("no_sing_all")
def _no_sing_all(g, p, ctx, eff):
    """Characters can't exert to sing songs until the start of your next turn
    (Gantu - Experienced Enforcer)."""
    g.effects.append({"kind": "no_sing_global", "target": None, "owner": p,
                      "amount": 0, "until": p})


@effect("buff_per_other_chars")
def _buff_per_other_chars(g, p, ctx, eff):
    """Chosen character of yours gets +1 Strength this turn for each (other)
    character you have in play (Tramp - Enterprising Dog, He's A Tramp)."""
    me = _src(ctx)
    n = sum(1 for c in g.my_chars(p)
            if not (eff.get("other") and c.uid == getattr(me, "uid", None)))
    pool = [c for c in g.my_chars(p) if not c.exerted] or list(g.my_chars(p))
    if not pool or not n:
        return
    c = max(pool, key=lambda c: g.eff_strength(c))
    g.effects.append({"kind": "str", "target": c.uid, "amount": n, "until": "eot"})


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


@effect("debuff_grant")
def _debuff_grant(g, p, ctx, eff):
    """Chosen opposing character gets -N Strength and gains keywords
    (Kaa - Hypnotizing Python: -2 and Reckless until your next turn)."""
    tgt = A._best_opp_char(g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt is None:
        return
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": -eff.get("amount", 2), "until": until})
    for k in eff.get("keywords", []):
        g.effects.append({"kind": k, "target": tgt.uid, "amount": 0, "until": until})


@effect("discard_all_to_inkwell")
def _discard_all_to_inkwell(g, p, ctx, eff):
    """Put all matching cards from your discard into your inkwell facedown and
    exerted (Perdita - Determined Mother: Puppy character cards)."""
    pl = g.players[p]
    for c in [c for c in pl.discard if S._card_matches(c, eff.get("filter"))]:
        pl.discard.remove(c)
        S._ink_facedown(g, p, c)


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


@effect("buff_banish_eot")
def _buff_banish_eot(g, p, ctx, eff):
    """Chosen character of yours gets +N Strength this turn; at the end of
    your turn, banish them (Candy Drift). Picks a ready character that can
    still challenge, else skips the banish risk on no one."""
    pool = [c for c in g.my_chars(p) if not c.exerted
            and (g.is_dry(c) or g.has_rush(c))]
    if not pool:
        return
    c = min(pool, key=lambda c: (g.eff_lore(c), c.card.cost))
    g.effects.append({"kind": "str", "target": c.uid,
                      "amount": eff.get("amount", 5), "until": "eot"})
    g.effects.append({"kind": "banish_at_eot", "target": c.uid, "amount": 0,
                      "until": "eot"})


@effect("gain_lore_opp_lore")
def _gain_lore_opp_lore(g, p, ctx, eff):
    """Gain lore equal to the Lore of chosen opposing character (Abu -
    Illusory Pachyderm)."""
    tgt = A._best_opp_char(g, p)
    if tgt is not None and g.eff_lore(tgt):
        g.gain_lore(p, g.eff_lore(tgt), "opposing character's Lore")


@effect("bounce_self")
def _bounce_self(g, p, ctx, eff):
    """Return this character to your hand (Bambi - Little Prince)."""
    me = _src(ctx)
    if me is not None and S._obj_is_char(me) and me.uid in g.chars:
        _return_own(g, p, me)


@effect("opp_bottom_own_then_draw")
def _opp_bottom_own_then_draw(g, p, ctx, eff):
    """Each opponent chooses one of their characters and puts it on the bottom
    of their deck; then each opponent may draw a card (Kuzco - Impulsive
    Llama)."""
    for q in S._opp_players(g, p, ctx, "each"):
        pool = list(g.my_chars(q))
        if pool:
            c = min(pool, key=lambda c: (g.eff_lore(c), c.card.cost))
            g.chars.pop(c.uid, None)
            g.players[q].deck.insert(0, c.card)
            g.players[q].discard.extend(list(c.under) + list(c.boosted))
        g.draw(q, 1)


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


@effect("draw_discard_play_class")
def _draw_discard_play_class(g, p, ctx, eff):
    """Draw a card, then choose and discard a card; if it's a matching
    character card, you may play it for free (Jafar - High Sultan of
    Lorcana: an Illusion)."""
    pl = g.players[p]
    g.draw(p, 1)
    if not pl.hand:
        return
    hits = [c for c in pl.hand if S._card_matches(c, eff.get("filter"))]
    c = max(hits, key=lambda c: c.cost) if hits else A._worst_hand_card(g, p)
    pl.hand.remove(c)
    g.discard_card(p, c)
    if hits and c in pl.discard:
        pl.discard.remove(c)
        g._play_card(p, c, {}, free=True)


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


@effect("per_singer")
def _per_singer(g, p, ctx, eff):
    """For each character that sang this song, run 'effect' (Fantastical and
    Magical: draw a card and gain 1 lore)."""
    n = len(getattr(g, "singers", []) or [])
    for _ in range(n):
        S.apply_effect(g, p, ctx, eff["effect"])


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


@effect("exert_triggering_then")
def _exert_triggering_then(g, p, ctx, eff):
    """Exert the character just played to run 'then' (Tinker Bell -
    Insistent Fairy: gain 2 lore)."""
    ch = ctx.get("char")
    if ch is None or ch.uid not in g.chars or ch.exerted:
        return
    ch.exerted = True
    if eff.get("then"):
        S.apply_effect(g, p, ctx, eff["then"])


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


@effect("opponents_ink_top")
def _opponents_ink_top(g, p, ctx, eff):
    for q in S._opp_players(g, p, ctx, "each"):
        pl = g.players[q]
        if pl.deck:
            S._ink_facedown(g, q, pl.deck.pop())


@effect("stealth_mode")
def _stealth_mode(g, p, ctx, eff):
    """Discard a card with Inkwell to play this character from your discard
    for free, entering play exerted (Stitch - Experiment 626)."""
    card = ctx.get("card")
    pl = g.players[p]
    inkable = [c for c in pl.hand if c.inkable]
    if card not in pl.discard or not inkable:
        return
    d = min(inkable, key=lambda c: (c.cost, c.lore))
    pl.hand.remove(d)
    g.discard_card(p, d)
    pl.discard.remove(card)
    g._play_card(p, card, {"exerted": True}, free=True)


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
    if S._card_matches(c, eff.get("filter")):
        pl.hand.append(c)
    else:
        pl.deck.insert(0, c)


@effect("desperate_plan")
def _desperate_plan(g, p, ctx, eff):
    """No cards in hand: draw until you have 3. Otherwise discard any number
    and draw that many (Desperate Plan). Discards the cards it can't use
    soon."""
    pl = g.players[p]
    if not pl.hand:
        g.draw(p, 3)
        return
    bad = [c for c in pl.hand if c.cost > pl.ink_total + 1]
    for c in bad:
        pl.hand.remove(c)
        g.discard_card(p, c)
    if bad:
        g.draw(p, len(bad))


@effect("beyond_the_horizon")
def _beyond_the_horizon(g, p, ctx, eff):
    """Choose any number of players; they discard their hands and draw 3
    each (Beyond the Horizon). Picks yourself with under 3 cards and each
    opponent with more than 3."""
    for q in g.seat_order(p):
        n = len(g.players[q].hand)
        if (q == p and n < 3) or (q != p and n > 3):
            if q != p and (discard_protected(g, q) or discard_protected_always(g, q)):
                continue
            for c in list(g.players[q].hand):
                g.players[q].hand.remove(c)
                g.discard_card(q, c)
            g.draw(q, 3)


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


@condition("not")
def _not(g, p, ctx, cond):
    return not S.check_condition(g, p, ctx, cond.get("cond"))



@condition("challenge_target_matches")
def _challenge_target_matches(g, p, ctx, cond):
    """This character is challenging a matching character right now (Peter
    Pan - Pirate's Bane: a Pirate)."""
    cc = getattr(g, "challenge_ctx", None)
    me = ctx.get("char")
    if not cc or me is None or cc[0] != me.uid:
        return False
    d = g.chars.get(cc[1])
    return d is not None and S._char_matches(g, d, cond.get("filter"))


@condition("own_location_damaged")
def _own_location_damaged(g, p, ctx, cond):
    return any(l.damage > 0 for l in g.my_locs(p))


@condition("opponent_target_present")
def _opponent_target_present(g, p, ctx, cond):
    """An opposing character, location or item exists to aim at."""
    kinds = cond.get("kinds", ["character"])
    if "character" in kinds and any(True for _ in g.opp_chars(p)):
        return True
    if "location" in kinds and any(True for _ in g.opp_locs(p)):
        return True
    if "item" in kinds and any(g.items[q] for q in g.opponents(p)):
        return True
    return False


@condition("turn_flag")
def _turn_flag(g, p, ctx, cond):
    me = ctx.get("source") or ctx.get("char")
    return ("lflag", cond.get("flag"), getattr(me, "uid", None)) in g.turn_flags


@condition("no_other_quested")
def _no_other_quested(g, p, ctx, cond):
    """No character other than this one has quested this turn (Isabela
    Madrigal - Golden Child)."""
    me = ctx.get("char")
    return not any(isinstance(f, tuple) and len(f) == 2 and f[0] == "quested_uid"
                   and (me is None or f[1] != me.uid) for f in g.turn_flags)


@condition("hand_shares_name_with_board")
def _hand_shares_name_with_board(g, p, ctx, cond):
    """A character card in hand shares a name with another of your
    characters in play (Hades - Double Dealer)."""
    me = ctx.get("source") or ctx.get("char")
    if ctx.get("banished_name"):       # re-checked after the cost was paid
        names = {ctx["banished_name"]}
    else:
        names = {c.card.base_name for c in g.my_chars(p)
                 if me is None or c.uid != getattr(me, "uid", None)}
    return any(c.is_character and c.base_name in names for c in g.players[p].hand)


@condition("exerted_char_here")
def _exerted_char_here(g, p, ctx, cond):
    loc = ctx.get("source")
    return any(c.exerted and c.location == getattr(loc, "uid", -1)
               for c in g.my_chars(p))


@condition("strongest_char")
def _strongest_char(g, p, ctx, cond):
    """You have a character with more Strength than each opposing character
    (Flynn Rider - Frenemy)."""
    mine_ = [g.eff_strength(c) for c in g.my_chars(p)]
    theirs = [g.eff_strength(c) for c in g.opp_chars(p)]
    return bool(mine_) and max(mine_) > max(theirs or [-1])


@condition("ready_item_present")
def _ready_item_present(g, p, ctx, cond):
    return any(not i.exerted for i in g.items[p])


@condition("more_items_than_opponents")
def _more_items_than_opponents(g, p, ctx, cond):
    n = len(g.items[p])
    return all(n > len(g.items[q]) for q in g.opponents(p))


@condition("self_reckless")
def _self_reckless(g, p, ctx, cond):
    me = ctx.get("char")
    return me is not None and A.has_reckless(g, me)


@condition("last_challenge_target_damaged")
def _last_challenge_target_damaged(g, p, ctx, cond):
    """The challenge that just happened was against a damaged character
    (snapshot taken as it began)."""
    lc = getattr(g, "last_challenge", None)
    return bool(lc and lc[2])


@condition("self_challenging")
def _self_challenging(g, p, ctx, cond):
    cc = getattr(g, "challenge_ctx", None)
    me = ctx.get("char")
    return bool(cc and me is not None and cc[0] == me.uid)


@condition("damaged_char_here")
def _damaged_char_here(g, p, ctx, cond):
    loc = ctx.get("source")
    return any(c.damage > 0 and c.location == getattr(loc, "uid", -1)
               for c in g.my_chars(p))


@condition("chars_here_at_least")
def _chars_here_at_least(g, p, ctx, cond):
    loc = ctx.get("source")
    return sum(1 for c in g.my_chars(p)
               if c.location == getattr(loc, "uid", -1)) >= cond.get("count", 1)


@condition("inked_this_turn_exactly")
def _inked_this_turn_exactly(g, p, ctx, cond):
    return _ink_count(g, p) == cond.get("count", 2)


@condition("moved_from_location")
def _moved_from_location(g, p, ctx, cond):
    return getattr(g, "last_move_from", None) is not None


@condition("char_here_matching")
def _char_here_matching(g, p, ctx, cond):
    loc = ctx.get("source")
    return any(c.location == getattr(loc, "uid", -1)
               and S._char_matches(g, c, cond.get("filter"))
               for c in g.my_chars(p))


@condition("opponent_discard_count")
def _opponent_discard_count(g, p, ctx, cond):
    return any(len(g.players[q].discard) >= cond.get("count", 1)
               for q in g.opponents(p))


@condition("more_cards_than_opponents")
def _more_cards_than_opponents(g, p, ctx, cond):
    n = len(g.players[p].hand)
    return all(n > len(g.players[q].hand) for q in g.opponents(p))


@condition("attacker_damaged")
def _attacker_damaged(g, p, ctx, cond):
    a = ctx.get("attacker")
    return a is not None and a.damage > 0


@condition("played_not_song")
def _played_not_song(g, p, ctx, cond):
    c = ctx.get("played_card")
    return c is not None and not getattr(c, "is_song", False)


@condition("shifted_card_matches")
def _shifted_card_matches(g, p, ctx, cond):
    ch = ctx.get("char")
    return ch is not None and S._card_matches(ch.card, cond.get("filter"))


@condition("own_damaged_this_turn")
def _own_damaged_this_turn(g, p, ctx, cond):
    return ("char_damaged", p) in g.turn_flags


@condition("any_in_play")
def _any_in_play(g, p, ctx, cond):
    return any(S._char_matches(g, c, cond.get("filter")) for c in g.chars.values())


@condition("challenges_this_turn_exactly")
def _challenges_this_turn_exactly(g, p, ctx, cond):
    n = max([f[2] for f in g.turn_flags if isinstance(f, tuple) and len(f) == 3
             and f[0] == "chal_n" and f[1] == p] or [0])
    return n == cond.get("count", 2)


@condition("source_damaged")
def _source_damaged(g, p, ctx, cond):
    src = ctx.get("source")
    return bool(getattr(src, "damage", 0))


@condition("damaged_in_play_at_least")
def _damaged_in_play_at_least(g, p, ctx, cond):
    return sum(1 for c in g.chars.values() if c.damage > 0) >= cond.get("count", 5)


@condition("inked_this_turn")
def _inked_this_turn(g, p, ctx, cond):
    return "inked" in g.turn_flags or _ink_count(g, p) > 0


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
    if per == "cards_in_discard":                     # Namaari - SMR
        return len(g.players[p].discard)
    if per == "strongest_other":                      # Zeus - MLB
        return max((g.eff_strength(c) for c in g.chars.values()
                    if c.uid != ch.uid), default=0)
    if per == "other_named":
        return sum(1 for c in g.my_chars(p) if c.uid != ch.uid
                   and c.card.base_name == eff.get("name"))
    return None


def opponents_cant_quest(g, ch):
    """A permanent of an opponent stopping this character from questing
    (Mother Gothel - Selfish Manipulator, while exerted)."""
    if not (_on(g, "opposing_cant_quest")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, _all_perms(g, q), "opposing_cant_quest"):
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def opposing_aura_keyword(g, ch, kw):
    """A keyword an opponent's permanent forces onto this character
    (Captain Hook - Ruthless Pirate: Evasive characters gain Reckless)."""
    if not (_on(g, "opposing_aura_keyword")):
        return False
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
    if not (_on(g, "challenge_protection")):
        return False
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
        if scope == "filter" and not _matches(g, defender, eff.get("defender_filter")):
            continue
        if not _matches(g, attacker, eff.get("attacker_filter")):
            continue
        if _live(g, src, e):
            return True
    return False


def extra_ink_allowance(g, p):
    """Additional inkwell plays allowed this turn (Belle - Strange but
    Special)."""
    if not (_on(g, "extra_ink") or _on(g, "extra_ink_turn")):
        return 0
    n = sum(e.get("amount", 1) for e in g.effects
            if e.get("kind") == "extra_ink" and e.get("owner") == p)
    for src, e, eff in _statics(g, _all_perms(g, p), "extra_ink"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def can_ink_again(g, p):
    if not (_on(g, "extra_ink") or _on(g, "extra_ink_turn")):
        return False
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
    permanents (Mickey Mouse - Wayward Sorcerer: Broom), plus location
    'if you have a character here' discounts."""
    if not (_on(g, "here_play_discount") or _on(g, "free_play_named") or _on(g, "team_cost_reduction")):
        return 0
    total = here_play_discount(g, p, card)
    for src, e, eff in _statics(g, _all_perms(g, p), "free_play_named"):
        if card.base_name == eff.get("name") and _live(g, src, e):
            return card.cost                       # Yokai - SS: Microbots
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
    if not (_on(g, "on_challenger_banished")):
        return
    ents = _E(attacker.card.name, "on_challenger_banished")
    if ents:
        S._run(g, attacker.owner,
               {"card": attacker.card, "char": defender, "source": attacker},
               ents)


def dispatch_ally_sing(g, p, singer, song):
    """'Whenever one of your characters sings a song' watchers (Pepa
    Madrigal - Sensitive Sister, Isabela - In the Moment, Dolores - Within
    Earshot)."""
    if not (_on(g, "on_ally_sing")):
        return
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_ally_sing")
        if ents:
            S._run(g, p, {"card": src.card, "char": singer, "source": src,
                          "song": song}, ents)


def can_challenge_ready_filtered(g, attacker, defender):
    """Gizmoduck - Suited Up: can challenge ready damaged characters."""
    if not (_on(g, "challenge_ready_filtered")):
        return False
    for e, eff in _SE(attacker.card.name, "challenge_ready_filtered"):
        if S._char_matches(g, defender, eff.get("filter")):
            return True
    return False


def extra_lore_needed(g, p):
    """Donald Duck - Flustered Sorcerer: opponents need 25 lore to win."""
    if not (_on(g, "opponents_need_lore")):
        return 0
    for q in g.opponents(p):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opponents_need_lore"):
            return max(0, eff.get("total", 25) - g.lore_to_win)
    return 0


def shift_discount(g, p, card):
    """Yokai - Intellectual Schemer: 1 less to Shift; Belle - Mechanic
    Extraordinaire: 1 less per item card in your discard to Shift her."""
    if not (_on(g, "shift_cost_reduction") or _on(g, "self_shift_discount_per")):
        return 0
    n = 0
    for src, e, eff in _statics(g, list(g.my_chars(p)), "shift_cost_reduction"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    for e, eff in _SE(card.name, "self_shift_discount_per"):
        n += sum(1 for c in g.players[p].discard
                 if S._card_matches(c, eff.get("filter")))
    return n


def cost_increase(g, p, card):
    """Gantu - Experienced Enforcer: each player pays 2 more for actions and
    items."""
    if not (_on(g, "global_cost_increase")):
        return 0
    n = 0
    for q in range(g.n):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "global_cost_increase"):
            if card.is_action or card.is_item:
                n += eff.get("amount", 2)
    return n


def team_no_damage(g, ch):
    """Baloo - Ol' Iron Paws: your characters with 7 Strength or more can't
    be dealt damage."""
    if not (_on(g, "team_no_damage")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(ch.owner)), "team_no_damage"):
        if S._char_matches(g, ch, eff.get("filter")):
            return True
    return False


def discard_protected_always(g, q):
    """Kronk - Laid Back: effects can't make q discard."""
    if not (_on(g, "no_forced_discard_always")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(q)), "no_forced_discard_always"):
        return True
    return False


def global_no_sing(g, ch):
    if not (_on(g, "opponents_cant_sing") or _on(g, "no_sing_all")):
        return False
    if any(e.get("kind") == "no_sing_global" for e in g.effects):
        return True
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opponents_cant_sing"):
            if _live(g, src, e):
                return True
    return False


def alt_cost_available(g, p, card):
    """Alternate free-play costs: exert N of your items (Scrooge McDuck -
    Resourceful Miser), or banish one of your items during your turn
    (Belle - Apprentice Inventor)."""
    if not (_on(g, "alt_exert_items") or _on(g, "alt_banish_item")):
        return None
    if card.name not in _names_static("alt_exert_items") \
            and card.name not in _names_static("alt_banish_item"):
        return None
    for e in S.entries_for(card.name, "static"):
        eff = e.get("effect", {})
        t = eff.get("type")
        if t == "alt_exert_items":
            if sum(1 for i in g.items[p] if not i.exerted) >= eff.get("count", 4):
                return eff
        elif t == "alt_banish_item":
            if g.active == p and any(i.exerted or not S.entries_for(i.card.name, "static")
                                     for i in g.items[p]):
                return eff
    return None


def pay_alt_cost(g, p, card, eff):
    t = eff.get("type")
    if t == "alt_exert_items":
        ready = sorted([i for i in g.items[p] if not i.exerted],
                       key=lambda i: bool(S.activated_entries(i.card.name)))
        for i in ready[:eff.get("count", 4)]:
            i.exerted = True
    elif t == "alt_banish_item":
        pool = [i for i in g.items[p]
                if i.exerted or not S.entries_for(i.card.name, "static")]
        if pool:
            g.banish_item(min(pool, key=lambda i: i.card.cost))


def note_rfd(g, p, card):
    """A card went from your discard to your hand by an effect; 'whenever
    you return a <X> card from your discard to your hand' watchers (Fix-It
    Felix, Jr. - Pint-Sized Hero)."""
    if not (_on(g, "on_rfd")):
        return
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_rfd")
        for e in ents:
            if not S._card_matches(card, e.get("returned_filter")):
                continue
            S._run(g, p, {"card": src.card, "char": src, "source": src,
                          "returned_card": card}, [e])


def forced_enter_exerted(g, p, card):
    """Opposing statics that make p's cards enter play exerted: Jiminy
    Cricket - Level-Headed and Wise (characters with Rush, while exerted),
    Figaro - Tuxedo Cat (items)."""
    if not (_on(g, "opponents_enter_exerted")):
        return False
    for q in g.opponents(p):
        for src, e, eff in _statics(g, _all_perms(g, q), "opponents_enter_exerted"):
            want = eff.get("card_type")
            if want == "item" and not card.is_item:
                continue
            if want == "character" and not card.is_character:
                continue
            if eff.get("keyword") and card.kw(eff["keyword"]) is None:
                continue
            if _live(g, src, e):
                return True
    return False


def skip_draw(g, p):
    """Arthur - Determined Squire: skip your turn's Draw step."""
    if not (_on(g, "skip_draw")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(p)), "skip_draw"):
        return True
    return False


def pre_challenge(g, attacker, defender):
    """'Whenever a character of yours is challenged' effects that must apply
    before damage (Tiana - Restaurant Owner)."""
    if not (_on(g, "on_ally_challenged_pre") or _on(g, "challenges_this_turn_exactly")):
        return
    k = max([f[2] for f in g.turn_flags if isinstance(f, tuple) and len(f) == 3
             and f[0] == "chal_n" and f[1] == attacker.owner] or [0])
    g.turn_flags.add(("chal_n", attacker.owner, k + 1))     # Fa Zhou - War Hero
    q = defender.owner
    for src in list(g.my_chars(q)):
        ents = _E(src.card.name, "on_ally_challenged_pre")
        if ents:
            S._run(g, q, {"card": src.card, "char": attacker, "source": src},
                   ents)


def after_action(g, p, card):
    for f in [f for f in g.turn_flags if isinstance(f, tuple) and len(f) == 2
              and f[0] == "vanish"]:
        g.turn_flags.discard(f)
        ch = g.chars.get(f[1])
        if ch is not None:
            g.emit(f"Vanish: {ch.card.base_name} is banished")
            g.banish_char(ch, cause="effect")
    if ("action_to_ink", p, card.name) in g.turn_flags:
        g.turn_flags.discard(("action_to_ink", p, card.name))
        pl = g.players[p]
        if card in pl.discard:
            pl.discard.remove(card)
            S._ink_facedown(g, p, card)


def dispatch_card_played(g, p, card, obj=None):
    """'Whenever you play a card' (Genie - Wonderful Trickster); the card
    just played doesn't see itself."""
    if not (_on(g, "on_play_card") or _on(g, "on_opponent_play_character")):
        return
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_play_card")
        if ents and src is not obj:
            S._run(g, p, {"card": src.card, "char": src, "source": src,
                          "played_card": card}, ents)
    if card.is_character and obj is not None:        # Queen of Hearts - UB
        for q in g.opponents(p):
            for src in list(g.my_chars(q)):
                ents = _E(src.card.name, "on_opponent_play_character")
                if ents:
                    S._run(g, q, {"card": src.card, "char": obj, "source": src},
                           ents)


def lore_gain_blocked(g, p):
    """Peter Pan - Never Land Prankster: while he's exerted, each opposing
    player can't gain lore unless one of their characters has challenged
    this turn."""
    if not (_on(g, "opponents_no_lore_gain")):
        return False
    if ("challenged", p) in g.turn_flags:
        return False
    for q in g.opponents(p):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opponents_no_lore_gain"):
            if _live(g, src, e):
                return True
    return False


def start_of_turn_from_discard(g, p):
    """'At the start of your turn, if this card is in your discard' (Lilo -
    Escape Artist)."""
    if not (_on(g, "on_turn_start_in_discard")):
        return
    for card in list(g.players[p].discard):
        ents = _E(card.name, "on_turn_start_in_discard")
        if ents:
            S._run(g, p, {"card": card, "char": None, "source": None}, ents)


def location_self_protected(g, loc):
    for e, eff in _SE(loc.card.name, "location_unchallengeable_if"):
        if True and \
                S.check_condition(g, loc.owner,
                                  {"card": loc.card, "source": loc, "loc": loc},
                                  e.get("condition")):
            return True
    return False


def lore_protected(g, q):
    """Koda - Talkative Cub: during opponents' turns, q can't lose lore."""
    if not (_on(g, "no_lore_loss")):
        return False
    if g.active == q:
        return False
    for src, e, eff in _statics(g, list(g.my_chars(q)), "no_lore_loss"):
        if _live(g, src, e):
            return True
    return False


def discard_protected(g, q):
    """Magica De Spell - Cruel Sorceress: during opponents' turns, effects
    can't make q discard."""
    if not (_on(g, "no_forced_discard")):
        return False
    if g.active == q:
        return False
    for src, e, eff in _statics(g, list(g.my_chars(q)), "no_forced_discard"):
        if _live(g, src, e):
            return True
    return False


def opposing_cant_challenge(g, ch):
    """Jafar - Tyrannical Hypnotist: opposing characters with cost 4 or less
    can't challenge."""
    if not (_on(g, "opposing_cant_challenge")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opposing_cant_challenge"):
            if _matches(g, ch, eff.get("filter")) and _live(g, src, e):
                return True
    return False


def self_resist_per(g, ch):
    """Snow White - Fair-Hearted: Resist +1 for each other Knight."""
    if not (_on(g, "self_resist_per")):
        return 0
    n = 0
    for e, eff in _SE(ch.card.name, "self_resist_per"):
        k = static_count(g, ch, eff.get("per"), eff) or 0
        n += eff.get("amount", 1) * k
    return n


def team_location_will(g, loc):
    """Fix-It Felix, Jr. - Niceland Steward: your locations get +2
    Willpower."""
    if not (_on(g, "team_location_stat")):
        return 0
    n = 0
    for src, e, eff in _statics(g, _all_perms(g, loc.owner), "team_location_stat"):
        if eff.get("stat") == "will" and _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def blocked_ready(g, ch):
    """Ready-step blocks: an opposing Genie - Main Attraction while exerted,
    or Elsa's Ice Palace's lock while that location is in play."""
    if not (_on(g, "opposing_no_ready") or _on(g, "lock_ready_while_source")):
        return False
    for q in g.opponents(ch.owner):
        for src, e, eff in _statics(g, list(g.my_chars(q)), "opposing_no_ready"):
            if _live(g, src, e):
                return True
    for e in g.effects:
        if e.get("kind") == "no_ready_while" and e["target"] == ch.uid \
                and e.get("src") in g.locs:
            return True
    return False


def note_inked(g, p):
    if not (_on(g, "inked_this_turn_exactly") or _on(g, "inked_this_turn")):
        return
    g.turn_flags.add(("inked_n", p, _ink_count(g, p) + 1))


def _ink_count(g, p):
    return max([f[2] for f in g.turn_flags if isinstance(f, tuple)
                and len(f) == 3 and f[0] == "inked_n" and f[1] == p] or [0])


def cost_per(g, p, per, eff):
    """Extra 'per' multipliers for play_cost_reduction (schema falls through
    to this)."""
    if per == "opposing_exerted":                     # Olaf - Happy Passenger
        return sum(1 for c in g.opp_chars(p) if c.exerted)
    if per == "opposing_damage_total":                # Robin Hood - TC
        return sum(c.damage for c in g.opp_chars(p))
    if per == "own_damaged":                          # Gaston - Pure Paragon
        return sum(1 for c in g.my_chars(p) if c.damage > 0)
    if per == "named_items":                         # Donald Duck - CC
        return sum(1 for i in g.items[p] if i.card.base_name == eff.get("name"))
    if per == "own_classification":                  # Seeking the Half Crown
        return sum(1 for c in g.my_chars(p)
                   if S.has_classification(g, c, eff.get("classification")))
    if per == "your_items":                           # Sheriff - BB
        return len(g.items[p])
    if per == "opp_banished_in_challenge":            # Namaari - RD
        return sum(1 for f in g.turn_flags if isinstance(f, tuple)
                   and len(f) == 3 and f[0] == "chal_banished"
                   and f[1] != p)
    return 0


def granted_activations(g, p):
    if not (_on(g, "grant_activation")):
        return []
    acts = []
    for i, e in enumerate(g.effects):
        if e.get("kind") != "granted_activated" or e.get("owner") != p:
            continue
        entry = e.get("entry") or {}
        cost = entry.get("cost") or {}
        if g.players[p].ink_ready < cost.get("ink", 0):
            continue
        if not S.check_condition(g, p, {}, entry.get("condition")):
            continue
        for c in g.my_chars(p):
            if cost.get("exert") and (c.exerted or not g.is_dry(c)):
                continue
            if not S._char_matches(g, c, e.get("filter")) \
                    or c.uid == e.get("exclude"):
                continue
            acts.append(("activate", "legacy_grant", c.uid, i))
    return acts


def apply_granted_activation(g, p, action):
    ch = g.chars.get(action[2])
    if ch is None or action[3] >= len(g.effects):
        return
    entry = g.effects[action[3]].get("entry") or {}
    cost = entry.get("cost") or {}
    if cost.get("exert"):
        ch.exerted = True
    if cost.get("ink"):
        g.pay_ink(p, cost["ink"])
    S.apply_effect(g, p, {"card": ch.card, "char": ch, "source": ch},
                   entry.get("effect"))


def discard_shift_spec(card):
    """The 'Shift: Discard ...' entry on a card, or None."""
    for e, eff in _SE(card.name, "discard_shift"):
        return eff
    return None


def _discard_shift_pool(g, p, card, spec):
    hand = list(g.players[p].hand)
    if card in hand:
        hand.remove(card)
    return [c for c in hand if S._card_matches(c, spec.get("filter"))]


def discard_shift_onto(g, p, card, ch):
    """Can card be shifted onto ch by paying its discard cost now?"""
    spec = discard_shift_spec(card)
    if spec is None:
        return False
    names = spec.get("onto") or [card.base_name]
    if ch.card.base_name not in names and not S.accepts_any_shift(g, ch) \
            and card.base_name not in S.shift_aliases(ch.card):
        return False
    return len(_discard_shift_pool(g, p, card, spec)) >= spec.get("count", 1)


def pay_discard_shift(g, p, card):
    spec = discard_shift_spec(card)
    if spec is None:
        return
    pl = g.players[p]
    held = card in pl.hand
    if held:
        pl.hand.remove(card)
    for _ in range(spec.get("count", 1)):
        pool = [c for c in pl.hand if S._card_matches(c, spec.get("filter"))]
        if not pool:
            break
        c = min(pool, key=lambda c: (c.cost, c.lore))
        pl.hand.remove(c)
        g.discard_card(p, c)
    if held:
        pl.hand.append(card)


def static_granted(g, ch, trigger):
    """Triggered abilities your permanents grant to characters by name
    (Flotsam - Ursula's "Baby": your Jetsam characters gain 'When this
    character is banished in a challenge, return this card to your
    hand')."""
    if not (_on(g, "team_grant_trigger")):
        return []
    out = []
    for src, e, eff in _statics(g, _all_perms(g, ch.owner), "team_grant_trigger"):
        if eff.get("trigger") != trigger or src is ch:
            continue
        if not _matches(g, ch, eff.get("filter")) or not _live(g, src, e):
            continue
        out.append({"trigger": trigger, "effect": eff.get("effect"),
                    "condition": eff.get("granted_condition")})
    return out


def damage_locked(g):
    """Vision Slab TRAPPED!: damage counters can't be removed."""
    if not (_on(g, "damage_lock")):
        return False
    for p in range(g.n):
        for src, e, eff in _statics(g, list(g.items[p]), "damage_lock"):
            return True
    return False


def others_cant_sing(g, ch):
    """Ursula - Sea Witch Queen: other characters can't exert to sing."""
    if not (_on(g, "others_cant_sing")):
        return False
    for src, e, eff in _statics(g, list(g.chars.values()), "others_cant_sing"):
        if src is not ch and _live(g, src, e):
            return True
    return False


def location_unchallengeable(g, loc):
    """The Wall: while you have an exerted character here, your other
    locations can't be challenged; Galactic Council Chamber protects
    itself."""
    if not (_on(g, "location_unchallengeable_if") or _on(g, "protect_other_locations")):
        return False
    if location_self_protected(g, loc):
        return True
    for wall in g.my_locs(loc.owner):
        if wall is loc:
            continue
        for e, _eff in _SE(wall.card.name, "protect_other_locations"):
            if any(c.exerted and c.location == wall.uid
                            for c in g.my_chars(loc.owner)):
                return True
    return False


def dispatch_support_chosen(g, supporter, target):
    """'Whenever one of your characters is chosen for Support' (Prince
    Phillip - Gallant Defender). ctx["char"] is the supported one."""
    if not (_on(g, "on_support_chosen")):
        return
    p = target.owner
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_support_chosen")
        if ents:
            S._run(g, p, {"card": src.card, "char": target, "source": src}, ents)


def dispatch_banishes_from_here(g, attacker, defender):
    """'Whenever a character banishes another character in a challenge while
    here' on the attacker's location (Thebes - The Big Olive)."""
    if not (_on(g, "on_banish_from_here")):
        return
    loc = g.locs.get(attacker.location) if attacker.location is not None else None
    if loc is None:
        return
    ents = _E(loc.card.name, "on_banish_from_here")
    if ents:
        S._run(g, loc.owner, {"card": loc.card, "char": attacker, "source": loc},
               ents)


def dispatch_own_location_banished(g, loc):
    """'Whenever one of your locations is banished' (Triton - Young
    Prince)."""
    if not (_on(g, "on_own_location_banished")):
        return
    p = loc.owner
    for src in list(g.my_chars(p)):
        ents = _E(src.card.name, "on_own_location_banished")
        if ents:
            S._run(g, p, {"card": src.card, "char": src, "source": src,
                          "loc": loc}, ents)


def items_unchoosable(g, p):
    """Aurora - Lore Guardian PRESERVER: opponents can't choose your items."""
    if not (_on(g, "items_unchoosable")):
        return False
    for src, e, eff in _statics(g, list(g.my_chars(p)), "items_unchoosable"):
        if _live(g, src, e):
            return True
    return False


def loses_keyword(g, ch, kw):
    """A keyword this character has lost (Captain Hook - Master Swordsman:
    Peter Pan loses Evasive; Maui - Soaring Demigod loses Reckless)."""
    if not (_on(g, "lose_keyword") or _on(g, "global_lose_keyword")):
        return False
    if any(e["kind"] == "lose_" + kw and e["target"] == ch.uid
           for e in g.effects):
        return True
    for src, e, eff in _statics(g, list(g.chars.values()), "global_lose_keyword"):
        if eff.get("keyword") == kw and _matches(g, ch, eff.get("filter")) \
                and _live(g, src, e):
            return True
    return False


def dispatch_own_item_banished(g, item):
    """'Whenever one of your items is banished' (Tinker Bell - Very Clever
    Fairy). ctx["item"] is the banished item."""
    if not (_on(g, "on_own_item_banished")):
        return
    p = item.owner
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = _E(src.card.name, "on_own_item_banished")
        if ents:
            S._run(g, p, {"card": src.card,
                          "char": src if S._obj_is_char(src) else None,
                          "source": src, "item": item}, ents)


def dispatch_challenged_banished_here(g, defender, attacker):
    """'Whenever a character is challenged and banished while here' on the
    defender's location (Kuzco's Palace). Also counts challenge banishes
    per owner for Namaari - Resolute Daughter."""
    if not (_on(g, "on_challenged_banished_here") or _on(g, "opp_banished_in_challenge")):
        return
    k = sum(1 for f in g.turn_flags if isinstance(f, tuple) and len(f) == 3
            and f[0] == "chal_banished" and f[1] == defender.owner)
    g.turn_flags.add(("chal_banished", defender.owner, k + 1))
    loc = g.locs.get(defender.location) if defender.location is not None else None
    if loc is None:
        return
    ents = _E(loc.card.name, "on_challenged_banished_here")
    if ents:
        S._run(g, loc.owner, {"card": loc.card, "char": attacker, "source": loc},
               ents)


def dispatch_draw(g, p):
    """'Whenever you draw a card' watchers (Jafar - Striking Illusionist,
    Maleficent - Mistress of All Evil), once per card drawn."""
    if not (_on(g, "on_draw") or _on(g, "on_opponent_draw")):
        return
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = _E(src.card.name, "on_draw")
        if ents:
            S._run(g, p, {"card": src.card,
                          "char": src if S._obj_is_char(src) else None,
                          "source": src}, ents)
    for q in g.opponents(p):
        for src in list(g.my_chars(q)):
            ents = _E(src.card.name, "on_opponent_draw")
            if ents:
                S._run(g, q, {"card": src.card, "char": src, "source": src},
                       ents)


def move_discount(g, ch, loc):
    """Ink off moving ch to loc from statics other than the character's own
    (RLS Legacy: 2 less to move here if you have a character here; Map of
    Treasure Planet: 1 less to move your characters to a location)."""
    if not (_on(g, "move_here_discount") or _on(g, "move_discount_all")):
        return 0
    p = ch.owner
    n = 0
    for e, eff in _SE(loc.card.name, "move_here_discount"):
        if loc.owner == p \
                and any(c.location == loc.uid and c.uid != ch.uid
                        for c in g.my_chars(p)):
            n += eff.get("amount", 1)
    for src, e, eff in _statics(g, _all_perms(g, p), "move_discount_all"):
        if _live(g, src, e):
            n += eff.get("amount", 1)
    return n


def loc_challenge_bonus(g, attacker):
    """+Strength while challenging a location (Olympus Would Be That Way)."""
    return sum(e["amount"] for e in g.effects
               if e["kind"] == "loc_challenge_str"
               and e.get("owner") == attacker.owner)


def here_play_discount(g, p, card):
    """'If you have a <filter> character here, you pay N less to play
    <type>' on your locations (Pride Lands - Pride Rock, Belle's House)."""
    if not (_on(g, "here_play_discount")):
        return 0
    n = 0
    for loc in g.my_locs(p):
        for e, eff in _SE(loc.card.name, "here_play_discount"):
            if not S._card_matches(card, {"card_type": eff.get("card_type")}):
                continue
            here = [c for c in g.my_chars(p) if c.location == loc.uid
                    and _matches(g, c, eff.get("filter"))]
            if eff.get("first_action_only") and any(
                    isinstance(f, tuple) and len(f) == 3
                    and f[0] == "played_action_n" and f[1] == p
                    for f in g.turn_flags):
                continue                                # Owl Island
            if eff.get("per_char"):
                n += eff.get("amount", 1) * len(here)
            elif here:
                n += eff.get("amount", 1)
    return n


def note_returned(g, ch):
    """A character went from play to its owner's hand. 'Whenever one of your
    other characters is returned to your hand from play' watchers (Merlin -
    Shapeshifter). Fired by the schema return effects."""
    if not (_on(g, "on_ally_returned") or _on(g, "on_opposing_returned")):
        return
    if S._obj_is_char(ch):
        for src in list(g.my_chars(ch.owner)):
            if src.uid == ch.uid:
                continue
            ents = _E(src.card.name, "on_ally_returned")
            if ents:
                S._run(g, ch.owner, {"card": src.card, "char": ch, "source": src},
                       ents)
    for q in g.opponents(ch.owner):          # Maleficent's Staff
        for src in _all_perms(g, q):
            ents = _E(src.card.name, "on_opposing_returned")
            if ents:
                S._run(g, q, {"card": src.card,
                              "char": src if S._obj_is_char(src) else None,
                              "source": src}, ents)


def dispatch_readied(g, chars):
    """'Whenever you ready this character' (Christopher Robin - Adventurer),
    fired for the characters the ready step readied."""
    if not (_on(g, "on_ready_self")):
        return
    for ch in chars:
        if ch.uid not in g.chars:
            continue
        ents = _E(ch.card.name, "on_ready_self")
        if ents:
            S._run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch},
                   ents)


def dispatch_damaged(g, ch, amount=1):
    """'Whenever an opposing character is damaged' watchers (Beast -
    Relentless) and 'whenever this character is dealt damage' (Hydra).
    Called after damage lands, from deal_damage and from challenge damage."""
    if not (_on(g, "on_self_damaged") or _on(g, "on_opposing_damaged") or _on(g, "on_ally_damaged")):
        return
    depth = getattr(g, "_dmg_depth", 0)
    if depth > 12:                       # safety net for trigger loops
        return
    g._dmg_depth = depth + 1
    try:
        _dispatch_damaged(g, ch, amount)
    finally:
        g._dmg_depth = depth


def _dispatch_damaged(g, ch, amount):
    for src in list(g.my_chars(ch.owner)):
        ents = _E(src.card.name, "on_ally_damaged")
        for e in ents:
            if S._char_matches(g, ch, e.get("damaged_filter")):
                S._run(g, ch.owner, {"card": src.card, "char": ch, "source": src},
                       [e])
    ents = _E(ch.card.name, "on_self_damaged")
    if ents:
        S._run(g, ch.owner, {"card": ch.card, "char": ch, "source": ch,
                             "damage_amount": amount}, ents)
    for q in g.opponents(ch.owner):
        for src in list(g.my_chars(q)):
            ents = _E(src.card.name, "on_opposing_damaged")
            if ents:
                S._run(g, q, {"card": src.card, "char": ch, "source": src},
                       ents)


def dispatch_discard(g, p, card):
    """'Whenever your opponent discards' watchers (Prince John - Greediest
    of All) and 'whenever you discard a card' (Sheriff of Nottingham), one
    call per card."""
    if not (_on(g, "on_you_discard") or _on(g, "on_opponent_discard")):
        return
    for src in list(g.my_chars(p)) + list(g.items[p]):
        ents = _E(src.card.name, "on_you_discard")
        if ents:
            S._run(g, p, {"card": src.card,
                          "char": src if S._obj_is_char(src) else None,
                          "source": src}, ents)
    for q in g.opponents(p):
        for src in list(g.my_chars(q)) + list(g.items[q]):
            ents = _E(src.card.name, "on_opponent_discard")
            if ents:
                S._run(g, q, {"card": src.card,
                              "char": src if S._obj_is_char(src) else None,
                              "source": src}, ents)


def redirect_damage(g, ch, amount):
    """Beast - Selfless Protector SHIELD ANOTHER: damage another of your
    characters would be dealt goes onto him as damage counters instead
    (after the victim's Resist). Returns what the victim still takes."""
    if not (_on(g, "redirect_damage_to_self")):
        return amount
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


STATIC_TYPES = {"opponents_enter_exerted", "skip_draw", "challenge_ready_filtered", "opponents_need_lore",
                "shift_cost_reduction", "self_shift_discount_per",
                "global_cost_increase", "team_no_damage",
                "no_forced_discard_always", "opponents_cant_sing",
                "alt_exert_items", "alt_banish_item", "opponents_no_lore_gain", "location_unchallengeable_if",
                "free_play_named", "no_lore_loss", "no_forced_discard", "opposing_cant_challenge",
                "self_resist_per", "team_location_stat", "opposing_no_ready",
                "info_only", "discard_shift", "team_grant_trigger", "damage_lock",
                "others_cant_sing", "protect_other_locations",
                "items_unchoosable", "opposing_cant_quest", "opposing_aura_keyword",
                "challenge_protection", "extra_ink", "redirect_damage_to_self",
                "global_lose_keyword", "move_here_discount", "move_discount_all",
                "here_play_discount"}
