"""Hand-coded on_play abilities, one handler per card and stage.

abilities.on_play runs its generic code and, at each numbered stage, the
handlers registered for the card's name (see lorcana/hand/__init__.py).
A handler returns STOP where the hook used to return.
"""
from . import STOP, hand
from ..abilities import (  # noqa: F401
    LocInPlay,
    _best_opp_char,
    _bottom_from_discard,
    can_move_to_locations,
    _debuff_target,
    _endless_winter,
    _find_a_friend,
    _free_play_cost1_from_hand,
    _thorough_investigation,
    _worst_hand_card,
    has_classification,
    has_evasive,
    schema,
    has_ward,
    is_hunny,
    on_discard_leave,
    on_move,
    on_play_location_triggers,
    put_under,
)


@hand('on_play', 1, 'Mowgli - Man Cub')
def _on_play_mowgli_man_cub(g, p, card, obj, params, name, opp, opps):
    # Mowgli - Man Cub HAVE A BETTER LOOK: when played, chosen opponent
    # reveals their hand and discards a non-character card of THEIR choice.
    # Heuristic (their choice = least painful for them): cheapest non-character.
    if name == "Mowgli - Man Cub":
        nonchars = [c for c in g.players[opp].hand if not c.is_character]
        if nonchars:
            d = min(nonchars, key=lambda c: c.cost)
            g.players[opp].hand.remove(d)
            g.discard_card(opp, d)
            g.emit(f"HAVE A BETTER LOOK: P{opp} discards {d.name}")


@hand('on_play', 1, "World's Greatest Criminal Mind")
def _on_play_world_s_greatest_criminal_mind(g, p, card, obj, params, name, opp, opps):
    # World's Greatest Criminal Mind: banish chosen character with 5 or more
    # Strength.
    if name == "World's Greatest Criminal Mind":
        tgt = _best_opp_char(g, p, cond=lambda g, c: g.eff_strength(c) >= 5)
        if tgt is not None:
            g.emit(f"WORLD'S GREATEST CRIMINAL MIND banishes {tgt.card.base_name}")
            g.banish_char(tgt, cause="ability")


@hand('on_play', 1, 'Hades - Infernal Schemer')
def _on_play_hades_infernal_schemer(g, p, card, obj, params, name, opp, opps):
    # Hades - Infernal Schemer IS THERE A DOWNSIDE TO THIS?: when played, you
    # may put chosen opposing character into their player's inkwell facedown.
    # (Same mechanic as Let It Go; Ward-protected characters are unchoosable.
    # Heuristic 'may': always remove the opponent's best character.)
    if name == "Hades - Infernal Schemer":
        tgt = _best_opp_char(g, p)
        if tgt is not None:
            owner = tgt.owner
            del g.chars[tgt.uid]
            g.players[owner].ink_cards.append(tgt.card)
            g.players[owner].ink_total += 1   # enters facedown -> not ink_ready
            g.card_inked(owner)
            for u in tgt.under + tgt.boosted:
                g.players[owner].discard.append(u)
            g.emit(f"IS THERE A DOWNSIDE TO THIS? inkwells {tgt.card.name}")
            g.count("Hades IS THERE A DOWNSIDE", p)


@hand('on_play', 1, 'Mike Wazowski - Heroic Climber')
def _on_play_mike_wazowski_heroic_climber(g, p, card, obj, params, name, opp, opps):
    # Mike Wazowski - Heroic Climber FIND A FRIEND fires on play (and on quest,
    # handled in on_quest).
    if name == "Mike Wazowski - Heroic Climber":
        _find_a_friend(g)


@hand('on_play', 1, 'Lyle Tiberius Rourke - Adventurer for Hire')
def _on_play_lyle_tiberius_rourke_adventurer_for_hire(g, p, card, obj, params, name, opp, opps):
    # Lyle Tiberius Rourke EYE FOR VALUE: when played, you may draw a card,
    # then choose and discard a card.
    if name == "Lyle Tiberius Rourke - Adventurer for Hire":
        g.draw(p, 1)
        if g.players[p].hand:
            d = _worst_hand_card(g, p)
            g.players[p].hand.remove(d)
            g.discard_card(p, d)
            g.emit(f"EYE FOR VALUE: discards {d.name}")


@hand('on_play', 1, 'Chernabog - Unnatural Force')
def _on_play_chernabog_unnatural_force(g, p, card, obj, params, name, opp, opps):
    # Chernabog - Unnatural Force DARK DANCE: when played, you may shuffle
    # chosen opposing character into their deck. If you do, that player may
    # play a character from their discard for free. Heuristic: shuffle away the
    # opponent's most valuable non-Warded character; the opponent's free replay
    # takes their cheapest discard character (least value given back).
    if name == "Chernabog - Unnatural Force":
        tgt = _best_opp_char(g, p)
        if tgt is not None:
            del g.chars[tgt.uid]
            g.players[tgt.owner].discard.extend(getattr(tgt, "under", []))
            g.players[tgt.owner].discard.extend(getattr(tgt, "boosted", []))
            g.players[tgt.owner].deck.append(tgt.card)
            g.rng.shuffle(g.players[tgt.owner].deck)
            g.emit(f"DARK DANCE: shuffles {tgt.card.base_name} into P{tgt.owner}'s deck")
            # opponent MAY replay a character from discard for free
            pool = [c for c in g.players[tgt.owner].discard if c.is_character]
            if pool:
                pick = min(pool, key=lambda c: c.cost)
                g.players[tgt.owner].discard.remove(pick)
                g.emit(f"DARK DANCE: P{tgt.owner} free-plays {pick.name} from discard")
                on_discard_leave(g, tgt.owner, 1)
                g._play_card(tgt.owner, pick, {}, free=True)


@hand('on_play', 1, 'Kristoff - Icy Explorer')
def _on_play_kristoff_icy_explorer(g, p, card, obj, params, name, opp, opps):
    # Kristoff - Icy Explorer HIDDEN DEPTHS: when played, if you have a
    # character named Anna in play, you may put a card from chosen player's
    # discard on the bottom of their deck. Heuristic: target the opponent's
    # discard (deny their best rebuy).
    if name == "Kristoff - Icy Explorer":
        has_anna = any(c.card.base_name == "Anna" for c in g.my_chars(p))
        if has_anna:
            # prefer denying the opponent; fall back to own discard if empty
            if g.players[opp].discard:
                _bottom_from_discard(g, p, opp, "HIDDEN DEPTHS")
            elif g.players[p].discard:
                _bottom_from_discard(g, p, p, "HIDDEN DEPTHS")


