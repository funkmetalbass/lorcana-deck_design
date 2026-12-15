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
    if not filt:
        return True
    if filt.get("classification") \
            and not S.has_classification(g, c, filt["classification"]):
        return False
    if filt.get("name") and c.card.base_name != filt["name"]:
        return False
    if filt.get("exerted") and not c.exerted:
        return False
    if filt.get("ready") and c.exerted:
        return False
    if filt.get("keyword") and not _has_kw(g, c, filt["keyword"]):
        return False
    rest = {k: v for k, v in filt.items()
            if k not in ("classification", "name", "exerted", "ready",
                         "keyword")}
    return S._char_matches(g, c, rest)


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


S._EFFECTS.update(_EFF)
S._CONDITIONS.update(_COND)

STATIC_TYPES = {"opposing_cant_quest", "opposing_aura_keyword",
                "challenge_protection", "extra_ink"}
