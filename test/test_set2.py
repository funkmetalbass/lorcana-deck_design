"""Forced-scenario tests for Set 2 (Rise of the Floodborn).

Run:  python3 test/test_set2.py
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import helpers as _h
db, C, FILLER = cards("infinity")
raw = raw_cards()


def fresh(active=0):
    # Sets 1-8 tests switch every hook on, as before
    return _h.fresh(active=active, all_hooks=True)

t = T()
t.set_covered(2)

# --- Christopher Robin - Adventurer: readied with 2+ others -> 2 lore ---------
g = fresh(1)
put(g, "Christopher Robin - Adventurer", 0, exerted=True)
put(g, "Grumpy - Bad-Tempered", 0); put(g, "Dopey - Always Playful", 0)
g.end_turn()
t.check("Christopher Robin: ready step gains 2 lore", g.players[0].lore == 2)

# --- Grumpy / Grand Duke / Dopey ----------------------------------------------
g = fresh()
gr = put(g, "Grumpy - Bad-Tempered", 0)
dp = put(g, "Dopey - Always Playful", 0)
s = g.eff_strength(dp)
t.check("Grumpy: other Seven Dwarfs +1", s == dp.card.strength + 1)
put(g, "Grand Duke - Advisor to the King", 0)
pr = put(g, "Snow White - Well Wisher", 0)          # Princess
t.check("Grand Duke: Princess +1", g.eff_strength(pr) == pr.card.strength + 1)
g.banish_char(dp)
t.check("Dopey: banished -> other Dwarfs +2", g.eff_strength(gr) == gr.card.strength + 2)

# --- Madam Mim bounce / banish -----------------------------------------------
g = fresh(); ink(g, 0, 9)
play(g, "Madam Mim - Snake")
t.check("Mim Snake alone: banishes herself", not mine(g, "Madam Mim"))
g = fresh(); ink(g, 0, 9)
merlin = put(g, "Merlin - Shapeshifter", 0)
pal = put(g, "Grumpy - Bad-Tempered", 0, exerted=True)
l0 = g.eff_lore(merlin)
play(g, "Madam Mim - Fox")
t.check("Mim Fox: returns Grumpy, stays",
        not alive(g, pal) and C("Grumpy - Bad-Tempered") in g.players[0].hand
        and mine(g, "Madam Mim"))
t.check("Merlin Shapeshifter: +1 lore on a return", g.eff_lore(merlin) == l0 + 1)

# --- Gruesome and Grim ---------------------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[0].hand.append(C("Grumpy - Bad-Tempered"))
play(g, "Gruesome and Grim")
gm = mine(g, "Grumpy")
t.check("Gruesome and Grim: plays with Rush", gm and g.has_rush(gm[0]))
g.end_turn()
t.check("Gruesome and Grim: banished at end of turn", not mine(g, "Grumpy"))

# --- Yzma - Scary Beyond All Reason ------------------------------------------
g = fresh(); ink(g, 0, 9)
v = put(g, "Beast - Tragic Hero", 1)
play(g, "Yzma - Scary Beyond All Reason")
t.check("Yzma: shuffles opponent's character away, they draw 2",
        not alive(g, v) and len(g.players[1].hand) == 2)

# --- Beast - Relentless --------------------------------------------------------
g = fresh(); ink(g, 0, 9)
b = put(g, "Beast - Relentless", 0, exerted=True)
put(g, "Grumpy - Bad-Tempered", 1)
play(g, "Grab Your Sword")
t.check("Beast Relentless: readies when an opponent is damaged", not b.exerted)

# --- Belle - Hidden Archer ---------------------------------------------------
g = fresh(1)
belle = put(g, "Belle - Hidden Archer", 0, exerted=True)
atk = put(g, "Beast - Tragic Hero", 1)
g.players[1].hand = [C("Tod - Clever Fox")] * 3
challenge(g, atk, belle)
t.check("Belle HA: challenger's player discards hand", not g.players[1].hand)

# --- Lucifer: 1 action or 2 cards --------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[1].hand = [C("Tod - Clever Fox"), C("Tod - Clever Fox"), C("Hold Still")]
play(g, "Lucifer - Cunning Cat")
t.check("Lucifer: opponent discards the action", len(g.players[1].hand) == 2
        and C("Hold Still") not in g.players[1].hand)

# --- Prince John - Greediest of All ------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Prince John - Greediest of All", 0)
g.players[1].hand = [C("Tod - Clever Fox")] * 3
play(g, "You Have Forgotten Me")
t.check("Prince John: draws per opponent discard", len(g.players[0].hand) == 2)

# --- Bibbidi Bobbidi Boo -------------------------------------------------------
g = fresh(); ink(g, 0, 9)
old = put(g, "Beast - Tragic Hero", 0, exerted=True)
g.players[0].hand.append(C("Grumpy - Bad-Tempered"))
play(g, "Bibbidi Bobbidi Boo")
t.check("BBB: returns Beast, plays Grumpy free",
        not alive(g, old) and mine(g, "Grumpy") and g.players[0].ink_ready == 6)

# --- Raya - Leader of Heart ---------------------------------------------------
g = fresh()
raya = put(g, "Raya - Leader of Heart", 0)
d = put(g, "Beast - Tragic Hero", 1, exerted=True, damage=1)
challenge(g, raya, d)
t.check("Raya: no damage challenging a damaged character", raya.damage == 0)

# --- Last Stand ----------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
a1 = put(g, "Grumpy - Bad-Tempered", 0)
d1 = put(g, "Beast - Tragic Hero", 1, exerted=True)
other = put(g, "Beast - Relentless", 1)
challenge(g, a1, d1)
play(g, "Last Stand")
t.check("Last Stand: banishes the challenged character only",
        not alive(g, d1) and alive(g, other))

# --- Beast - Selfless Protector -----------------------------------------------
g = fresh(1)
bsp = put(g, "Beast - Selfless Protector", 0)
ally = put(g, "Grumpy - Bad-Tempered", 0, exerted=True)
atk = put(g, "Beast - Tragic Hero", 1)
challenge(g, atk, ally)
t.check("Beast SP: takes the damage for an ally", ally.damage == 0 and bsp.damage > 0)

# --- Fairy Godmother - Mystic Armorer ----------------------------------------
g = fresh()
fg = put(g, "Fairy Godmother - Mystic Armorer", 0)
ally = put(g, "Grumpy - Bad-Tempered", 0)
quest(g, fg)
t.check("FG MA: Challenger +3", g.eff_strength(ally) + __import__("lorcana").abilities.challenger_bonus(g, ally) >= ally.card.strength + 3)
ally.damage = 9
d = put(g, "Beast - Tragic Hero", 1, exerted=True)
challenge(g, ally, d)
t.check("FG MA: banished in a challenge -> back to hand",
        C("Grumpy - Bad-Tempered") in g.players[0].hand)

# --- Cogsworth - Talking Clock: Reckless characters can exert for lore -------
g = fresh()
put(g, "Cogsworth - Talking Clock", 0)
r = put(g, "Grumpy - Bad-Tempered", 0)
g.effects.append({"kind": "reckless", "target": r.uid, "amount": 0, "until": "eot"})
t.check("Cogsworth TC: Reckless character can exert for 1 lore", activate(g, r)
        and g.players[0].lore == 1)

# --- Teeth and Ambitions -------------------------------------------------------
g = fresh(); ink(g, 0, 9)
me1 = put(g, "Beast - Tragic Hero", 0)
op = put(g, "Grumpy - Bad-Tempered", 1)
play(g, "Teeth and Ambitions")
t.check("Teeth and Ambitions: 2 to yours, 2 to theirs", me1.damage == 2 and op.damage == 2)

# --- Falling Down the Rabbit Hole ---------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Grumpy - Bad-Tempered", 0); put(g, "Grumpy - Bad-Tempered", 1)
i0, i1 = g.players[0].ink_total, g.players[1].ink_total
play(g, "Falling Down the Rabbit Hole")
t.check("Rabbit Hole: each player inks a character",
        not g.my_chars(0) and not g.my_chars(1)
        and g.players[0].ink_total == i0 + 1 and g.players[1].ink_total == i1 + 1)

# --- Peter Pan's Dagger --------------------------------------------------------
g = fresh()
put_item(g, "Peter Pan's Dagger", 0)
ev = put(g, "Jetsam - Ursula's Spy", 0)
t.check("Dagger: Evasive +1", g.eff_strength(ev) == ev.card.strength + 1)

# --- The Most Diabolical Scheme needs a Villain ------------------------------
g = fresh(); ink(g, 0, 9)
hero = put(g, "Grumpy - Bad-Tempered", 0)
vil = put(g, "Prince John - Greediest of All", 0)
tg = put(g, "Beast - Tragic Hero", 1)
play(g, "The Most Diabolical Scheme")
t.check("Diabolical Scheme: banishes your Villain, then theirs",
        alive(g, hero) and not alive(g, vil) and not alive(g, tg))

# --- Zero to Hero -------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Grumpy - Bad-Tempered", 0); put(g, "Grumpy - Bad-Tempered", 0)
play(g, "Zero to Hero")
t.check("Zero to Hero: next character 2 less",
        g.play_cost(0, C("Beast - Tragic Hero")) == C("Beast - Tragic Hero").cost - 2)

# --- Tiana - Celebrating Princess --------------------------------------------
g = fresh(1); ink(g, 1, 9)
put(g, "Tiana - Celebrating Princess", 0, exerted=True)
g.players[1].hand = [C("Hold Still")]
t.check("Tiana: opponent can't play actions", not acts(g, "play", "Hold Still"))

# --- Bucky: only shifted Floodborn -------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Bucky - Squirrel Squeak Tutor", 0)
put(g, "Basil - Great Mouse Detective", 0)
g.players[0].hand.append(C("Basil - Great Mouse Detective"))
g.players[1].hand = [C("Tod - Clever Fox")] * 2
sh = [a for a in acts(g, "play", "Basil - Great Mouse Detective") if dict(a[2]).get("shift")]
if sh:
    g.apply(sh[0])
t.check("Bucky: shifted Floodborn -> opponent discards", sh and len(g.players[1].hand) == 1)

t.done()