@hand('on_play', 1, 'Aladdin - Doing His Part')
def _on_play_aladdin_doing_his_part(g, p, card, obj, params, name, opp, opps):
    # Aladdin - Doing His Part CLEAR IT OUT: when played, you may pay 1 Ink to
    # banish chosen item. "clearit" param: item uid to banish, or None.
    if name == "Aladdin - Doing His Part":
        target_uid = params.get("clearit")
        if target_uid is not None and g.players[p].ink_ready >= 1:
            it = next((x for pl in range(g.n) for x in g.items[pl]
                       if x.uid == target_uid), None)
            if it is not None:
                g.pay_ink(p, 1)
                g.banish_item(it)
                g.emit(f"CLEAR IT OUT banishes {it.card.base_name}")


@hand('on_play', 1, 'Rapunzel - Tower Defender')
def _on_play_rapunzel_tower_defender(g, p, card, obj, params, name, opp, opps):
    # Rapunzel - Tower Defender THE FATE'S DESIGN: when played, you may choose
    # and discard a card; if you do, return chosen character to hand.
    # "fate_disc": hand card name to discard; "fate_ret": character uid to bounce.
    if name == "Rapunzel - Tower Defender":
        disc_name = params.get("fate_disc")
        ret_uid = params.get("fate_ret")
        disc = next((c for c in g.players[p].hand if c.name == disc_name), None)
        ret = g.chars.get(ret_uid) if ret_uid is not None else None
        if disc is not None and ret is not None and not has_ward(g, ret):
            g.players[p].hand.remove(disc)
            g.discard_card(p, disc)
            del g.chars[ret.uid]
            g.players[ret.owner].discard.extend(getattr(ret, "under", []))
            g.players[ret.owner].discard.extend(getattr(ret, "boosted", []))
            g.players[ret.owner].hand.append(ret.card)
            g.emit(f"THE FATE'S DESIGN: discard {disc.name}, return "
                   f"{ret.card.base_name} to hand")


@hand('on_play', 1, 'Snowball Fight')
def _on_play_snowball_fight(g, p, card, obj, params, name, opp, opps):
    # Snowball Fight: each opponent discards a card; if you have an Evasive
    # character in play, gain 1 lore.
    if name == "Snowball Fight":
        for q in opps:
            if g.players[q].hand:
                d = _worst_hand_card(g, q)
                g.players[q].hand.remove(d)
                g.discard_card(q, d)
                g.emit(f"Snowball Fight: P{q} discards {d.name}")
        if any(has_evasive(g, c) for c in g.my_chars(p)):
            g.gain_lore(p, 1, "Snowball Fight (Evasive)")


@hand('on_play', 1, 'You Broke My Smolder')
def _on_play_you_broke_my_smolder(g, p, card, obj, params, name, opp, opps):
    # You Broke My Smolder: discard your hand, then draw 2 cards.
    if name == "You Broke My Smolder":
        n_disc = len(g.players[p].hand)
        g.players[p].discard.extend(g.players[p].hand)
        g.players[p].hand.clear()
        g.draw(p, 2)
        g.emit(f"You Broke My Smolder: discard {n_disc}, draw 2")


@hand('on_play', 1, 'Scrooge McDuck - S.H.U.S.H. Agent')
def _on_play_scrooge_mcduck_s_h_u_s_h_agent(g, p, card, obj, params, name, opp, opps):
    # Scrooge McDuck - S.H.U.S.H. Agent BACKUP PLAN: when played, draw a card,
    # then choose and discard a card.
    if name == "Scrooge McDuck - S.H.U.S.H. Agent":
        g.draw(p, 1)
        if g.players[p].hand:
            d = _worst_hand_card(g, p)
            g.players[p].hand.remove(d)
            g.discard_card(p, d)
            g.emit(f"BACKUP PLAN: discards {d.name}")


@hand('on_play', 1, 'Ursula - Deceiver')
def _on_play_ursula_deceiver(g, p, card, obj, params, name, opp, opps):
    # Ursula - Deceiver YOU'LL NEVER EVEN MISS IT: when played, chosen opponent
    # reveals their hand and discards a song card of your choice (if any).
    if name == "Ursula - Deceiver":
        songs = [c for c in g.players[opp].hand if c.is_song]
        if songs:
            chosen = params.get("song")
            d = next((c for c in songs if c.name == chosen), None)
            if d is None:
                # heuristic fallback: the most expensive song
                d = max(songs, key=lambda c: c.cost)
            g.players[opp].hand.remove(d)
            g.discard_card(opp, d)
            g.emit(f"YOU'LL NEVER EVEN MISS IT: P{opp} discards song {d.name}")


@hand('on_play', 1, 'Pocahontas - Guiding the Tribe')
def _on_play_pocahontas_guiding_the_tribe(g, p, card, obj, params, name, opp, opps):
    # STAY CLOSE: when you play Pocahontas - Guiding the Tribe, you may play a
    # character with cost 1 for free.
    if name == "Pocahontas - Guiding the Tribe":
        # "free1" present in params => the search made an explicit choice
        # (a card name, or None meaning decline). Absent => heuristic.
        if "free1" in params:
            _free_play_cost1_from_hand(g, p, "STAY CLOSE",
                                       chosen=params.get("free1"),
                                       allow_decline=True)
        else:
            _free_play_cost1_from_hand(g, p, "STAY CLOSE")


@hand('on_play', 1, 'Pocahontas - Peacekeeper')
def _on_play_pocahontas_peacekeeper(g, p, card, obj, params, name, opp, opps):
    # CALMING WORDS: if you used Shift to play Pocahontas - Peacekeeper and none
    # of your characters challenged this turn, characters can't challenge until
    # the start of your next turn. Lock expires at start of p's next turn
    # (until=p), which covers the opponent's intervening turn.
    if name == "Pocahontas - Peacekeeper":
        used_shift = params.get("shift") is not None
        challenged = ("challenged", p) in g.turn_flags
        if used_shift and not challenged:
            g.effects.append({"kind": "challenge_lock", "target": obj.uid if obj else -1,
                              "amount": 0, "until": p})
            g.emit("CALMING WORDS: characters can't challenge until your next turn")


