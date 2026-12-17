"""One-card effect types named after the card they implement, for effects with
no action word in their type name (Chem Ball, Bambi, Headless Horseman, ...).
"""
import json
from ..tables import effect
from ..entries import registry
from ..core import apply_effect, has_classification
from ..statics import (
    discard_protected, discard_protected_always, item_has_ward,
    top_card_faceup,
)
from ..dispatch import _ink_facedown, dispatch_card_under, dispatch_self_mill
from ..conditions import _cards_under, _cond_can_kill_with_damage
from .common import _best_location, _move_char_to, _under_pile
from .deck_hand import _eff_reveal_top_take_type


@effect("opponent_scatter")
def _eff_opponent_scatter(g, p, ctx, eff):
    """Chosen opponent picks 3 of their characters: one to hand, one to the
    bottom of their deck, one to the top (The Family Scattered).

    The opponent chooses, so the heuristic is theirs, not ours: they keep the
    best body (top of deck, drawn next turn), take the middle one back to
    hand, and bury the worst. With fewer than 3 characters, everything they
    have is scattered, cheapest destination first.
    """
    opp = g.target_opponent(p)
    if opp is None:
        return
    mine = list(g.my_chars(opp))
    if not mine:
        return
    ranked = sorted(mine, key=lambda c: (g.eff_lore(c), g.eff_strength(c),
                                         c.card.cost), reverse=True)
    picks = ranked[:3]
    dests = ["top", "hand", "bottom"][:len(picks)]
    for c, dest in zip(picks, dests):
        g.chars.pop(c.uid, None)
        if dest == "hand":
            g.players[opp].hand.append(c.card)
        elif dest == "top":
            g.players[opp].deck.append(c.card)      # top of deck == end
        else:
            g.players[opp].deck.insert(0, c.card)
        g.emit(f"schema: {c.card.base_name}(P{opp}) -> {dest}")


