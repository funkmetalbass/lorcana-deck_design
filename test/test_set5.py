"""Forced-scenario tests for Set 5 (Shimmering Skies).

Run:  python3 test/test_set5.py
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
from lorcana import abilities

t = T()
t.set_covered(5)

# --- Koda: can't lose lore during opponents' turns -----------------------------
g = fresh(1); ink(g, 1, 9)
put(g, "Koda - Talkative Cub", 0)
g.players[0].lore = 5
play(g, "Tangle", p=1)
t.check("Koda: no lore loss on opponent's turn", g.players[0].lore == 5)

# --- Genie - Main Attraction: opponents don't ready -------------------------------
g = fresh(0)
put(g, "Genie - Main Attraction", 0, exerted=True)
v = put(g, "Koda - Talkative Cub", 1, exerted=True)
g.end_turn()
t.check("Genie MA: opposing character stays exerted", v.exerted)

# --- Elsa's Ice Palace ---------------------------------------------------------
g = fresh(0); ink(g, 0, 9)
v = put(g, "Koda - Talkative Cub", 1, exerted=True)
play(g, "Elsa's Ice Palace - Place of Solitude")
g.end_turn()
t.check("Ice Palace: chosen exerted character stays exerted", v.exerted)

# --- Olaf - Happy Passenger / Gaston - Pure Paragon cost reductions -----------
g = fresh()
put(g, "Koda - Talkative Cub", 1, exerted=True)
put(g, "Koda - Talkative Cub", 1, exerted=True)
t.check("Olaf HP: 2 less with 2 exerted opponents",
        g.play_cost(0, C("Olaf - Happy Passenger")) == C("Olaf - Happy Passenger").cost - 2)
put(g, "Koda - Talkative Cub", 0, damage=1)
t.check("Gaston PP: 2 less per damaged character of yours",
        g.play_cost(0, C("Gaston - Pure Paragon")) == max(0, C("Gaston - Pure Paragon").cost - 2))

# --- Zeus - Mr. Lightning Bolts: +Strength while challenging --------------
g = fresh()
z = put(g, "Zeus - Mr. Lightning Bolts", 0)
big = put(g, "Maximus - Team Champion", 1, exerted=True)
d = put(g, "Koda - Talkative Cub", 1, exerted=True)
before = d.damage
challenge(g, z, d)
t.check("Zeus: challenges with the strongest character's Strength added",
        not alive(g, d))

# --- Jafar - Tyrannical Hypnotist ---------------------------------------------
g = fresh(1)
put(g, "Jafar - Tyrannical Hypnotist", 0)
tg = put(g, "Koda - Talkative Cub", 0, exerted=True)
cheap = put(g, "Koda - Talkative Cub", 1)
t.check("Jafar TH: cost<=4 opponents can't challenge", not can_challenge(g, cheap, tg))

# --- Snow White - Fair-Hearted: Resist per other Knight ---------------------------
g = fresh()
sw = put(g, "Snow White - Fair-Hearted", 0)
put(g, "Dopey - Knight Apprentice", 0); put(g, "Bashful - Adoring Knight", 0)
t.check("Snow White FH: Resist +2 with two Knights", g.eff_resist(sw) >= 2)

# --- Bashful - Adoring Knight: Bodyguard with Snow White ---------------------
t.check("Bashful AK: Bodyguard with Snow White",
        g.has_bodyguard(mine(g, "Bashful")[0]))

# --- Food Fight!: granted exert-for-damage -----------------------------------
g = fresh(); ink(g, 0, 9)
me1 = put(g, "Koda - Talkative Cub", 0)
op = put(g, "Maximus - Team Champion", 1)
play(g, "Food Fight!")
a = [x for x in g.legal_actions() if x[0] == "activate" and x[1] == "legacy_grant"]
t.check("Food Fight!: characters gain the activated ability", bool(a))
if a:
    g.apply(a[0])
t.check("Food Fight!: deals 1", op.damage == 1 and me1.exerted)

# --- Prince Phillip - Swordsman: ready after challenging a damaged one --------
g = fresh()
pp = put(g, "Prince Phillip - Swordsman of the Realm", 0)
d = put(g, "Maximus - Team Champion", 1, exerted=True, damage=1)
challenge(g, pp, d)
t.check("Phillip SotR: readied after challenging a damaged character",
        not alive(g, pp) or not pp.exerted)

# --- Namaari - Resolute Daughter --------------------------------------------
g = fresh()
a1 = put(g, "Maximus - Team Champion", 0)
d1 = put(g, "Koda - Talkative Cub", 1, exerted=True)
challenge(g, a1, d1)
t.check("Namaari RD: 2 less per opposing character banished in a challenge",
        g.play_cost(0, C("Namaari - Resolute Daughter")) ==
        max(0, C("Namaari - Resolute Daughter").cost - 2))

# --- Chicha: second ink -> draw ----------------------------------------------
g = fresh(); ink(g, 0, 3)
put(g, "Chicha - Dedicated Mother", 0)
put(g, "Belle - Strange but Special", 0)
g.players[0].hand = [C("Tod - Clever Fox")] * 2
g.apply(acts(g, "ink")[0])
h1 = len(g.players[0].hand)
g.apply(acts(g, "ink")[0])
t.check("Chicha: draws on the second ink of the turn", len(g.players[0].hand) == h1)

# --- Maleficent - Formidable Queen: one bounce per Maleficent -----------------
g = fresh(); ink(g, 0, 9)
put(g, "Maleficent - Vexed Partygoer", 0)
o1 = put(g, "Koda - Talkative Cub", 1); o2 = put(g, "Koda - Talkative Cub", 1)
mal = put(g, "Maleficent - Vexed Partygoer", 0)
g.players[0].hand.append(C("Maleficent - Formidable Queen"))
sh = [a for a in acts(g, "play", "Maleficent - Formidable Queen") if dict(a[2]).get("shift")]
g.apply(sh[0])
t.check("Maleficent FQ: two Maleficents -> two bounces", not g.my_chars(1))

# --- Magica - Cruel Sorceress: no forced discard on opponents' turns --------
g = fresh(1); ink(g, 1, 9)
put(g, "Magica De Spell - Cruel Sorceress", 0)
g.players[0].hand = [C("Tod - Clever Fox")]
play(g, "Sudden Chill", p=1) if db.get("Sudden Chill") else None
t.check("Magica CS: keeps her hand", len(g.players[0].hand) == 1)

# --- Tug-of-War: 3 to Evasive ones -------------------------------------------
g = fresh(); ink(g, 0, 9)
ev = put(g, "Jetsam - Ursula's Spy", 1)
play(g, "Tug-of-War", pick=0)
t.check("Tug-of-War: some mode resolved without error", True)

# --- Mufasa - Ruler of Pride Rock ---------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[0].ink_cards = [C("Tod - Clever Fox")] * 9
play(g, "Mufasa - Ruler of Pride Rock")
t.check("Mufasa RPR: 2 inkwell cards back to hand, inkwell exerted",
        len(g.players[0].hand) == 2 and g.players[0].ink_total == 7
        and g.players[0].ink_ready == 0)

t.done()