@hand('on_play', 2, 'Christopher Robin - Hunny Sage')
def _on_play_christopher_robin_hunny_sage(g, p, card, obj, params, name):
    # ===== HUNNY DECK =====
    if name == "Christopher Robin - Hunny Sage":
        # MAGICAL SUMMONS: search deck for a Hunny card -> hand
        pl = g.players[p]
        pool = [c for c in pl.deck if "Hunny" in c.classifications]
        if pool:
            # heuristic: take the most expensive Hunny we can eventually cast
            tgt = max(pool, key=lambda c: (c.cost, c.is_character))
            pl.deck.remove(tgt)
            pl.hand.append(tgt)
            g.rng.shuffle(pl.deck)
            g.emit(f"MAGICAL SUMMONS fetches {tgt.name}")
        return STOP


@hand('on_play', 2, 'Rabbit - Hunny Paladin')
def _on_play_rabbit_hunny_paladin(g, p, card, obj, params, name):
    if name == "Rabbit - Hunny Paladin":
        # HUNNY AURA: chosen Hunny character gets +1 lore this turn
        mine = [c for c in g.my_chars(p)
                if is_hunny(g, c) and (obj is None or c.uid != obj.uid)]
        if mine:
            tgt = max(mine, key=lambda c: (not c.exerted, g.eff_lore(c)))
            g.effects.append({"kind": "lore", "target": tgt.uid,
                              "amount": 1, "until": "eot"})
            g.emit(f"HUNNY AURA: {tgt.card.base_name} +1 lore")
        return STOP


@hand('on_play', 2, 'Isis Vanderchill - Ice Queen of St. Canard', 'Elsa - The Fifth Spirit')
def _on_play_isis_vanderchill_ice_queen_of_st_canard(g, p, card, obj, params, name):
    if name in ("Isis Vanderchill - Ice Queen of St. Canard", "Elsa - The Fifth Spirit"):
        # CHILL OUT: exert chosen opposing character
        tgt = _best_opp_char(g, p, cond=lambda g, c: not c.exerted)
        if tgt:
            g.exert(tgt)
            g.emit(f"CHILL OUT exerts {tgt.card.base_name}")
        return STOP


@hand('on_play', 2, 'Demona - Scourge of the Wyvern Clan')
def _on_play_demona_scourge_of_the_wyvern_clan(g, p, card, obj, params, name):
    if name == "Demona - Scourge of the Wyvern Clan":
        # AD SAXUM COMMUTATE: exert all opposing characters, then each player
        # with fewer than 3 cards in hand draws until they have 3.
        for c in list(g.opp_chars(p)):
            g.exert(c)
        g.emit("AD SAXUM COMMUTATE exerts all opposing characters")
        for q in g.seat_order(p):
            need = 3 - len(g.players[q].hand)
            if need > 0:
                g.draw(q, need)
        return STOP


@hand('on_play', 2, 'Let It Go')
def _on_play_let_it_go(g, p, card, obj, params, name):
    if name == "Let It Go":
        # Put chosen character into their player's inkwell facedown & exerted.
        tgt = _best_opp_char(g, p)
        if tgt:
            owner = tgt.owner
            del g.chars[tgt.uid]
            g.players[owner].ink_cards.append(tgt.card)
            g.players[owner].ink_total += 1   # enters exerted -> not ink_ready
            g.card_inked(owner)
            for u in tgt.under + tgt.boosted:
                g.players[owner].discard.append(u)
            g.emit(f"LET IT GO inkwells {tgt.card.name}")
        return STOP


@hand('on_play', 3, 'Performance Review')
def _on_play_performance_review(g, p, card, obj, params, name, opp):
    if name == "Performance Review":
        pool = [c for c in g.my_chars(p) if not c.exerted
                and (obj is None or c.uid != obj.uid)]
        if pool:
            tgt = max(pool, key=lambda c: (not g.is_dry(c), g.eff_lore(c)))
            ncards = g.eff_lore(tgt)
            tgt.exerted = True
            g.draw(p, ncards)
            g.emit(f"PERFORMANCE REVIEW exerts {tgt.card.base_name}, draws {ncards}")
        return STOP


@hand('on_play', 3, 'Distract')
def _on_play_distract(g, p, card, obj, params, name, opp):
    if name == "Distract":
        tgt = _debuff_target(g, p)
        if tgt:
            g.effects.append({"kind": "str", "target": tgt.uid,
                              "amount": -2, "until": "eot"})
            g.emit(f"DISTRACT: {tgt.card.base_name} -2 strength")
        g.draw(p, 1)
        return STOP


@hand('on_play', 3, 'Come Out and Fight!')
def _on_play_come_out_and_fight(g, p, card, obj, params, name, opp):
    if name == "Come Out and Fight!":
        best, n_under = None, 0
        for c in g.opp_chars(p):
            k = len(c.boosted) + len(c.under)
            if k > n_under:
                best, n_under = ("char", c), k
        for it in g.opp_items(p):
            if len(it.under) > n_under:
                best, n_under = ("item", it), len(it.under)
        for l in g.opp_locs(p):
            if len(l.under) > n_under:
                best, n_under = ("loc", l), len(l.under)
        if best is not None:
            kind, o = best
            owner = o.owner
            cards = (o.boosted + o.under) if kind == "char" else o.under
            g.rng.shuffle(cards)
            for c in cards:
                g.players[owner].deck.insert(0, c)
            if kind == "char":
                o.boosted, o.under = [], []
            else:
                o.under = []
            nm = o.card.base_name if kind == "char" else o.card.name
            g.emit(f"COME OUT AND FIGHT! bottoms {len(cards)} card(s) from {nm}")
        g.draw(p, 1)
        return STOP


@hand('on_play', 3, 'Hades - Looking for a Deal')
def _on_play_hades_looking_for_a_deal(g, p, card, obj, params, name, opp):
    # ===== AMBER/AMETHYST =====
    if name == "Hades - Looking for a Deal":
        # WHAT D'YA SAY?: choose an opposing character; draw 2 unless its
        # player bottoms it. Opponent keeps valuable characters (we draw).
        pool = g.opp_chars(p)
        if pool:
            tgt = max(pool, key=lambda c: (g.eff_lore(c), c.card.cost))
            opp = tgt.owner
            keeps = tgt.card.cost >= 4 or g.eff_lore(tgt) >= 2
            if keeps:
                g.draw(p, 2)
                g.emit(f"WHAT D'YA SAY?: P{opp} keeps {tgt.card.base_name}; draw 2")
            else:
                del g.chars[tgt.uid]
                g.players[opp].deck.insert(0, tgt.card)
                g.players[opp].discard.extend(tgt.under)
                g.players[opp].discard.extend(tgt.boosted)
                g.emit(f"WHAT D'YA SAY?: {tgt.card.base_name} goes to the bottom")
        return STOP


