"""Hand-coded on_quest abilities, one handler per card and stage.

abilities.on_quest runs its generic code and, at each numbered stage, the
handlers registered for the card's name (see lorcana/hand/__init__.py).
A handler returns STOP where the hook used to return.
"""
from . import STOP, hand
from ..abilities import (  # noqa: F401
    DRAWN_TOKEN,
    _best_opp_char,
    _find_a_friend,
    _free_play,
    _free_play_cost1_from_hand,
    _thorough_investigation,
    _worst_hand_card,
    has_ward,
    is_hunny,
    put_under,
)


@hand('on_quest', 1, 'Mulan - Considerate Diplomat')
def _on_quest_mulan_considerate_diplomat(g, ch, sh_banish, choice, g_p, name):
    # Mulan - Considerate Diplomat IMPERIAL INVITATION: on quest, look at top
    # 4; may reveal a Princess character -> hand; rest to bottom (any order).
    if name == "Mulan - Considerate Diplomat":
        deck = g.players[g_p].deck
        top4 = [deck.pop() for _ in range(min(4, len(deck)))]
        pick = next((c for c in top4
                     if c.is_character and "Princess" in c.classifications),
                    None)
        if pick is not None:
            top4.remove(pick)
            g.players[g_p].hand.append(pick)
            g.emit(f"IMPERIAL INVITATION takes {pick.name}")
        for c in top4:
            deck.insert(0, c)


@hand('on_quest', 1, 'Minnie Mouse - Sweetheart Princess')
def _on_quest_minnie_mouse_sweetheart_princess(g, ch, sh_banish, choice, g_p, name):
    # Minnie Mouse - Sweetheart Princess BYE BYE, NOW: on quest, may banish
    # chosen exerted character with 5 or more Strength.
    if name == "Minnie Mouse - Sweetheart Princess":
        tgt = _best_opp_char(g, g_p,
                             cond=lambda g, c: c.exerted
                             and g.eff_strength(c) >= 5)
        if tgt is not None:
            g.emit(f"BYE BYE, NOW banishes {tgt.card.base_name}")
            g.banish_char(tgt, cause="ability")


@hand('on_quest', 1, 'Mike Wazowski - Heroic Climber')
def _on_quest_mike_wazowski_heroic_climber(g, ch, sh_banish, choice, g_p, name):
    # Mike Wazowski FIND A FRIEND also fires whenever he quests.
    if name == "Mike Wazowski - Heroic Climber":
        _find_a_friend(g)


@hand('on_quest', 1, 'Rapunzel & Flynn Rider - Unlikely Pair')
def _on_quest_rapunzel_flynn_rider_unlikely_pair(g, ch, sh_banish, choice, g_p, name):
    # Rapunzel & Flynn Rider CLEVER SWAP: whenever this character quests, you
    # may draw a card, then choose and discard a card. Routed through
    # discard_card so discard counters/triggers (incl. FRESH START) fire.
    if name == "Rapunzel & Flynn Rider - Unlikely Pair":
        hand_before = len(g.players[g_p].hand)
        g.draw(g_p, 1)
        drew = len(g.players[g_p].hand) > hand_before
        drawn = g.players[g_p].hand[-1] if drew else None
        if g.players[g_p].hand:
            d = None
            if isinstance(choice, tuple) and len(choice) == 2 \
                    and choice[0] == "swap":
                want = choice[1]
                if want == DRAWN_TOKEN:
                    d = drawn
                else:
                    d = next((c for c in g.players[g_p].hand
                              if c.name == want), None)
            if d is None:
                d = _worst_hand_card(g, g_p)
            g.players[g_p].hand.remove(d)
            g.discard_card(g_p, d)
            g.emit(f"CLEVER SWAP: draws then discards {d.name}")
            g.count("R&F: CLEVER SWAP", g_p)


@hand('on_quest', 1, 'Pocahontas & Meeko - Adventurous Friends')
def _on_quest_pocahontas_meeko_adventurous_friends(g, ch, sh_banish, choice, g_p, name):
    if name == "Pocahontas & Meeko - Adventurous Friends":
        # WELCOME RETURN: you may return a cost-1 character of yours to hand;
        # if you do, you may play a cost-1 character for free. Heuristic:
        # bounce the weakest cost-1 already in play, then free-play the best
        # cost-1 available (may be the one just returned). Skip if none in play.
        p = g_p
        in_play_c1 = [c for c in g.my_chars(p)
                      if c.card.cost == 1 and c.uid != ch.uid]
        if in_play_c1:
            victim = min(in_play_c1,
                         key=lambda c: (g.eff_lore(c), g.eff_strength(c)))
            g.chars.pop(victim.uid, None)
            g.players[p].hand.append(victim.card)
            g.emit(f"WELCOME RETURN returns {victim.card.base_name} to hand")
            _free_play_cost1_from_hand(g, p, "WELCOME RETURN")


