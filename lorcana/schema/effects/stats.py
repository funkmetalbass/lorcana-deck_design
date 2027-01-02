"""Effects that change strength, willpower, lore or keywords, grant abilities or
classifications, protect, or restrict what characters can do (quest,
challenge, sing, play actions).
"""
from ..tables import effect
from ..core import (
    _char_matches, _matches, _obj_is_char, _resolve_target, _src,
    check_condition, has_classification, has_singer,
)
from ..conditions import _guitar_target
from .deck_hand import _eff_scry_one


@effect("stat_mod")
def _eff_stat_mod(g, p, ctx, eff):
    """target: self | chosen_opposing | chosen_character;
    stat: str | lore; duration: eot | until_your_next."""
    target = _resolve_target(g, p, ctx, eff.get("target", "self"))
    if target is None:
        return
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    amount = eff.get("amount", 1)
    # Darkwing's Gas Device: -2 instead of -1 with Darkwing Duck in play
    if eff.get("if") is not None and check_condition(g, p, ctx, eff["if"]):
        amount = eff.get("amount_if", amount)
    if eff.get("per") == "songs_in_discard":
        # Though I Have to Say Goodbye: +1 per song card in your discard
        amount *= sum(1 for c in g.players[p].discard
                      if getattr(c, "is_song", False))
    g.effects.append({"kind": eff.get("stat", "str"), "target": target.uid,
                      "amount": amount, "until": until})
    g.emit(f"schema: {target.card.base_name} {amount:+d} "
           f"{eff.get('stat', 'str')}")


@effect("grant_keyword")
def _eff_grant_keyword(g, p, ctx, eff):
    """Grant a keyword to a target for a duration. Prose-granted keywords are
    deliberately not parsed as printed (see ASSUMPTIONS), so they are modeled
    as timed entries in g.effects, which has_evasive() and friends consult.

    duration: eot | until_your_next (start of your next turn).
    """
    filt = eff.get("target_filter")
    if filt:
        # "chosen <classification> character" -- your own board, best quester
        pool = [c for c in g.my_chars(p)
                if filt.get("classification") in c.card.classifications]
        target = max(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c))) \
            if pool else None
    else:
        target = _resolve_target(g, p, ctx, eff.get("target", "self"))
    if target is None:
        return
    kw = eff.get("keyword", "evasive")
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    # Numeric keywords (Challenger +N, Resist +N) carry their value here;
    # challenger_bonus() and resist() sum g.effects entries by amount, so a
    # grant with amount 0 would be silently inert.
    g.effects.append({"kind": kw, "target": target.uid,
                      "amount": eff.get("amount", 0), "until": until})
    g.emit(f"schema: {target.card.base_name} gains {kw}"
           + (f" +{eff['amount']}" if eff.get("amount") else ""))


@effect("mass_grant_keyword")
def _eff_mass_grant_keyword(g, p, ctx, eff):
    """Grant a keyword to every character on a side matching a filter
    (Potion of Malice MINDLESS RAGE)."""
    side = eff.get("side", "opposing")
    owners = {"opposing": g.opponents(p), "yours": [p], "all": g.seat_order(p)}[side]
    kw = eff.get("keyword", "reckless")
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    n = 0
    for c in list(g.chars.values()):
        if c.owner in owners and _char_matches(g, c, eff.get("filter")):
            g.effects.append({"kind": kw, "target": c.uid,
                              "amount": 0, "until": until})
            n += 1
    g.emit(f"schema: {n} character(s) gain {kw}")


@effect("quest_lock")
def _eff_quest_lock(g, p, ctx, eff):
    """Up to N chosen characters can't quest until the start of your next
    turn (Strange Things). Modeled as a timed effect rather than a turn flag
    because the lock has to survive the opponent's turn."""
    n = eff.get("count", 1)
    until = "eot" if eff.get("duration") == "eot" else p
    picked = []
    for _ in range(n):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in [x.uid for x in picked]
            and _char_matches(gg, c, eff.get("filter")))
        if tgt is None:
            break                       # "up to": fewer targets is legal
        picked.append(tgt)
        g.effects.append({"kind": "no_quest", "target": tgt.uid,
                          "amount": 0, "until": until})
    if picked:
        g.emit("schema: quest-locks "
               + ", ".join(c.card.base_name for c in picked))