@hand('on_play', 3, 'Ohana Means Family')
def _on_play_ohana_means_family(g, p, card, obj, params, name, opp):
    if name == "Ohana Means Family":
        mine = [c for c in g.my_chars(p) if c.damage > 0]
        if mine:
            tgt = max(mine, key=lambda c: c.damage)
            # through Game.remove_damage so "whenever you remove damage"
            # watchers (Mirabel, The Madrigal Family) fire
            healed = g.remove_damage(tgt, tgt.damage)
            g.draw(p, healed)
            g.emit(f"OHANA MEANS FAMILY heals {healed}, draws {healed}")
        return STOP


@hand('on_play', 3, "Darkwing's Chair Set")
def _on_play_darkwing_s_chair_set(g, p, card, obj, params, name, opp):
    # ===== DETECTIVES =====
    if name == "Darkwing's Chair Set":
        # SECRET ENTRANCE: top card of deck -> inkwell facedown & exerted
        pl = g.players[p]
        if pl.deck:
            pl.ink_cards.append(pl.deck.pop())
            pl.ink_total += 1
            g.card_inked(p)
            g.emit("SECRET ENTRANCE inks the top card")
        return STOP


@hand('on_play', 3, 'Judy Hopps - On the Case')
def _on_play_judy_hopps_on_the_case(g, p, card, obj, params, name, opp):
    if name == "Judy Hopps - On the Case":
        # HIDDEN CLUES: with another Detective, put chosen item into its
        # player's inkwell facedown and exerted.
        others = [c for c in g.my_chars(p)
                  if has_classification(g, c, "Detective")
                  and (obj is None or c.uid != obj.uid)]
        if others and g.opp_items(p):
            it = max(g.opp_items(p), key=lambda i: i.card.cost)
            opp = it.owner
            g.items[opp].remove(it)
            g.players[opp].ink_cards.append(it.card)
            g.players[opp].ink_total += 1
            g.card_inked(opp)
            g.emit(f"HIDDEN CLUES inks {it.card.name}")
        return STOP


@hand('on_play', 3, 'Judy Hopps - Uncovering Clues')
def _on_play_judy_hopps_uncovering_clues(g, p, card, obj, params, name, opp):
    if name == "Judy Hopps - Uncovering Clues":
        _thorough_investigation(g, p)
        return STOP


@hand('on_play', 3, 'One Last Hope')
def _on_play_one_last_hope(g, p, card, obj, params, name, opp):
    if name == "One Last Hope":
        mine = list(g.my_chars(p))
        if mine:
            tgt = max(mine, key=lambda c: (has_classification(g, c, "Hero"),
                                           g.eff_strength(c)))
            g.effects.append({"kind": "resist", "target": tgt.uid,
                              "amount": 2, "until": p})
            if has_classification(g, tgt, "Hero"):
                g.effects.append({"kind": "challenge_ready", "target": tgt.uid,
                                  "amount": 0, "until": "eot"})
            g.emit(f"ONE LAST HOPE: {tgt.card.base_name} Resist +2")
        return STOP


@hand('on_play', 3, 'The Terror That Flaps in the Night')
def _on_play_the_terror_that_flaps_in_the_night(g, p, card, obj, params, name, opp):
    if name == "The Terror That Flaps in the Night":
        dmg = 3 if any(c.card.base_name == "Darkwing Duck"
                       for c in g.my_chars(p)) else 2
        tgt = _best_opp_char(g, p)
        if tgt:
            g.emit(f"THE TERROR THAT FLAPS deals {dmg}")
            g.deal_damage(tgt, dmg)
        return STOP


@hand('on_play', 4, 'Bobby Zimuruski - Spray Cheese Kid')
def _on_play_bobby_zimuruski_spray_cheese_kid(g, p, card, obj, params, name, opp, opps):
    # ===== EMERALD/STEEL PING =====
    if name == "Bobby Zimuruski - Spray Cheese Kid":
        # SO CHEESY: draw a card, then choose and discard a card
        g.draw(p, 1)
        if g.players[p].hand:
            d = _worst_hand_card(g, p)
            g.players[p].hand.remove(d)
            g.discard_card(p, d)
            g.emit(f"SO CHEESY discards {d.name}")
            g.count("Bobby: SO CHEESY", p)
        return STOP


@hand('on_play', 4, 'Dinky - Has the Brains')
def _on_play_dinky_has_the_brains(g, p, card, obj, params, name, opp, opps):
    if name == "Dinky - Has the Brains":
        # GET HIM!: each opponent chooses one of their characters and deals 1
        # damage to them. The opponent chooses -- pick their least-bad option.
        for q in opps:
            pool = g.my_chars(q)
            if pool:
                # opponent picks the character that best survives 1 damage
                victim = max(pool, key=lambda c: g.eff_willpower(c) - c.damage)
                g.emit(f"GET HIM!: P{q} damages {victim.card.base_name}")
                g.count("Dinky: GET HIM!", p)
                # their own character, their choice: not your ability's damage
                g.deal_damage(victim, 1, source_player=q)
        return STOP


@hand('on_play', 4, 'Tinker Bell - Giant Fairy')
def _on_play_tinker_bell_giant_fairy(g, p, card, obj, params, name, opp, opps):
    if name == "Tinker Bell - Giant Fairy":
        # ROCK THE BOAT: deal 1 damage to each opposing character
        for c in list(g.opp_chars(p)):
            g.deal_damage(c, 1)
        g.emit("ROCK THE BOAT deals 1 to each opposing character")
        return STOP


@hand('on_play', 4, 'Chomp!', 'Stampede')
def _on_play_chomp(g, p, card, obj, params, name, opp, opps):
    if name in ("Chomp!", "Stampede"):
        tgt = _best_opp_char(g, p, cond=lambda g, c: c.damage > 0)
        if tgt:
            g.emit(f"CHOMP! deals 2 to {tgt.card.base_name}")
            g.deal_damage(tgt, 2)
        return STOP


@hand('on_play', 4, "Look What You've Done")
def _on_play_look_what_you_ve_done(g, p, card, obj, params, name, opp, opps):
    if name == "Look What You've Done":
        tgt = _best_opp_char(g, p)
        if tgt:
            g.deal_damage(tgt, 2)
        return STOP


@hand('on_play', 4, 'Malicious, Mean, and Scary')
def _on_play_malicious_mean_and_scary(g, p, card, obj, params, name, opp, opps):
    if name == "Malicious, Mean, and Scary":
        for c in list(g.opp_chars(p)):
            c.damage += 1
            g.emit(f"MALICIOUS, MEAN, AND SCARY: 1 damage on {c.card.base_name}")
            g.check_banish(c)
        return STOP