@hand('on_quest', 1, 'Judy Hopps - Uncovering Clues')
def _on_quest_judy_hopps_uncovering_clues(g, ch, sh_banish, choice, g_p, name):
    if name == "Judy Hopps - Uncovering Clues":
        _thorough_investigation(g, g_p)
        return STOP


@hand('on_quest', 1, 'Cruella De Vil - Judgmental Traveler')
def _on_quest_cruella_de_vil_judgmental_traveler(g, ch, sh_banish, choice, g_p, name):
    if name == "Cruella De Vil - Judgmental Traveler":
        # YOU'RE OUT OF FASHION: if you played another character this turn,
        # banish chosen damaged character.
        if ("played_char", g_p) in g.turn_flags:
            tgt = _best_opp_char(g, g_p, cond=lambda g, c: c.damage > 0)
            if tgt:
                g.emit(f"YOU'RE OUT OF FASHION banishes {tgt.card.base_name}")
                g.count("Cruella: OUT OF FASHION banish", g_p)
                g.banish_char(tgt)
        return STOP


@hand('on_quest', 1, 'Shere Khan - Fearsome Tiger')
def _on_quest_shere_khan_fearsome_tiger(g, ch, sh_banish, choice, g_p, name):
    if name == "Shere Khan - Fearsome Tiger":
        # ON THE HUNT: banish chosen opposing damaged character, then you may
        # put 1 damage counter on another chosen character.
        tgt = _best_opp_char(g, g_p, cond=lambda g, c: c.damage > 0)
        if tgt:
            g.emit(f"ON THE HUNT banishes {tgt.card.base_name}")
            g.banish_char(tgt)
        other = _best_opp_char(g, g_p)
        if other:
            other.damage += 1
            g.emit(f"ON THE HUNT: 1 damage on {other.card.base_name}")
            g.check_banish(other)
        return STOP


@hand('on_quest', 1, 'Max Goof - Chart Topper')
def _on_quest_max_goof_chart_topper(g, ch, sh_banish, choice, g_p, name):
    if name == "Max Goof - Chart Topper":
        # NUMBER ONE HIT: play a song of cost 4 or less from your discard for
        # free, then put it on the bottom of your deck.
        pl = g.players[g_p]
        pool = [c for c in pl.discard if c.is_song and c.cost <= 4]
        if pool:
            pick = max(pool, key=lambda c: c.cost)
            pl.discard.remove(pick)
            pl.hand.append(pick)          # _play_card pulls it from hand
            g.emit(f"NUMBER ONE HIT plays {pick.name} from the discard")
            g.count("MaxGoof: NUMBER ONE HIT", g_p)
            g._play_card(g_p, pick, {}, free=True, sung=True)
            # instead of going to the discard, it goes to the bottom of the deck
            if pick in pl.discard:
                pl.discard.remove(pick)
            pl.deck.insert(0, pick)
        return STOP


@hand('on_quest', 1, 'Stitch - Carefree Snowboarder')
def _on_quest_stitch_carefree_snowboarder(g, ch, sh_banish, choice, g_p, name):
    if name == "Stitch - Carefree Snowboarder":
        if len(g.my_chars(g_p)) - 1 >= 2:
            g.draw(g_p, 1)
        return STOP


@hand('on_quest', 1, 'Mushu - Stealthy Dragon')
def _on_quest_mushu_stealthy_dragon(g, ch, sh_banish, choice, g_p, name):
    if name == "Mushu - Stealthy Dragon":
        if g.max_opp(g_p, "hand_size") > len(g.players[g_p].hand):
            g.draw(g_p, 1)
        return STOP


@hand('on_quest', 1, 'Minnie Mouse - Practical Traveler')
def _on_quest_minnie_mouse_practical_traveler(g, ch, sh_banish, choice, g_p, name):
    if name == "Minnie Mouse - Practical Traveler":
        if ("played_char", g_p) in g.turn_flags:
            g.gain_lore(g_p, 1, "DISCERNING EYE")
        return STOP


@hand('on_quest', 1, 'Mickey Mouse - Bob Cratchit')
def _on_quest_mickey_mouse_bob_cratchit(g, ch, sh_banish, choice, g_p, name):
    if name == "Mickey Mouse - Bob Cratchit":
        put_under(g, ch, 1)
        return STOP