@effect("this_is_business")
def _eff_this_is_business(g, p, ctx, eff):
    """Chosen opponent chooses: they reveal and discard a card of your choice
    and get 2 ink drops, or you draw and get 2 ink drops. Heuristic for the
    opponent: give up their card (and take the drops) whenever they have one,
    since the other mode is a card plus 2 drops for you."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    pl = g.players[opp]
    if pl.hand:
        pick = max(pl.hand, key=lambda c: c.cost)
        pl.hand.remove(pick)
        g.discard_card(opp, pick)
        g.emit(f"schema: P{opp} discards {pick.name}")
        g.gain_ink_drop(opp, 2, "This Is Business")
    else:
        g.draw(p, 1)
        g.gain_ink_drop(p, 2, "This Is Business")


@effect("chem_ball")
def _eff_chem_ball(g, p, ctx, eff):
    """Chem Ball burst: get 1 ink drop, then apply the rider."""
    g.gain_ink_drop(p, 1, ctx.get("card").base_name)
    if eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("kit_choice")
def _eff_kit_choice(g, p, ctx, eff):
    """Kit Cloudkicker - Sure Shot AERIAL ACROBATICS: choose one -- get an ink
    drop, or deal 1 damage to chosen character. Heuristic: the damage only
    when it banishes something."""
    if _cond_can_kill_with_damage(g, p, ctx, {"amount": 1}):
        tgt = abilities._best_opp_char(
            g, p, cond=lambda gg, c: c.damage + max(0, 1 - gg.eff_resist(c))
            >= gg.eff_willpower(c))
        if tgt is not None:
            g.deal_damage(tgt, 1)
            return
    g.gain_ink_drop(p, 1, "AERIAL ACROBATICS")


@effect("punch")
def _eff_punch(g, p, ctx, eff):
    """Chosen character gains Rush and Challenger +2 this turn (You've Got
    Some Punch). Heuristic: a ready character played this turn (Rush lets
    it challenge now), else your strongest ready character."""
    wet = [c for c in g.my_chars(p) if not c.exerted and not g.is_dry(c)]
    ready = [c for c in g.my_chars(p) if not c.exerted]
    pool = wet or ready or list(g.my_chars(p))
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    for kw, amt in (("rush", 0), ("challenger", 2)):
        g.effects.append({"kind": kw, "target": tgt.uid, "amount": amt,
                          "until": "eot"})
    g.emit(f"schema: {tgt.card.base_name} gains Rush and Challenger +2")


@effect("one_and_only")
def _eff_one_and_only(g, p, ctx, eff):
    """Choose a character; banish all other characters with the same name
    (One and Only). Heuristic: the name that banishes the most opposing
    lore net of your own; skip if no name gains anything."""
    best, gain = None, 0
    for name in {c.card.base_name for c in g.chars.values()}:
        group = [c for c in g.chars.values() if c.card.base_name == name]
        if len(group) < 2:
            continue
        # keep the copy that is best for us: our own best, else any
        keep = max(group, key=lambda c: (c.owner == p, g.eff_lore(c)))
        val = sum((g.eff_lore(c) + 1) * (1 if c.owner != p else -1)
                  for c in group if c is not keep)
        if val > gain:
            best, gain = (name, keep), val
    if best is None:
        return
    name, keep = best
    for c in [c for c in g.chars.values()
              if c.card.base_name == name and c is not keep]:
        g.banish_char(c, cause="effect")


@effect("siphon")
def _eff_siphon(g, p, ctx, eff):
    """Source of the Vine SIPHON: whenever an opposing character quests, you
    gain 1 lore unless their player pays 1 Ink. The questing player's choice
    is part of their quest action (engine adds a ("siphon", "refuse")
    variant for search); without a choice they pay when they can."""
    opp = g.active if g.active != p else g.target_opponent(p)
    refuse = (getattr(g, "action_choices", {}) or {}).get("siphon") == "refuse"
    if not refuse and g.players[opp].ink_ready >= 1:
        g.pay_ink(opp, 1)
        g.emit(f"schema: P{opp} pays 1 ink (SIPHON)")
    else:
        g.gain_lore(p, 1, "SIPHON")


def _opponent_wants_ink_top(g, q):
    """Laugh Canister COPYCAT: chosen opponent MAY put their top card into
    their inkwell. They decline when it hurts them:
      - their deck is nearly empty (each card taken brings decking closer),
      - their top card is faceup (Roz) and is one they want to draw,
      - a catch-up ability of theirs needs the other player to have more
        ink, and taking this card would switch it off,
      - they already have more ink than anything in their hand needs.
    Otherwise a free card of ink is taken."""
    pl = g.players[q]
    if len(pl.deck) <= 6:
        return False
    if top_card_faceup(g, q) and pl.deck:
        top = pl.deck[-1]
        if top.cost <= pl.ink_total + 2 or top.is_character:
            return False
    other = g.players[g.target_opponent(q)]
    if other.ink_total == pl.ink_total + 1:
        for src in list(g.my_chars(q)) + list(g.items[q]) + list(g.my_locs(q)):
            for e in registry().get(src.card.name) or ():
                if isinstance(e, dict) and "opponent_more_inkwell" in json.dumps(e):
                    return False
    need = max([c.cost for c in pl.hand] or [0])
    if pl.ink_total >= need + 3 and pl.ink_total >= 8:
        return False
    return True


@effect("laugh_canister")
def _eff_laugh_canister(g, p, ctx, eff):
    """Laugh Canister COPYCAT: you put your top card into your inkwell; the
    chosen opponent may do the same (their choice, see
    _opponent_wants_ink_top)."""
    if g.players[p].deck:
        _ink_facedown(g, p, g.players[p].deck.pop())
    q = g.target_opponent(p)
    if q is not None and g.players[q].deck and _opponent_wants_ink_top(g, q):
        _ink_facedown(g, q, g.players[q].deck.pop())
        g.emit(f"schema: P{q} also inks their top card")
    else:
        g.emit(f"schema: P{q} declines to ink their top card")


@effect("quackerjack")
def _eff_quackerjack(g, p, ctx, eff):
    """Put the top 4 cards into your discard; you may deal 1 damage to chosen
    character per item card milled (Quackerjack EVIL DESIGN)."""
    pl = g.players[p]
    n = min(eff.get("count", 4), len(pl.deck))
    milled = [pl.deck.pop() for _ in range(n)]
    pl.discard.extend(milled)
    items = sum(1 for c in milled if c.is_item)
    if milled:
        dispatch_self_mill(g, p, milled)
    if items:
        tgt = abilities._best_opp_char(
            g, p, key=lambda c: (c.damage + max(0, items - g.eff_resist(c))
                                 >= g.eff_willpower(c), g.eff_lore(c)))
        if tgt is not None:
            g.deal_damage(tgt, items)


@effect("closet_door")
def _eff_closet_door(g, p, ctx, eff):
    """Closet Door Portal WHO'S THERE?: look at the top 3; you may play a
    character, item or location with cost 6 or less for free; rest bottom;
    then put this card into your inkwell."""
    pl = g.players[p]
    n = min(3, len(pl.deck))
    looked = [pl.deck.pop() for _ in range(n)]
    hits = [c for c in looked if not c.is_action and c.cost <= eff.get("max_cost", 6)]
    pick = max(hits, key=lambda c: c.cost) if hits else None
    for c in looked:
        if c is not pick:
            pl.deck.insert(0, c)
    src = ctx.get("source")
    if src is not None and src in g.items[p]:
        g.items[p].remove(src)
        _ink_facedown(g, p, src.card)
    if pick is not None:
        g.emit(f"schema: plays {pick.name} free (Closet Door Portal)")
        g._play_card(p, pick, {}, free=True)


@effect("staff_next")
def _eff_staff_next(g, p, ctx, eff):
    """Powhatan's Staff: the next character you play this turn enters play
    exerted and gains Bodyguard until the start of your next turn."""
    g.turn_flags.add(("staff_next", p))


@effect("compass")
def _eff_compass(g, p, ctx, eff):
    """John Smith's Compass YOUR PATH: reveal the top card; a character with
    cost 3 or less or named Pocahontas goes to hand, else to the bottom."""
    pl = g.players[p]
    if not pl.deck:
        return
    c = pl.deck.pop()
    if c.is_character and (c.cost <= 3 or c.base_name == "Pocahontas"):
        pl.hand.append(c)
    else:
        pl.deck.insert(0, c)


@effect("morgana")
def _eff_morgana(g, p, ctx, eff):
    """Choose an opposing character and move 1 damage from each other
    character to them (Morgana Macawber - Reformed Spellcaster). Heuristic:
    the opposing character that the gathered damage banishes, else the
    best one."""
    damaged = [c for c in g.chars.values() if c.damage > 0]
    if not damaged:
        return
    def total_for(t):
        return sum(1 for c in damaged if c.uid != t.uid)
    tgt = abilities._best_opp_char(
        g, p, key=lambda c: (c.damage + total_for(c) >= g.eff_willpower(c),
                             g.eff_lore(c), g.eff_strength(c)))
    if tgt is None:
        return
    for c in list(damaged):
        if c.uid != tgt.uid and c.uid in g.chars and tgt.uid in g.chars:
            g.move_damage(c, tgt, 1)


@effect("snowman")
def _eff_snowman(g, p, ctx, eff):
    """Chosen opponent chooses YES! (you gain 3 lore) or NO! (they put a
    character of theirs on the bottom of their deck) -- Do You Want to Build
    A Snowman? Their heuristic: NO! when 3 lore would win you the game or
    they have a cheap, low-lore character to spare; otherwise YES!."""
    opp = g.target_opponent(p)
    if opp is None:
        return
    theirs = list(g.my_chars(opp))
    worst = min(theirs, key=lambda c: (g.eff_lore(c), c.card.cost)) if theirs else None
    lethal = g.players[p].lore + 3 >= g.lore_to_win
    if worst is not None and (lethal or (g.eff_lore(worst) <= 1
                                         and worst.card.cost <= 3)):
        g.chars.pop(worst.uid, None)
        g.players[opp].deck.insert(0, worst.card)
        g.players[opp].discard.extend(list(worst.under) + list(worst.boosted))
        g.emit(f"schema: P{opp} says NO! and bottoms {worst.card.base_name}")
    else:
        g.gain_lore(p, 3, "Build A Snowman: YES!")


@effect("colors_of_the_wind")
def _eff_colors_of_the_wind(g, p, ctx, eff):
    """Each player reveals the top card of their deck; draw a card for each
    different ink type revealed (Colors of the Wind)."""
    inks = set()
    for q in g.seat_order(p):
        if g.players[q].deck:
            inks |= set(g.players[q].deck[-1].ink_types)
    g.draw(p, len(inks))


@effect("mystical_summon")
def _eff_mystical_summon(g, p, ctx, eff):
    """Play a character with cost N or less for free; it gains Rush; banish
    it at the end of your turn (Mystical Inkcaster SPECIAL SUMMONS).
    Heuristic: the costliest one in hand."""
    pl = g.players[p]
    pool = [c for c in pl.hand if c.is_character and c.cost <= eff.get("max_cost", 5)]
    if not pool:
        return
    c = max(pool, key=lambda c: c.cost)
    g._play_card(p, c, {}, free=True)
    obj = next((x for x in g.my_chars(p) if x.card is c), None)
    if obj is not None:
        g.effects.append({"kind": "rush", "target": obj.uid, "amount": 0, "until": "eot"})
        g.effects.append({"kind": "banish_at_eot", "target": obj.uid,
                          "amount": 0, "until": "eot"})


@effect("roo_hop")
def _eff_roo_hop(g, p, ctx, eff):
    """Put this character facedown under one of your characters or locations
    with Boost (Roo - Little Helper HOPPING IN). Heuristic: a character with
    an under-count payoff first, else any."""
    me = ctx.get("source")
    if me is None or me.uid not in g.chars:
        return
    cands = [o for o in list(g.my_chars(p)) + list(g.my_locs(p))
             if o.uid != me.uid and abilities.boost_cost(o.card) is not None]
    if not cands:
        return
    tgt = max(cands, key=lambda o: (_cards_under(o), o.card.cost))
    g.chars.pop(me.uid, None)
    _under_pile(tgt).append(me.card)
    g.emit(f"schema: {me.card.base_name} hops under {tgt.card.base_name}")
    dispatch_card_under(g, p, tgt, False)


@effect("darkwing_gadgeteer")
def _eff_darkwing_gadgeteer(g, p, ctx, eff):
    """Put an item card from your discard on the bottom of your deck; if you
    do, you may play an item with cost 5 or less from your discard for free
    (Darkwing Duck - Dashing Gadgeteer). Heuristic: bottom the cheapest,
    play the best of the rest."""
    pl = g.players[p]
    items = [c for c in pl.discard if c.is_item]
    if len(items) < 2:
        return
    bottom = min(items, key=lambda c: c.cost)
    pl.discard.remove(bottom)
    pl.deck.insert(0, bottom)
    rest = [c for c in pl.discard if c.is_item and c.cost <= eff.get("max_cost", 5)]
    if rest:
        c = max(rest, key=lambda c: c.cost)
        pl.discard.remove(c)
        g._play_card(p, c, {}, free=True)


@effect("wipe_out")
def _eff_wipe_out(g, p, ctx, eff):
    """Put chosen character with Bodyguard or item into their player's
    inkwell (Wipe Out!). Heuristic: the opponent's costliest such target."""
    cands = [(c, "char") for c in g.opp_chars(p)
             if g.has_bodyguard(c) and not abilities.has_ward(g, c)] + \
            [(i, "item") for i in g.opp_items(p) if not item_has_ward(g, i)]
    if not cands:
        return
    obj, kind = max(cands, key=lambda t: t[0].card.cost)
    if kind == "char":
        g.chars.pop(obj.uid, None)
        g.players[obj.owner].discard.extend(list(obj.under) + list(obj.boosted))
    else:
        g.items[obj.owner].remove(obj)
    _ink_facedown(g, obj.owner, obj.card)