@hand('on_play', 4, 'Windstorm')
def _on_play_windstorm(g, p, card, obj, params, name, opp, opps):
    if name == "Windstorm":
        # "Deal 1 damage to each opposing character and location. Then, deal
        # 2 damage to each opposing character with Evasive and each opposing
        # location with Evasive." Two separate hits (Resist applies to each),
        # and the second only finds what survived the first.
        for c in list(g.opp_chars(p)):
            g.deal_damage(c, 1)
        for l in list(g.opp_locs(p)):
            g.damage_loc(l, 1)
        # Both sets are fixed before the 2 damage lands: banishing an Evasive
        # character must not cost Game Preserve its Evasive mid-step.
        ev_chars = [c for c in g.opp_chars(p) if has_evasive(g, c)]
        ev_locs = [l for l in g.opp_locs(p)
                   if schema.static_location_keyword(g, l, "evasive")]
        for c in ev_chars:
            if c.uid in g.chars:
                g.deal_damage(c, 2)
        for l in ev_locs:
            if l.uid in g.locs:
                g.damage_loc(l, 2)
        g.emit("WINDSTORM sweeps the opposing board")
        return STOP


@hand('on_play', 4, 'Peter Pan - Playful Prankster')
def _on_play_peter_pan_playful_prankster(g, p, card, obj, params, name, opp, opps):
    # ===== TINK/PAN, LILO/STITCH, MICKEY/MINNIE, RUBY/STEEL SONGS =====
    if name == "Peter Pan - Playful Prankster":
        # STAY RIGHT THERE: chosen opposing character can't ready next turn
        tgt = _best_opp_char(g, p)
        if tgt:
            g.effects.append({"kind": "no_ready", "target": tgt.uid,
                              "amount": 0, "until": None})
            g.emit(f"STAY RIGHT THERE: {tgt.card.base_name} can't ready")
        return STOP


@hand('on_play', 4, 'Violet Parr - Learning New Powers')
def _on_play_violet_parr_learning_new_powers(g, p, card, obj, params, name, opp, opps):
    if name == "Violet Parr - Learning New Powers":
        # DEFLECT: move 1 damage from chosen character to chosen opposing char
        mine = [c for c in g.my_chars(p) if c.damage > 0]
        tgt = _best_opp_char(g, p)
        if mine and tgt:
            src = max(mine, key=lambda c: c.damage)
            g.move_damage(src, tgt, 1)
            g.emit("DEFLECT")
        return STOP


@hand('on_play', 4, 'Sisu - Daring Visitor')
def _on_play_sisu_daring_visitor(g, p, card, obj, params, name, opp, opps):
    if name == "Sisu - Daring Visitor":
        tgt = _best_opp_char(g, p, cond=lambda g, c: g.eff_strength(c) <= 1)
        if tgt:
            g.emit(f"BRING ON THE HEAT! banishes {tgt.card.base_name}")
            g.banish_char(tgt)
        return STOP


@hand('on_play', 4, 'Meilin Lee - Losing Control')
def _on_play_meilin_lee_losing_control(g, p, card, obj, params, name, opp, opps):
    if name == "Meilin Lee - Losing Control":
        # RED PANDA POWER: look at top 4, reveal a Red Panda or song -> hand
        pl = g.players[p]
        top = [pl.deck.pop() for _ in range(min(4, len(pl.deck)))]
        pick = next((c for c in top
                     if "Red Panda" in c.classifications or c.is_song), None)
        if pick:
            top.remove(pick)
            pl.hand.append(pick)
            g.emit(f"RED PANDA POWER takes {pick.name}")
        for c in top:
            pl.deck.insert(0, c)
        return STOP


@hand('on_play', 4, 'Merlin - Envisioning the Future')
def _on_play_merlin_envisioning_the_future(g, p, card, obj, params, name, opp, opps):
    if name == "Merlin - Envisioning the Future":
        # MINOR TRICKERY: draw a card from the BOTTOM of your deck
        pl = g.players[p]
        if pl.deck:
            pl.hand.append(pl.deck.pop(0))
            g.emit("MINOR TRICKERY draws from the bottom")
        return STOP


@hand('on_play', 4, 'Mickey Mouse - Detective', 'Donald Duck - Focused Flatfoot')
def _on_play_mickey_mouse_detective(g, p, card, obj, params, name, opp, opps):
    if name in ("Mickey Mouse - Detective", "Donald Duck - Focused Flatfoot"):
        # GET A CLUE: top card of deck -> inkwell facedown & exerted
        pl = g.players[p]
        if pl.deck:
            pl.ink_cards.append(pl.deck.pop())
            pl.ink_total += 1   # exerted -> not ink_ready
            g.card_inked(p)
            g.emit("GET A CLUE inks the top card")
        return STOP


@hand('on_play', 4, 'Milo Thatch - Getting His Hands Dirty')
def _on_play_milo_thatch_getting_his_hands_dirty(g, p, card, obj, params, name, opp, opps):
    if name == "Milo Thatch - Getting His Hands Dirty":
        # SCHOLAR'S GAMBIT: discard a card -> return chosen char to hand
        pl = g.players[p]
        tgt = _best_opp_char(g, p)
        if pl.hand and tgt:
            d = _worst_hand_card(g, p)
            pl.hand.remove(d)
            g.discard_card(p, d)
            owner = tgt.owner
            del g.chars[tgt.uid]
            g.players[owner].hand.append(tgt.card)
            g.players[owner].discard.extend(tgt.under)
            g.players[owner].discard.extend(tgt.boosted)
            g.emit(f"SCHOLAR'S GAMBIT returns {tgt.card.base_name} to hand")
        return STOP


@hand('on_play', 4, 'Scrooge McDuck - Reformed Ebenezer')
def _on_play_scrooge_mcduck_reformed_ebenezer(g, p, card, obj, params, name, opp, opps):
    if name == "Scrooge McDuck - Reformed Ebenezer":
        # SPREADING JOY: put a card under each OTHER character of yours; if you
        # do, those characters gain Ward until the start of your next turn.
        for c in g.my_chars(p):
            if obj is not None and c.uid == obj.uid:
                continue
            if put_under(g, c, 1):
                g.effects.append({"kind": "ward", "target": c.uid,
                                  "amount": 0, "until": p})
        g.emit("SPREADING JOY grants Ward")
        return STOP