@hand('on_quest', 1, 'Pete - Ghost of Christmas Future')
def _on_quest_pete_ghost_of_christmas_future(g, ch, sh_banish, choice, g_p, name):
    if name == "Pete - Ghost of Christmas Future":
        n = len(ch.boosted)
        if n:
            pl = g.players[g_p]
            top = [pl.deck.pop() for _ in range(min(n, len(pl.deck)))]
            if top:
                pick = max(top, key=lambda c: c.cost)
                top.remove(pick)
                pl.hand.append(pick)
                for c in top:
                    pl.deck.insert(0, c)
                g.emit(f"FOREBODING GLANCE takes {pick.name}")
        return STOP


@hand('on_quest', 1, 'Eeyore - Hunny Scholar')
def _on_quest_eeyore_hunny_scholar(g, ch, sh_banish, choice, g_p, name):
    if name == "Eeyore - Hunny Scholar":
        # HUNNYTACTICS: chosen Hunny character of yours gets +1 lore and gains
        # Ward until the start of your next turn.
        mine = [c for c in g.my_chars(g_p) if is_hunny(g, c)]
        if mine:
            # prefer a ready, high-lore Hunny that isn't already warded
            tgt = max(mine, key=lambda c: (g.eff_lore(c), not has_ward(g, c)))
            g.effects.append({"kind": "lore", "target": tgt.uid,
                              "amount": 1, "until": g_p})
            g.effects.append({"kind": "ward", "target": tgt.uid,
                              "amount": 0, "until": g_p})
            g.emit(f"HUNNYTACTICS: {tgt.card.base_name} +1 lore & Ward")
        return STOP


@hand('on_quest', 1, 'Winnie the Pooh - Having a Think')
def _on_quest_winnie_the_pooh_having_a_think(g, ch, sh_banish, choice, g_p, name):
    if name == "Winnie the Pooh - Having a Think":
        # HUNNY POT: you may put a card from your hand into your inkwell
        pl = g.players[g_p]
        if pl.hand:
            c = _worst_hand_card(g, g_p)
            pl.hand.remove(c)
            pl.ink_cards.append(c)
            pl.ink_total += 1
            g.card_inked(g_p)
            pl.ink_ready += 1
            g.emit(f"HUNNY POT inks {c.name}")
        return STOP


@hand('on_quest', 1, 'Woody - Jungle Guide')
def _on_quest_woody_jungle_guide(g, ch, sh_banish, choice, g_p, name):
    # (Aurora's BY YOUR LEAVE and Jessie's PART OF A FAMILY migrated to
    # abilities_manual.json -- handled by schema.dispatch_quest below.)

    if name == "Woody - Jungle Guide":
        g.draw(g_p, 1)
        _free_play(g, g_p, max_cost=2, chars_only=True)


@hand('on_quest', 1, 'Woody & Buzz Lightyear - Best Buddies')
def _on_quest_woody_buzz_lightyear_best_buddies(g, ch, sh_banish, choice, g_p, name):
    if name == "Woody & Buzz Lightyear - Best Buddies":
        _free_play(g, g_p, max_cost=2, chars_only=False)


@hand('on_quest', 1, 'Carl Fredricksen - On the Move')
def _on_quest_carl_fredricksen_on_the_move(g, ch, sh_banish, choice, g_p, name):
    if name == "Carl Fredricksen - On the Move":
        # ADVENTURE AWAITS: quest while at a location -> draw = location's lore
        loc = g.locs.get(ch.location)
        if loc is not None:
            n = g.loc_lore(loc)
            if n:
                g.draw(g_p, n)


@hand('on_quest', 1, 'Pocahontas - Steadfast Traveler')
def _on_quest_pocahontas_steadfast_traveler(g, ch, sh_banish, choice, g_p, name):
    if name == "Pocahontas - Steadfast Traveler":
        # WANDERING SPIRIT: if you played another character this turn, return a
        # location from discard to hand. Heuristic: return the highest-lore location.
        played_others = any(
            f[0] == "played_char_uid" and f[1] != ch.uid
            for f in g.turn_flags)
        if played_others:
            locs = [c for c in g.players[g_p].discard if c.is_location]
            if locs:
                best = max(locs, key=lambda c: (c.lore, -c.cost))
                g.players[g_p].discard.remove(best)
                g.players[g_p].hand.append(best)
                g.emit(f"WANDERING SPIRIT returns {best.name} to hand")