@effect("buff_all_yours")
def _eff_buff_all_yours(g, p, ctx, eff):
    """All your characters get +N to a stat this turn (So Be It!)."""
    n = 0
    for c in g.my_chars(p):
        g.effects.append({"kind": eff.get("stat", "str"), "target": c.uid,
                          "amount": eff.get("amount", 1), "until": "eot"})
        n += 1
    g.emit(f"schema: buffs {n} of your characters")


@effect("debuff_all_opposing")
def _eff_debuff_all_opposing(g, p, ctx, eff):
    """Every opposing character gets -N to a stat (Trust In Me). A mass,
    non-targeted effect, so it bypasses Ward on purpose."""
    until = "eot" if eff.get("duration") == "eot" else p
    for c in g.opp_chars(p):
        g.effects.append({"kind": eff.get("stat", "str"), "target": c.uid,
                          "amount": -abs(eff.get("amount", 1)),
                          "until": until})


@effect("grant_keyword_opposing")
def _eff_grant_keyword_opposing(g, p, ctx, eff):
    """Grant a keyword to a chosen opposing character
    (Stitch - Naughty Experiment)."""
    tgt = abilities._best_opp_char(g, p)
    if tgt is None:
        return
    until = "eot" if eff.get("duration") == "eot" else p
    g.effects.append({"kind": eff.get("keyword", "reckless"),
                      "target": tgt.uid, "amount": 0, "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {eff.get('keyword')}")


@effect("buff_your_keyword_chars")
def _eff_buff_your_keyword_chars(g, p, ctx, eff):
    """Your characters with KEYWORD get +N to a stat this turn
    (Copper - Champion of the Forest)."""
    fn = {"evasive": abilities.has_evasive, "ward": abilities.has_ward,
          "reckless": abilities.has_reckless}.get(eff.get("keyword", "evasive"))
    if fn is None:
        return
    n = 0
    for c in g.my_chars(p):
        if fn(g, c):
            g.effects.append({"kind": eff.get("stat", "lore"),
                              "target": c.uid,
                              "amount": eff.get("amount", 1), "until": "eot"})
            n += 1
    g.emit(f"schema: buffs {n} character(s)")


@effect("grant_resist")
def _eff_grant_resist(g, p, ctx, eff):
    """Grant Resist +N to one of your characters (Discarded Armor)."""
    pool = list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    until = "eot" if eff.get("duration") == "eot" else p
    g.effects.append({"kind": "resist", "target": tgt.uid,
                      "amount": eff.get("amount", 1), "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains Resist "
           f"+{eff.get('amount', 1)}")


@effect("cant_challenge")
def _eff_cant_challenge(g, p, ctx, eff):
    """Up to N chosen opposing characters can't challenge during their next
    turn. Recorded as a timed effect keyed to the *victim's* next turn, so it
    survives our turn and lapses at the start of theirs."""
    picked = []
    for _ in range(eff.get("count", 1)):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.uid not in [x.uid for x in picked])
        if tgt is None:
            break
        picked.append(tgt)
        # Expires at the start of OUR next turn, so it covers their whole
        # turn. (until=1-p expired at the start of theirs, before it could
        # stop anything.)
        g.effects.append({"kind": "no_challenge", "target": tgt.uid,
                          "amount": 0, "until": p})
    if picked:
        g.emit("schema: " + ", ".join(c.card.base_name for c in picked)
               + " can't challenge next turn")


@effect("grant_triggered_ability")
def _eff_grant_triggered_ability(g, p, ctx, eff):
    """Grant a triggered ability to your characters for a duration
    (Hero Work). Stored as a timed entry in g.effects, so the existing
    end-of-turn sweep expires it with everything else."""
    g.effects.append({
        "kind": "granted_trigger",
        "target": None,
        "amount": 0,
        "owner": p,
        "classification": eff.get("classification"),
        "granted_target": eff.get("target_uid"),
        "granted_once": bool(eff.get("once")),
        "granted_trigger": eff.get("trigger"),
        "granted_effect": eff.get("effect"),
        "granted_condition": eff.get("condition"),
        "until": "eot" if eff.get("duration", "eot") == "eot" else p,
    })
    g.emit(f"schema: grants a {eff.get('trigger')} ability to "
           f"{eff.get('classification') or 'your'} characters")


def _playable_now(g, ch, p):
    """Ready character that can still quest or challenge this turn."""
    return not ch.exerted and g.is_dry(ch)


@effect("stat_mod_multi")
def _eff_stat_mod_multi(g, p, ctx, eff):
    """Up to N chosen characters get +X to a stat this turn (Lionheart -
    Incumbent Mayor APPROVAL RATING). Heuristic: the characters that can
    still quest this turn, highest Lore first; fall back to anyone."""
    n = eff.get("count", 2)
    mine = list(g.my_chars(p))
    ready = [c for c in mine if _playable_now(g, c, p)]
    pool = sorted(ready, key=lambda c: (g.eff_lore(c), g.eff_strength(c)),
                  reverse=True)
    if len(pool) < n:
        rest = [c for c in mine if c not in pool]
        pool += sorted(rest, key=lambda c: g.eff_lore(c), reverse=True)
    stat = eff.get("stat", "lore")
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    for c in pool[:n]:
        g.effects.append({"kind": stat, "target": c.uid,
                          "amount": eff.get("amount", 1), "until": until})
        g.emit(f"schema: {c.card.base_name} {eff.get('amount', 1):+d} {stat}")


@effect("grant_trigger_to_chosen")
def _eff_grant_trigger_to_chosen(g, p, ctx, eff):
    """Chosen character of yours gets an optional stat change and a granted
    triggered ability this turn (Mulan - Martial Arts Master WAY OF THE HERO:
    +2 Strength and 'whenever this character challenges, draw a card').
    Heuristic: your strongest character that can still challenge."""
    mine = [c for c in g.my_chars(p)
            if not c.exerted and (g.is_dry(c) or g.has_rush(c))]
    if not mine:
        mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = max(mine, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    if eff.get("stat"):
        g.effects.append({"kind": eff["stat"], "target": tgt.uid,
                          "amount": eff.get("amount", 0), "until": until})
    g.effects.append({
        "kind": "granted_trigger", "target": None, "amount": 0, "owner": p,
        "classification": None, "granted_target": tgt.uid,
        "granted_once": False, "granted_trigger": eff.get("trigger"),
        "granted_effect": eff.get("effect"),
        "granted_condition": eff.get("condition"), "until": until})
    g.emit(f"schema: {tgt.card.base_name} gets "
           + (f"{eff.get('amount', 0):+d} {eff['stat']} and " if eff.get("stat") else "")
           + f"a {eff.get('trigger')} ability")


@effect("grant_keyword_wet")
def _eff_grant_keyword_wet(g, p, ctx, eff):
    """Chosen character gains a keyword this turn, aimed where it matters:
    for Rush, a ready character played this turn (Mulan - Martial Arts Master
    WARRIOR SPIRIT). With no such character the grant is wasted, so skip."""
    kw = eff.get("keyword", "rush")
    pool = [c for c in g.my_chars(p) if not c.exerted and not g.is_dry(c)
            and not g.has_rush(c)]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": kw, "target": tgt.uid, "amount": 0,
                      "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {kw}")


@effect("grant_keywords_classification")
def _eff_grant_keywords_classification(g, p, ctx, eff):
    """Chosen character of a classification gains several keywords
    (Demona - Imperious Spellcaster: chosen Gargoyle gains Rush and Evasive
    until the start of your next turn). Heuristic: a ready Gargoyle played
    this turn first (Rush lets it challenge now), else the best quester that
    still lacks a keyword."""
    want = eff.get("classification")
    kws = eff.get("keywords") or []
    pool = [c for c in g.my_chars(p)
            if (not want or has_classification(g, c, want))
            and any(not (any(e["kind"] == k and e["target"] == c.uid
                            for e in g.effects) if g.effects else False) for k in kws)]
    if not pool:
        return
    wet = [c for c in pool if not c.exerted and not g.is_dry(c)]
    tgt = max(wet or pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    for k in kws:
        g.effects.append({"kind": k, "target": tgt.uid, "amount": 0,
                          "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {', '.join(kws)}")


@effect("challenge_ready_chosen")
def _eff_challenge_ready_chosen(g, p, ctx, eff):
    """Chosen character can challenge ready characters this turn
    (Shere Khan - Khan Industries CEO NEW INCENTIVE). Heuristic: your
    strongest character able to challenge now."""
    pool = [c for c in g.my_chars(p)
            if not c.exerted and (g.is_dry(c) or g.has_rush(c))
            and not abilities.cant_challenge(g, c)]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_strength(c), g.eff_willpower(c)))
    g.effects.append({"kind": "challenge_ready", "target": tgt.uid,
                      "amount": 0, "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} can challenge ready characters")


@effect("opp_no_actions")
def _eff_opp_no_actions(g, p, ctx, eff):
    """Opponents can't play actions until the start of your next turn
    (Toulouse - Rough and Tumble). Songs are actions, so singing is blocked
    too. Read by blocks_opponent_play."""
    g.effects.append({"kind": "opp_no_actions", "target": None, "amount": 0,
                      "owner": p, "until": p, "items": bool(eff.get("items"))})
    g.emit("schema: opponents can't play actions until your next turn")


@effect("grant_sing_bonus")
def _eff_grant_sing_bonus(g, p, ctx, eff):
    """Ancestral Guitar FROM THE HEART: chosen character gains Singer and
    counts as having +N cost to sing songs this turn."""
    songs = [c for c in g.players[p].hand if getattr(c, "is_song", False)]
    tgt = _guitar_target(g, p, eff.get("amount", 2), songs)
    if tgt is None:
        return
    g.effects.append({"kind": "sing_bonus", "target": tgt.uid,
                      "amount": eff.get("amount", 2), "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} sings as cost "
           f"{abilities.singer_value(g, tgt)} this turn")


def _strongest_opp(g, p, cond=None):
    return abilities._best_opp_char(
        g, p, cond=cond or (lambda gg, c: True),
        key=lambda c: (g.eff_strength(c), g.eff_lore(c)))


@effect("debuff_no_sing")
def _eff_debuff_no_sing(g, p, ctx, eff):
    """Chosen character gets -N Strength and can't exert to sing songs until
    the start of your next turn (Mamá Imelda's Blessing). Heuristic: the
    opposing character with the best singing value, then Strength."""
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (abilities.singer_value(g, c), g.eff_strength(c)))
    if tgt is None:
        return
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": -eff.get("amount", 1), "until": p})
    g.effects.append({"kind": "no_sing", "target": tgt.uid, "amount": 0,
                      "until": p})
    g.emit(f"schema: {tgt.card.base_name} -{eff.get('amount', 1)} Str, can't sing")


@effect("buff_your_filtered")
def _eff_buff_your_filtered(g, p, ctx, eff):
    """Your characters matching a filter get +N to a stat this turn
    (Goofy - Dancing Superstar: your other characters with Singer +1 Lore)."""
    me = ctx.get("char")
    n = 0
    for c in g.my_chars(p):
        if eff.get("exclude_self") and me is not None and c.uid == me.uid:
            continue
        if eff.get("singer") and not has_singer(g, c):
            continue
        if eff.get("classification") and not has_classification(g, c, eff["classification"]):
            continue
        g.effects.append({"kind": eff.get("stat", "lore"), "target": c.uid,
                          "amount": eff.get("amount", 1), "until": "eot"})
        n += 1
    g.emit(f"schema: {n} character(s) {eff.get('amount', 1):+d} {eff.get('stat', 'lore')}")


@effect("no_challenge_damage_chosen")
def _eff_no_challenge_damage_chosen(g, p, ctx, eff):
    """Chosen character of yours takes no damage while challenging this turn
    (Pushing Boundaries). Heuristic: your strongest character that can still
    challenge."""
    pool = [c for c in g.my_chars(p)
            if not c.exerted and (g.is_dry(c) or g.has_rush(c))] \
        or list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    g.effects.append({"kind": "no_challenge_damage", "target": tgt.uid,
                      "amount": 0, "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} takes no damage challenging")


@effect("mass_grant")
def _eff_mass_grant(g, p, ctx, eff):
    """Your (other) characters gain keywords until the start of your next
    turn (Wasabi - Future Thinker: Resist +1 and Ward)."""
    me = ctx.get("char")
    n = 0
    for c in list(g.my_chars(p)):
        if eff.get("exclude_self") and me is not None and c.uid == me.uid:
            continue
        for kw, amt in (eff.get("keywords") or {}).items():
            g.effects.append({"kind": kw, "target": c.uid, "amount": amt,
                              "until": "eot" if eff.get("duration") == "eot" else p})
        n += 1
    g.emit(f"schema: {n} character(s) gain {', '.join(eff.get('keywords') or {})}")


@effect("grant_keyword_best")
def _eff_grant_keyword_best(g, p, ctx, eff):
    """Chosen character of yours gains a keyword for a duration, aimed by
    purpose: "alert" at your strongest ready character without Evasive or
    Alert; "resist"/"evasive" at your best quester."""
    kw = eff.get("keyword")
    mine = list(g.my_chars(p))
    if kw == "alert":
        mine = [c for c in mine if not c.exerted and g.is_dry(c)
                and not g.can_challenge_evasive(c)]
        key = lambda c: g.eff_strength(c)
    else:
        key = lambda c: (g.eff_lore(c), g.eff_strength(c))
    if not mine:
        return
    tgt = max(mine, key=key)
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": kw, "target": tgt.uid,
                      "amount": eff.get("amount", 0), "until": until})
    g.emit(f"schema: {tgt.card.base_name} gains {kw}")


@effect("no_challenge_chosen")
def _eff_no_challenge_chosen(g, p, ctx, eff):
    """Chosen opposing character can't challenge until the start of your
    next turn (Chief Bogo, Mr. Big). Heuristic: their strongest."""
    tgt = _strongest_opp(g, p, cond=lambda gg, c: not any(
        e["kind"] == "no_challenge" and e["target"] == c.uid
        for e in gg.effects))
    if tgt is None:
        return
    g.effects.append({"kind": "no_challenge", "target": tgt.uid,
                      "amount": 0, "until": p})
    g.emit(f"schema: {tgt.card.base_name} can't challenge")


@effect("grant_to_merged")
def _eff_grant_to_merged(g, p, ctx, eff):
    """'This character gains <keyword> until the start of your next turn'
    on the character just shifted (Meilin Lee - Superficially Obedient)."""
    ch = ctx.get("char")
    if ch is None:
        return
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    g.effects.append({"kind": eff.get("keyword"), "target": ch.uid,
                      "amount": eff.get("amount", 0), "until": until})


@effect("mass_grant_class")
def _eff_mass_grant_class(g, p, ctx, eff):
    """Your characters of a classification gain keywords (and optionally can
    challenge ready characters) for a duration (Protective Aura, Attack of
    the Vine!)."""
    until = "eot" if eff.get("duration", "eot") == "eot" else p
    n = 0
    for c in g.my_chars(p):
        if eff.get("classification") and not has_classification(g, c, eff["classification"]):
            continue
        for kw, amt in (eff.get("keywords") or {}).items():
            g.effects.append({"kind": kw, "target": c.uid, "amount": amt,
                              "until": until})
        n += 1
    g.emit(f"schema: {n} {eff.get('classification', '')} character(s) gain "
           f"{', '.join(eff.get('keywords') or {})}")


@effect("buff_chosen_turn")
def _eff_buff_chosen_turn(g, p, ctx, eff):
    """Chosen character of yours gets stat/keyword boosts this turn (Alpha
    WHO WANTS A TREAT?, Translation Collar, The Weedwhacker). Heuristic: your
    strongest ready character; "quester": the best ready, dry quester."""
    mine = [c for c in g.my_chars(p) if not c.exerted] or list(g.my_chars(p))
    if eff.get("filter_classification"):          # Flash: a Detective
        want = eff["filter_classification"]
        mine = [c for c in g.my_chars(p) if has_classification(g, c, want)]
    if eff.get("aim") == "quester":
        mine = [c for c in g.my_chars(p) if not c.exerted and g.is_dry(c)]
        key = lambda c: g.eff_lore(c)
    else:
        key = lambda c: g.eff_strength(c)
    if not mine:
        return
    tgt = max(mine, key=key)
    for kw, amt in (eff.get("grants") or {}).items():
        g.effects.append({"kind": kw, "target": tgt.uid, "amount": amt,
                          "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} gets {eff.get('grants')}")


@effect("muntz_quest")
def _eff_muntz_quest(g, p, ctx, eff):
    """Charles Muntz FIND THAT BIRD!: look at the top card; if it's a
    character named Kevin, take it and gain 3 lore; else top or bottom."""
    pl = g.players[p]
    if not pl.deck:
        return
    top = pl.deck[-1]
    if top.is_character and top.base_name == "Kevin":
        pl.hand.append(pl.deck.pop())
        g.gain_lore(p, 3, "FIND THAT BIRD!")
    else:
        _eff_scry_one(g, p, ctx, eff)


@effect("pump_by_willpower")
def _eff_pump_by_willpower(g, p, ctx, eff):
    """Chosen character gets +Strength equal to their Willpower this turn
    (Ranger Team-Up). Heuristic: your ready character with the most
    Willpower that can still challenge."""
    pool = [c for c in g.my_chars(p) if not c.exerted
            and (g.is_dry(c) or g.has_rush(c))] or list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_willpower(c))
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": g.eff_willpower(tgt), "until": "eot"})


@effect("support_with_willpower")
def _eff_support_with_willpower(g, p, ctx, eff):
    """Add this character's Willpower to another chosen character's Strength
    this turn (Zipper - Big Helper). Heuristic: your strongest ready
    character that can still challenge."""
    me = ctx.get("char")
    pool = [c for c in g.my_chars(p) if c.uid != getattr(me, "uid", None)
            and not c.exerted and (g.is_dry(c) or g.has_rush(c))]
    if not pool or me is None:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    g.effects.append({"kind": "str", "target": tgt.uid,
                      "amount": g.eff_willpower(me), "until": "eot"})


@effect("protect_chosen")
def _eff_protect_chosen(g, p, ctx, eff):
    """Chosen character can't be challenged until the start of your next
    turn (Mother Will Protect You). Heuristic: your best quester."""
    mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = max(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    g.effects.append({"kind": "protected", "target": tgt.uid, "amount": 0,
                      "until": p})


@effect("evasive_best_until")
def _eff_evasive_best_until(g, p, ctx, eff):
    """Chosen character of yours gains Evasive until the start of your next
    turn (Mother's Necklace). Your best quester."""
    mine = [c for c in g.my_chars(p) if not g.has_evasive(c)]
    if not mine:
        return
    tgt = max(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    g.effects.append({"kind": "evasive", "target": tgt.uid, "amount": 0,
                      "until": p})


@effect("cant_hold_back")
def _eff_cant_hold_back(g, p, ctx, eff):
    """Exert chosen opposing character and move all damage from all other
    characters to it (Can't Hold It Back Anymore). Heuristic: the one the
    gathered damage banishes, else the best."""
    total = sum(c.damage for c in g.chars.values())

    def gathered(t):
        return total - t.damage
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.damage + gathered(c) >= g.eff_willpower(c),
                             g.eff_lore(c)))
    if tgt is None:
        return
    g.exert(tgt)
    for c in list(g.chars.values()):
        if c.uid != tgt.uid and c.damage and tgt.uid in g.chars:
            g.move_damage(c, tgt, c.damage)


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
        amount = g.eff_strength(me) if me is not None and _obj_is_char(me) else 0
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


@effect("lose_keyword")
def _lose_keyword(g, p, ctx, eff):
    """This character loses a keyword this turn (Maui - Soaring Demigod
    loses Reckless)."""
    me = _src(ctx)
    if me is not None:
        g.effects.append({"kind": "lose_" + eff.get("keyword", "reckless"),
                          "target": me.uid, "amount": 0, "until": "eot"})


@effect("loc_challenge_buff")
def _loc_challenge_buff(g, p, ctx, eff):
    """Your characters get +N Strength while challenging a location this turn
    (Olympus Would Be That Way)."""
    g.effects.append({"kind": "loc_challenge_str", "target": None, "owner": p,
                      "amount": eff.get("amount", 3), "until": "eot"})


@effect("others_no_quest")
def _others_no_quest(g, p, ctx, eff):
    """Your other characters can't quest for the rest of this turn
    (Isabela Madrigal - Golden Child)."""
    me = _src(ctx)
    for c in g.my_chars(p):
        if me is None or c.uid != getattr(me, "uid", None):
            g.turn_flags.add(("no_quest", c.uid))


@effect("buff_per_hand")
def _buff_per_hand(g, p, ctx, eff):
    """Chosen character gets +1 Strength this turn for each card in your
    hand (Triton's Trident)."""
    pool = [c for c in g.my_chars(p) if not c.exerted] or list(g.my_chars(p))
    if pool:
        c = max(pool, key=lambda c: g.eff_strength(c))
        g.effects.append({"kind": "str", "target": c.uid,
                          "amount": len(g.players[p].hand), "until": "eot"})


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


@effect("debuff_per_named_items")
def _debuff_per_named_items(g, p, ctx, eff):
    """Chosen character gets -1 Strength this turn for each of your items
    with a name (Microbots)."""
    n = sum(1 for i in g.items[p] if i.card.base_name == eff.get("name"))
    tgt = A._best_opp_char(g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt is not None and n:
        g.effects.append({"kind": "str", "target": tgt.uid, "amount": -n,
                          "until": "eot"})


@effect("protect_source")
def _protect_source(g, p, ctx, eff):
    """This character can't be challenged until the start of your next turn
    (Isabela Madrigal - In the Moment)."""
    me = _src(ctx)
    if me is not None and _obj_is_char(me):
        g.effects.append({"kind": "protected", "target": me.uid, "amount": 0,
                          "until": p})


@effect("debuff_by_source_lore")
def _debuff_by_source_lore(g, p, ctx, eff):
    """Chosen opposing character loses Strength equal to this character's
    Lore (Minnie Mouse - Storyteller)."""
    me = _src(ctx)
    n = g.eff_lore(me) if me is not None and _obj_is_char(me) else 0
    tgt = A._best_opp_char(g, p, key=lambda c: (g.eff_strength(c), g.eff_lore(c)))
    if tgt is not None and n:
        g.effects.append({"kind": "str", "target": tgt.uid, "amount": -n,
                          "until": "eot" if eff.get("duration", "eot") == "eot" else p})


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
    g._play_card(p, card, {"exerted": True}, free=True, from_hand=False)


@effect("buff_other_until")
def _eff_buff_other_until(g, p, ctx, eff):
    """Another chosen character of yours gets these stats / keywords until
    the start of your next turn (Pascal - Giant Chameleon NEW PERSPECTIVE).
    Heuristic: one that can still quest this turn, then the highest Lore."""
    me = _src(ctx)
    pool = [c for c in g.my_chars(p) if me is None or c.uid != me.uid]
    if not pool:
        return
    tgt = max(pool, key=lambda c: (not c.exerted and g.is_dry(c),
                                   g.eff_lore(c), g.eff_strength(c)))
    for kind, amt in eff["grants"].items():
        g.effects.append({"kind": kind, "target": tgt.uid, "amount": amt,
                          "until": p})
    g.emit(f"schema: {tgt.card.base_name} gets {eff['grants']}")


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
from ... import abilities as A  # noqa: E402