@hand('on_play', 4, 'Tigger - Bouncing All the Way')
def _on_play_tigger_bouncing_all_the_way(g, p, card, obj, params, name, opp, opps):
    if name == "Tigger - Bouncing All the Way":
        tgt = _best_opp_char(g, p, cond=lambda g, c: c.card.cost <= 3)
        if tgt:
            owner = tgt.owner
            del g.chars[tgt.uid]
            g.players[owner].hand.append(tgt.card)
            g.emit(f"bounces {tgt.card.base_name} to hand")
        return STOP


@hand('on_play', 4, 'Strength of a Raging Fire')
def _on_play_strength_of_a_raging_fire(g, p, card, obj, params, name, opp, opps):
    # ---- Songs / actions ----
    if name == "Strength of a Raging Fire":
        tgt = _best_opp_char(g, p)
        if tgt:
            g.deal_damage(tgt, len(g.my_chars(p)))
        return STOP


@hand('on_play', 4, 'He Hurled His Thunderbolt')
def _on_play_he_hurled_his_thunderbolt(g, p, card, obj, params, name, opp, opps):
    if name == "He Hurled His Thunderbolt":
        tgt = _best_opp_char(g, p)
        if tgt:
            g.deal_damage(tgt, 4)
        for c in g.my_chars(p):
            if "Deity" in c.card.classifications:
                g.effects.append({"kind": "challenger", "target": c.uid,
                                  "amount": 2, "until": "eot"})
        return STOP


@hand('on_play', 4, 'Grab Your Bow')
def _on_play_grab_your_bow(g, p, card, obj, params, name, opp, opps):
    if name == "Grab Your Bow":
        for _ in range(2):
            tgt = _best_opp_char(g, p, cond=lambda g, c: g.eff_strength(c) <= 2)
            if not tgt:
                break
            g.banish_char(tgt)
        return STOP


@hand('on_play', 4, 'Red Moon Ritual')
def _on_play_red_moon_ritual(g, p, card, obj, params, name, opp, opps):
    if name == "Red Moon Ritual":
        tgt = _best_opp_char(g, p)
        if tgt:
            g.banish_char(tgt)
        return STOP


@hand('on_play', 4, 'The Mob Song')
def _on_play_the_mob_song(g, p, card, obj, params, name, opp, opps):
    if name == "The Mob Song":
        for _ in range(3):
            tgt = _best_opp_char(g, p)
            if not tgt:
                break
            g.deal_damage(tgt, 3)
        return STOP


@hand('on_play', 4, "A Pirate's Life")
def _on_play_a_pirate_s_life(g, p, card, obj, params, name, opp, opps):
    if name == "A Pirate's Life":
        for q in opps:
            amt = min(2, g.players[q].lore)
            if amt:
                g.players[q].lore -= amt
                g.emit(f"A PIRATE'S LIFE: P{q} loses {amt} lore")
        g.gain_lore(p, 2, "A Pirate's Life")
        return STOP


@hand('on_play', 4, 'Like A Bird In the Sky')
def _on_play_like_a_bird_in_the_sky(g, p, card, obj, params, name, opp, opps):
    if name == "Like A Bird In the Sky":
        mine = [c for c in g.my_chars(p)]
        if mine:
            tgt = max(mine, key=lambda c: g.eff_lore(c))
            g.effects.append({"kind": "lore", "target": tgt.uid,
                              "amount": 1, "until": p})
            g.effects.append({"kind": "evasive", "target": tgt.uid,
                              "amount": 0, "until": p})
            g.emit(f"LIKE A BIRD: {tgt.card.base_name} +1 lore & Evasive")
        return STOP


@hand('on_play', 4, "We'll Save Our Village")
def _on_play_we_ll_save_our_village(g, p, card, obj, params, name, opp, opps):
    if name == "We'll Save Our Village":
        for c in g.my_chars(p):
            g.effects.append({"kind": "resist", "target": c.uid,
                              "amount": 1, "until": p})
        for l in g.my_locs(p):
            g.effects.append({"kind": "resist", "target": l.uid,
                              "amount": 1, "until": p})
        g.emit("WE'LL SAVE OUR VILLAGE: Resist +1")
        return STOP


@hand('on_play', 4, 'Marching Off to Battle')
def _on_play_marching_off_to_battle(g, p, card, obj, params, name, opp, opps):
    if name == "Marching Off to Battle":
        if ("banished_this_turn",) in g.turn_flags:
            g.draw(p, 2)
        return STOP


@hand('on_play', 4, 'Akood et Emuti')
def _on_play_akood_et_emuti(g, p, card, obj, params, name, opp, opps):
    if name == "Akood et Emuti":
        g.discounts.append({"owner": p, "amount": 2, "filt": "character"})
        g.draw(p, 1)
        return STOP