@effect("contain")
def _eff_contain(g, p, ctx, eff):
    """Containment Unit GOT YOU NOW: choose a character; they can't challenge
    or quest while this item is in play. Heuristic: the opponent's best."""
    src = ctx.get("source")
    tgt = abilities._best_opp_char(g, p)
    if tgt is None or src is None:
        return
    g.effects.append({"kind": "contained", "target": tgt.uid, "amount": 0,
                      "source_uid": src.uid, "until": None})


@effect("lets_get_dangerous")
def _eff_lets_get_dangerous(g, p, ctx, eff):
    """Each player shuffles, reveals the top card; a revealed character may
    be played for free (always), otherwise it goes to the bottom
    (Let's Get Dangerous)."""
    for q in g.seat_order(p):
        pl = g.players[q]
        g.rng.shuffle(pl.deck)
        if not pl.deck:
            continue
        c = pl.deck.pop()
        if c.is_character:
            g._play_card(q, c, {}, free=True)
        else:
            pl.deck.insert(0, c)


@effect("bambi")
def _eff_bambi(g, p, ctx, eff):
    """Reveal a number of cards from the top equal to the cards under this
    character; characters go to hand, the rest to the bottom (Bambi -
    Ethereal Fawn COME SEE!)."""
    me = ctx.get("source") or ctx.get("char")
    n = _cards_under(me) if me is not None else 0
    if n:
        _eff_reveal_top_take_type(g, p, ctx, {"count": n,
                                              "filter": {"card_type": "character"}})


