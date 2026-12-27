"""Activated abilities: which entries a card or item can activate, paying their
costs, and abilities granted to other permanents (granted entries and
activations).
"""
from .entries import entries_for
from .gate import _all_perms, _on, _statics
from .core import (
    _char_matches, _live, _matches, _obj_is_char, _once_key, apply_effect,
    cards_under, check_condition, discard_from_under, has_classification,
)


def granted_entries(g, ch, trigger):
    """Schema-style entries granted to this character by an effect in play,
    in the same shape entries_for returns."""
    out = []
    for e in g.effects:
        if e.get("kind") != "granted_trigger":
            continue
        if e.get("owner") != ch.owner:
            continue
        if e.get("granted_trigger") != trigger:
            continue
        tgt = e.get("granted_target")
        if tgt is not None and tgt != ch.uid:
            continue
        want = e.get("classification")
        if want and not has_classification(g, ch, want):
            continue
        out.append({"trigger": trigger, "effect": e.get("granted_effect"),
                    "condition": e.get("granted_condition"),
                    "_granted": e})
    return out


def consume_granted(g, entry):
    """Drop a one-shot granted ability after it fires."""
    src = entry.get("_granted") if isinstance(entry, dict) else None
    if src is not None and src.get("granted_once") and src in g.effects:
        g.effects.remove(src)


def _granted_here_entries(loc):
    return [e for e in entries_for(loc.card.name, "static")
            if e.get("effect", {}).get("type") == "grant_activated_here"]


def granted_here_usable(g, p, ch, loc):
    """Can this character use the activated ability its location grants
    ("[Exert] - Draw a card", The Great Illuminary)?"""
    ents = _granted_here_entries(loc)
    if not ents:
        return False
    if ents[0]["effect"].get("filter") \
            and not _char_matches(g, ch, ents[0]["effect"]["filter"]):
        return False                       # Bad-Anon: Villain characters
    cost = ents[0]["effect"].get("cost") or {}
    if cost.get("exert") and (ch.exerted or not g.is_dry(ch)):
        return False
    return g.players[p].ink_ready >= cost.get("ink", 0)


def activated_entries(card_name):
    return entries_for(card_name, "activated")


def can_activate(g, p, obj, entry):
    """Is this activated ability legally available right now?

    Also checks the entry condition, so an ability that would resolve to
    nothing is never offered. Without this, Enigmatic Inkcaster would expose
    "exert -> gain 1 lore" before you had played 2 cards and the policy could
    burn the exert for no effect.
    """
    cost = entry.get("cost") or {}
    pl = g.players[p]
    ctx = {"card": obj.card, "char": obj if _obj_is_char(obj) else None,
           "source": obj}
    if not check_condition(g, p, ctx, entry.get("condition")):
        return False
    # dispatch_activated resolves the entry directly rather than through
    # _run, so the per-turn limit has to be enforced here or the ability
    # could be activated repeatedly.
    limit = entry.get("uses_per_turn") or (1 if entry.get("once_per_turn")
                                           else 0)
    if limit:
        used = getattr(g, "use_counts", None) or {}
        if used.get(_once_key(entry, ctx), 0) >= limit:
            return False
    if cost.get("exert", False):
        if getattr(obj, "exerted", False):
            return False
        # characters need to be dry; items and locations do not
        if _obj_is_char(obj) and not g.is_dry(obj):
            return False
    if pl.ink_ready < cost.get("ink", 0):
        return False
    if cost.get("discard", 0) > len(pl.hand):
        return False
    if cost.get("under", 0) > cards_under(obj):
        return False
    if cost.get("banish_own_item") and not any(i is not obj
                                               for i in g.items[p]):
        return False
    if cost.get("banish_own_char"):
        others = [c for c in g.my_chars(p)
                  if not (_obj_is_char(obj) and c.uid == obj.uid)]
        if not others:
            return False
    if cost.get("self_damage"):
        # paying it must not be lethal, or the ability kills its own source
        if not _obj_is_char(obj):
            return False
        if g.eff_willpower(obj) - obj.damage <= cost["self_damage"]:
            return False
    return True


def _pay_activation_cost(g, p, obj, entry, ctx):
    """Pay the cost. Returns False if it could not be paid."""
    cost = entry.get("cost") or {}
    pl = g.players[p]
    if not can_activate(g, p, obj, entry):
        return False
    if cost.get("exert", False):
        obj.exerted = True
    if cost.get("ink", 0):
        g.pay_ink(p, cost["ink"])
    for _ in range(cost.get("discard", 0)):
        if not pl.hand:
            break
        card = abilities._worst_hand_card(g, p)
        pl.hand.remove(card)
        g.discard_card(p, card)
        g.emit(f"schema: discards {card.name} (cost)")
    for _ in range(cost.get("under", 0)):
        discard_from_under(g, obj)
    if cost.get("banish_own_item"):
        # "Banish one of your other items" (Upgraded Chem Purse): an item
        # with its own banish payoff first, else the cheapest
        others = [i for i in g.items[p] if i is not obj]
        if others:
            it = max(others, key=lambda i: (
                bool(entries_for(i.card.name, "on_banish_item")), -i.card.cost))
            g.emit(f"schema: banishes own {it.card.base_name} (cost)")
            g.banish_item(it)
    if cost.get("banish_own_char"):
        others = [c for c in g.my_chars(p)
                  if not (_obj_is_char(obj) and c.uid == obj.uid)]
        if others:
            # cheapest body; record its cost for cost-relative effects
            victim = min(others, key=lambda c: (g.eff_lore(c), c.card.cost))
            ctx["banished_cost"] = victim.card.cost
            ctx["banished_name"] = victim.card.base_name
            g.emit(f"schema: banishes own {victim.card.base_name} (cost)")
            g.banish_char(victim, cause="effect")
    if cost.get("self_damage"):
        obj.damage += cost["self_damage"]
        g.emit(f"schema: {obj.card.base_name} takes {cost['self_damage']} "
               f"damage (cost)")
    if cost.get("banish_self"):
        if _obj_is_char(obj):
            g.banish_char(obj, cause="effect")
        elif obj in g.items[p]:
            g.banish_item(obj)
    if cost.get("exert", False) and _obj_is_char(obj):
        _exerted(g, obj)
    return True


def _exerted(g, ch):
    from .dispatch import dispatch_exert
    dispatch_exert(g, ch)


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
        if not check_condition(g, p, {}, entry.get("condition")):
            continue
        for c in g.my_chars(p):
            if cost.get("exert") and (c.exerted or not g.is_dry(c)):
                continue
            if not _char_matches(g, c, e.get("filter")) \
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
    if cost.get("exert"):
        _exerted(g, ch)
    apply_effect(g, p, {"card": ch.card, "char": ch, "source": ch},
                   entry.get("effect"))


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


# Bound at the bottom: these modules import schema themselves.
from .. import abilities  # noqa: E402