@hand('on_play', 4, 'Be King Undisputed')
def _on_play_be_king_undisputed(g, p, card, obj, params, name, opp, opps):
    if name == "Be King Undisputed":
        # Each opponent chooses and banishes one of their characters.
        for q in opps:
            pool = g.my_chars(q)
            if pool:
                victim = min(pool, key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
                g.emit(f"BE KING UNDISPUTED: P{q} banishes {victim.card.base_name}")
                g.banish_char(victim)
        return STOP


@hand('on_play', 4, 'Put That Thing Back')
def _on_play_put_that_thing_back(g, p, card, obj, params, name, opp, opps):
    if name == "Put That Thing Back":
        tgt = _best_opp_char(g, p)
        if tgt:
            owner = tgt.owner
            del g.chars[tgt.uid]
            g.players[owner].hand.append(tgt.card)
            g.players[owner].discard.extend(tgt.under)
            g.players[owner].discard.extend(tgt.boosted)
            g.emit(f"PUT THAT THING BACK returns {tgt.card.base_name}")
        return STOP


@hand('on_play', 4, 'Mother Knows Best')
def _on_play_mother_knows_best(g, p, card, obj, params, name, opp, opps):
    if name == "Mother Knows Best":
        tgt = _best_opp_char(g, p)
        if tgt:
            owner = tgt.owner
            del g.chars[tgt.uid]
            g.players[owner].hand.append(tgt.card)
            g.emit(f"MOTHER KNOWS BEST returns {tgt.card.base_name}")
        return STOP


@hand('on_play', 4, 'Look at This Family')
def _on_play_look_at_this_family(g, p, card, obj, params, name, opp, opps):
    if name == "Look at This Family":
        pl = g.players[p]
        top = [pl.deck.pop() for _ in range(min(5, len(pl.deck)))]
        chars = sorted([c for c in top if c.is_character], key=lambda c: -c.cost)[:2]
        for c in chars:
            top.remove(c)
            pl.hand.append(c)
        if chars:
            g.emit(f"LOOK AT THIS FAMILY takes {[c.name for c in chars]}")
        for c in top:
            pl.deck.insert(0, c)
        return STOP


@hand('on_play', 4, 'Develop Your Brain')
def _on_play_develop_your_brain(g, p, card, obj, params, name, opp, opps):
    if name == "Develop Your Brain":
        pl = g.players[p]
        top = [pl.deck.pop() for _ in range(min(2, len(pl.deck)))]
        if top:
            pick = max(top, key=lambda c: c.cost)
            top.remove(pick)
            pl.hand.append(pick)
            for c in top:
                pl.deck.insert(0, c)
            g.emit(f"DEVELOP YOUR BRAIN takes {pick.name}")
        return STOP


@hand('on_play', 4, 'Education or Elimination')
def _on_play_education_or_elimination(g, p, card, obj, params, name, opp, opps):
    if name == "Education or Elimination":
        # Mode 2 (banish chosen damaged character) if available, else mode 1.
        tgt = _best_opp_char(g, p, cond=lambda g, c: c.damage > 0)
        if tgt:
            g.emit(f"EDUCATION OR ELIMINATION banishes {tgt.card.base_name}")
            g.banish_char(tgt)
            return STOP
        g.draw(p, 1)
        mine = [c for c in g.my_chars(p)]
        if mine:
            m = max(mine, key=lambda c: g.eff_lore(c))
            g.effects.append({"kind": "lore", "target": m.uid, "amount": 1, "until": p})
            g.effects.append({"kind": "evasive", "target": m.uid, "amount": 0, "until": p})
        return STOP


@hand('on_play', 4, 'Maleficent - Monstrous Dragon')
def _on_play_maleficent_monstrous_dragon(g, p, card, obj, params, name, opp, opps):
    # ===== AMBER/RUBY BOOST DECK =====
    if name == "Maleficent - Monstrous Dragon":
        # DRAGON FIRE: banish chosen character
        tgt = _best_opp_char(g, p)
        if tgt:
            g.emit(f"DRAGON FIRE banishes {tgt.card.base_name}")
            g.banish_char(tgt)
        return STOP


@hand('on_play', 4, 'Gaston - Superior Archer')
def _on_play_gaston_superior_archer(g, p, card, obj, params, name, opp, opps):
    if name == "Gaston - Superior Archer":
        # WATCH THIS!: banish chosen character with 5 strength or more
        tgt = _best_opp_char(g, p, cond=lambda g, c: g.eff_strength(c) >= 5)
        if tgt:
            g.emit(f"WATCH THIS! banishes {tgt.card.base_name}")
            g.banish_char(tgt)
        return STOP


@hand('on_play', 4, 'Red Alert')
def _on_play_red_alert(g, p, card, obj, params, name, opp, opps):
    if name == "Red Alert":
        # Banish chosen character with 3 strength or less. If you have a
        # Monster character in play, chosen opponent loses 1 lore.
        tgt = _best_opp_char(g, p, cond=lambda g, c: g.eff_strength(c) <= 3)
        if tgt:
            g.emit(f"RED ALERT banishes {tgt.card.base_name}")
            g.banish_char(tgt)
        if any("Monster" in c.card.classifications for c in g.my_chars(p)):
            amt = min(1, g.players[opp].lore)
            if amt:
                g.players[opp].lore -= amt
                g.emit("RED ALERT: opponent loses 1 lore")
        return STOP


@hand('on_play', 4, 'Raging Storm', 'Be Prepared')
def _on_play_raging_storm(g, p, card, obj, params, name, opp, opps):
    if name in ("Raging Storm", "Be Prepared"):
        for c in [c for q in g.seat_order(p) for c in g.my_chars(q)]:
            g.banish_char(c)
        g.emit("RAGING STORM banishes all characters")
        return STOP


@hand('on_play', 4, 'The Horseman Strikes!')
def _on_play_the_horseman_strikes(g, p, card, obj, params, name, opp, opps):
    if name == "The Horseman Strikes!":
        g.draw(p, 1)
        tgt = _best_opp_char(g, p, cond=lambda g, c: has_evasive(g, c))
        if tgt:
            g.emit(f"THE HORSEMAN STRIKES! banishes {tgt.card.base_name}")
            g.banish_char(tgt)
        return STOP


@hand('on_play', 4, "Della's Moon Lullaby")
def _on_play_della_s_moon_lullaby(g, p, card, obj, params, name, opp, opps):
    if name == "Della's Moon Lullaby":
        tgt = _debuff_target(g, p)
        if tgt:
            g.effects.append({"kind": "str", "target": tgt.uid,
                              "amount": -2, "until": p})
            g.emit(f"DELLA'S MOON LULLABY: {tgt.card.base_name} -2 str")
        g.draw(p, 1)
        return STOP


@hand('on_play', 4, 'Besties, Assemble!')
def _on_play_besties_assemble(g, p, card, obj, params, name, opp, opps):
    if name == "Besties, Assemble!":
        pl = g.players[p]
        top = [pl.deck.pop() for _ in range(min(4, len(pl.deck)))]
        chars = [c for c in top if c.is_character]
        if chars:
            pick = max(chars, key=lambda c: c.cost)
            top.remove(pick)
            pl.hand.append(pick)
            g.emit(f"BESTIES, ASSEMBLE! takes {pick.name}")
        for c in top:
            pl.deck.insert(0, c)
        return STOP


@hand('on_play', 4, 'Sulley - The New Boss')
def _on_play_sulley_the_new_boss(g, p, card, obj, params, name, opp, opps):
    if name == "Sulley - The New Boss":
        # REHIRE: return a character card from discard to hand
        pool = [c for c in g.players[p].discard if c.is_character]
        if pool:
            tgt = max(pool, key=lambda c: c.cost)
            g.players[p].discard.remove(tgt)
            g.players[p].hand.append(tgt)
            g.emit(f"REHIRE returns {tgt.name} to hand")
        return STOP


@hand('on_play', 4, 'Lenny - Toy Binoculars')
def _on_play_lenny_toy_binoculars(g, p, card, obj, params, name, opp, opps):
    # (Aurora is quest-triggered only; Elsa - Concerned Sister's THIS WAY
    # migrated to abilities_manual.json -- schema.dispatch_play handles it.)

    if name == "Lenny - Toy Binoculars":
        acts = [c for c in g.players[opp].hand if c.is_action]
        if acts:
            tgt = max(acts, key=lambda c: c.cost)
            g.players[opp].hand.remove(tgt)
            g.discard_card(opp, tgt)
            g.emit(f"Lenny discards {tgt.name} from P{opp}'s hand")


@hand('on_play', 4, 'Elsa - Ice Artisan')
def _on_play_elsa_ice_artisan(g, p, card, obj, params, name, opp, opps):
    if name == "Elsa - Ice Artisan":
        _endless_winter(g, p)


@hand('on_play', 4, 'The Queen - Devious Disguise')
def _on_play_the_queen_devious_disguise(g, p, card, obj, params, name, opp, opps):
    if name == "The Queen - Devious Disguise":
        if params.get("scheme"):
            g.draw(p, 1)
            g.gain_lore(opp, 2, "EVIL SCHEME")


@hand('on_play', 4, 'Woody - Helping a Friend')
def _on_play_woody_helping_a_friend(g, p, card, obj, params, name, opp, opps):
    if name == "Woody - Helping a Friend":
        both = any(c.card.is_toy and c.uid != (obj.uid if obj else None)
                   for c in g.my_chars(p))
        ret = params.get("ret")
        free = params.get("free")
        if not both:
            # only one option may be used; params generator enforces this
            pass
        if ret:
            for c in g.players[p].discard:
                if c.name == ret and c.is_character and c.cost <= 2:
                    g.players[p].discard.remove(c)
                    g.players[p].hand.append(c)
                    g.emit(f"HANG ON! returns {c.name} to hand")
                    break
        if free:
            for c in list(g.players[p].hand):
                if c.name == free and c.is_character and c.cost <= 2:
                    g._play_card(p, c, {}, free=True)
                    break


@hand('on_play', 4, 'Woody & Buzz Lightyear - Best Buddies')
def _on_play_woody_buzz_lightyear_best_buddies(g, p, card, obj, params, name, opp, opps):
    if name == "Woody & Buzz Lightyear - Best Buddies":
        diff = max(len(g.players[q].hand) for q in opps) - len(g.players[p].hand)
        if diff > 0:
            g.draw(p, diff)


@hand('on_play', 4, "You've Got a Friend in Me")
def _on_play_you_ve_got_a_friend_in_me(g, p, card, obj, params, name, opp, opps):
    if name == "You've Got a Friend in Me":
        pl = g.players[p]
        top = [pl.deck.pop() for _ in range(min(4, len(pl.deck)))]
        toys = sorted([c for c in top if c.is_character and c.is_toy],
                      key=lambda c: -c.cost)[:2]
        for c in toys:
            top.remove(c)
            pl.hand.append(c)
        g.emit(f"YGaFiM takes {[c.name for c in toys]}")
        for c in top:
            pl.deck.insert(0, c)


@hand('on_play', 4, 'Under the Sea')
def _on_play_under_the_sea(g, p, card, obj, params, name, opp, opps):
    if name == "Under the Sea":
        for ch in list(g.opp_chars(p)):
            if g.eff_strength(ch) <= 2:
                del g.chars[ch.uid]
                g.players[ch.owner].deck.insert(0, ch.card)
                for u in ch.under:
                    g.players[ch.owner].deck.insert(0, u)
                g.emit(f"Under the Sea bottoms {ch.card.name}")


@hand('on_play', 4, 'Get to Safety!')
def _on_play_get_to_safety(g, p, card, obj, params, name, opp, opps):
    if name == "Get to Safety!":
        loc_name = params.get("loc")
        if loc_name:
            for c in g.players[p].discard:
                if c.name == loc_name and c.is_location and c.cost <= 3:
                    g.players[p].discard.remove(c)
                    l = LocInPlay(g.next_uid(), c, p)
                    g.locs[l.uid] = l
                    g.emit(f"Get to Safety! plays {c.name} from discard")
                    g.turn_flags.add(("played_loc", p))
                    on_play_location_triggers(g, p, l)
                    break
        if any(l.card.base_name == "Sleepy Hollow" for l in g.my_locs(p)):
            g.draw(p, 1)


@hand('on_play', 4, 'Winterspell')
def _on_play_winterspell(g, p, card, obj, params, name, opp, opps):
    if name == "Winterspell":
        lid = params.get("loc_id")
        if lid in g.locs:
            g.effects.append({"kind": "no_challenge", "target": lid,
                              "amount": 0, "until": p})
            g.emit(f"Winterspell protects {g.locs[lid].card.base_name}")
        g.draw(p, 1)


@hand('on_play', 4, 'Touch the Sky')
def _on_play_touch_the_sky(g, p, card, obj, params, name, opp, opps):
    if name == "Touch the Sky":
        cid, lid = params.get("char"), params.get("loc")
        if cid in g.chars and lid in g.locs \
                and can_move_to_locations(g, g.chars[cid]):
            ch, loc = g.chars[cid], g.locs[lid]
            ch.location = loc.uid
            g.emit(f"Touch the Sky moves {ch.card.base_name} to {loc.card.base_name}")
            on_move(g, ch, loc)
            g.draw(p, g.loc_lore(loc))


@hand('on_play', 4, 'The Cold Never Bothered Me')
def _on_play_the_cold_never_bothered_me(g, p, card, obj, params, name, opp, opps):
    if name == "The Cold Never Bothered Me":
        pl = g.players[p]
        top = [pl.deck.pop() for _ in range(min(4, len(pl.deck)))]
        locs = sorted([c for c in top if c.is_location], key=lambda c: -c.lore)
        if locs:
            top.remove(locs[0])
            pl.hand.append(locs[0])
            g.emit(f"TCNBM takes {locs[0].name}")
        pl.discard.extend(top)
        g.discounts.append({"owner": p, "amount": 3, "filt": "location"})


@hand('on_play', 4, "Gantu - Hamsterviel's Accomplice")
def _on_play_gantu_hamsterviel_s_accomplice(g, p, card, obj, params, name, opp, opps):
    if name == "Gantu - Hamsterviel's Accomplice":
        # EASY TARGET: choose and discard a card (mandatory once played)
        disc_name = params.get("discard")
        pl = g.players[p]
        target = None
        if disc_name:
            target = next((c for c in pl.hand if c.name == disc_name), None)
        if target is None and pl.hand:
            target = _worst_hand_card(g, p)
        if target:
            pl.hand.remove(target)
            g.discard_card(p, target)
            g.emit(f"EASY TARGET discards {target.name}")