@effect("sudden_scare")
def _eff_sudden_scare(g, p, ctx, eff):
    """Put chosen opposing character into their inkwell facedown; that
    player puts the top card of their deck into their inkwell facedown."""
    tgt = abilities._best_opp_char(g, p)
    if tgt is None:
        return
    q = tgt.owner
    g.chars.pop(tgt.uid, None)
    g.players[q].discard.extend(list(tgt.under) + list(tgt.boosted))
    _ink_facedown(g, q, tgt.card)
    if g.players[q].deck:
        _ink_facedown(g, q, g.players[q].deck.pop())


@effect("badge")
def _eff_badge(g, p, ctx, eff):
    """Chosen character gains Resist +1 and the Detective classification
    until the start of your next turn (Detective's Badge). Heuristic: your
    best quester that isn't a Detective yet, else your best quester."""
    mine = list(g.my_chars(p))
    if not mine:
        return
    tgt = max(mine, key=lambda c: (not has_classification(g, c, "Detective"),
                                   g.eff_lore(c)))
    g.effects.append({"kind": "resist", "target": tgt.uid, "amount": 1, "until": p})
    g.effects.append({"kind": "classification", "target": tgt.uid, "amount": 0,
                      "what": "Detective", "until": p})


@effect("headless_horseman")
def _eff_headless_horseman(g, p, ctx, eff):
    """Each player draws 3, then discards 3 at random; deal 2 damage to a
    chosen opposing character for each action discarded this way."""
    actions = 0
    for q in g.seat_order(p):
        g.draw(q, 3)
        pl = g.players[q]
        for _ in range(min(3, len(pl.hand))):
            c = g.rng.choice(pl.hand)
            pl.hand.remove(c)
            g.discard_card(q, c)
            actions += 1 if c.is_action else 0
    if actions:
        tgt = abilities._best_opp_char(g, p)
        if tgt is not None:
            g.deal_damage(tgt, 2 * actions)


@effect("games_afoot")
def _eff_games_afoot(g, p, ctx, eff):
    """Move up to 2 of your characters to the same location for free; that
    location gains Resist +2 until the start of your next turn."""
    loc = _best_location(g, p)
    if loc is None:
        return
    movers = sorted([c for c in g.my_chars(p) if c.location != loc.uid
                     and abilities.can_move_to_locations(g, c)],
                    key=lambda c: (c.location is None, g.eff_lore(c)), reverse=True)
    for c in movers[:2]:
        _move_char_to(g, c, loc)
    g.effects.append({"kind": "resist", "target": loc.uid, "amount": 2, "until": p})


@effect("voice_stealer")
def _eff_voice_stealer(g, p, ctx, eff):
    """Exert chosen opposing ready character, then you may play a song with
    cost <= that character's cost for free (Ursula - Voice Stealer).
    Heuristic: the target that unlocks your best song, else the best one."""
    songs = [c for c in g.players[p].hand if getattr(c, "is_song", False)]

    def best_song(cost):
        ok = [s for s in songs if s.cost <= cost]
        return max(ok, key=lambda s: s.cost) if ok else None
    tgt = abilities._best_opp_char(
        g, p, cond=lambda gg, c: not c.exerted,
        key=lambda c: ((best_song(c.card.cost).cost if best_song(c.card.cost) else -1),
                       g.eff_lore(c)))
    if tgt is None:
        return
    g.exert(tgt)
    s = best_song(tgt.card.cost)
    if s is not None:
        g._play_card(p, s, {}, free=True)


@effect("camilo")
def _eff_camilo(g, p, ctx, eff):
    """Camilo Madrigal MANY FORMS: at the start of your turn choose +1 Lore or
    Challenger +2 this turn. Heuristic: Challenger when it lets him banish an
    exerted opposing character and survive; otherwise Lore."""
    me = ctx.get("source")
    if me is None or me.uid not in g.chars:
        return
    s = g.eff_strength(me) + 2
    kill = any(c.exerted and c.damage + max(0, s - g.eff_resist(c)) >= g.eff_willpower(c)
               and me.damage + max(0, g.eff_strength(c) - g.eff_resist(me)) < g.eff_willpower(me)
               for c in g.opp_chars(p))
    if kill:
        g.effects.append({"kind": "challenger", "target": me.uid, "amount": 2, "until": "eot"})
    else:
        g.effects.append({"kind": "lore", "target": me.uid, "amount": 1, "until": "eot"})


@effect("feather")
def _eff_feather(g, p, ctx, eff):
    """Choose a character of yours; while this item is in play it gains
    Evasive (The Magic Feather). Heuristic: your best quester without it."""
    src = ctx.get("source")
    pool = [c for c in g.my_chars(p) if not g.has_evasive(c)] or list(g.my_chars(p))
    if src is None or not pool:
        return
    tgt = max(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
    g.effects.append({"kind": "item_keyword", "keyword": "evasive",
                      "target": tgt.uid, "amount": 0, "source_uid": src.uid,
                      "until": None})


@effect("lilo_alien")
def _eff_lilo_alien(g, p, ctx, eff):
    """Chosen Alien character gains Challenger +2 and can challenge ready
    characters this turn (Lilo - Best Explorer Ever GO GET 'EM)."""
    pool = [c for c in g.my_chars(p) if has_classification(g, c, "Alien")
            and not c.exerted]
    if not pool:
        return
    tgt = max(pool, key=lambda c: g.eff_strength(c))
    for kw, amt in (("challenger", 2), ("challenge_ready", 0)):
        g.effects.append({"kind": kw, "target": tgt.uid, "amount": amt, "until": "eot"})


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
    apply_effect(g, p, ctx, {"type": "damage_char_or_loc",
                               "amount": 3 if c in pir else 1})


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


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
from ... import abilities as A  # noqa: E402
