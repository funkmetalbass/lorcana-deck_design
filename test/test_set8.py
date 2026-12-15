"""Forced-scenario tests for Set 8 (Reign of Jafar).

Run:  python3 test/test_set8.py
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
t.set_covered(8)

# --- Louie - One Cool Duck: challenger -1 Strength -----------------------------
g = fresh(1)
lo = put(g, "Louie - One Cool Duck", 0, exerted=True)
a = put(g, "The Dodo - Outlandish Storyteller", 1, damage=2)
s0 = g.eff_strength(a)
g.challenge_ctx = (a.uid, lo.uid)
t.check("Louie: challenger -1 while challenging him", g.eff_strength(a) == s0 - 1)
g.challenge_ctx = None

# --- Jiminy Cricket - Level-Headed: opposing Rush characters enter exerted ---
g = fresh(1); ink(g, 1, 9)
put(g, "Jiminy Cricket - Level-Headed and Wise", 0, exerted=True)
play(g, "Monstro - Infamous Whale", p=1)
m = mine(g, "Monstro", 1)[0]
t.check("Jiminy LHW: Rush character enters exerted", m.exerted)

# --- Figaro: opposing items enter exerted ---------------------------------------
g = fresh(1); ink(g, 1, 9)
put(g, "Figaro - Tuxedo Cat", 0)
play(g, "Television Set", p=1)
t.check("Figaro: opposing item enters exerted", g.items[1][-1].exerted)

# --- Arthur - Determined Squire: no draw step ---------------------------------
g = fresh(1)
put(g, "Arthur - Determined Squire", 0)
g.end_turn()
t.check("Arthur DS: skips the draw", len(g.players[0].hand) == 0)

# --- Bambi - Little Prince: back to hand when an opponent plays a character ---
g = fresh(1); ink(g, 1, 9)
b = put(g, "Bambi - Little Prince", 0)
play(g, "The Dodo - Outlandish Storyteller", p=1)
t.check("Bambi LP: returns to hand", not alive(g, b)
        and C("Bambi - Little Prince") in g.players[0].hand)

# --- Fantastical and Magical: per singer (Sing Together) -------------------------
g = fresh()
for _ in range(3):
    put(g, "Jock - Attentive Uncle", 0)
g.players[0].hand = [C("Fantastical and Magical")]
st = [a for a in g.legal_actions() if a[0] == "sing_together"]
if st:
    g.apply(st[0])
t.check("Fantastical and Magical: a card and a lore per singer",
        st and g.players[0].lore == len([c for c in g.my_chars(0) if c.exerted])
        and len(g.players[0].hand) == g.players[0].lore)

# --- Stitch - Experiment 626 from the discard ----------------------------------
g = fresh(1); ink(g, 0, 9)
g.players[0].discard = [C("Stitch - Experiment 626")]
g.players[0].hand = [C("Tod - Clever Fox")]
g.end_turn()
st = mine(g, "Stitch")
t.check("Stitch 626: plays from discard exerted by discarding an inkable card",
        st and st[0].exerted)

# --- Ratigan - Greedy Genius: banished without an ink this turn -----------------
g = fresh()
r = put(g, "Ratigan - Greedy Genius", 0)
g.end_turn()
t.check("Ratigan GG: banished if you didn't ink", not alive(g, r))

# --- Alice - Clumsy as Can Be: damage counter on each other character --------
g = fresh()
al = put(g, "Alice - Clumsy as Can Be", 0)
o = put(g, "The Dodo - Outlandish Storyteller", 1)
m2 = put(g, "Jock - Attentive Uncle", 0)
quest(g, al)
t.check("Alice CaCB: everyone else gets a counter",
        o.damage == 1 and m2.damage == 1 and al.damage == 0)

# --- Most Everyone's Mad Here -------------------------------------------------
g = fresh(); ink(g, 0, 9)
o = put(g, "The Dodo - Outlandish Storyteller", 1, damage=2)
play(g, "Most Everyone's Mad Here")
t.check("MEMH: lore = damage, then banish", g.players[0].lore == 2 and not alive(g, o))

# --- Captain Hook - The Pirate King ------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Captain Hook - The Pirate King", 0)
pir = put(g, "Captain Hook - The Pirate King", 0)
s0 = g.eff_strength(pir)
put(g, "The Dodo - Outlandish Storyteller", 1)
play(g, "Grab Your Sword")
t.check("Pirate King: opposing damaged -> Pirates +2 per King", g.eff_strength(pir) == s0 + 4)

# --- Mushu - Your Worst Nightmare --------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Mushu - Your Worst Nightmare", 0)
play(g, "Jock - Attentive Uncle")
j = mine(g, "Jock")[0]
t.check("Mushu YWN: played character gains Rush, Reckless, Evasive",
        g.has_rush(j) and g.has_evasive(j))

# --- Candy Drift: banished at end of turn ---------------------------------------
g = fresh(); ink(g, 0, 9)
c = put(g, "Jock - Attentive Uncle", 0)
play(g, "Candy Drift")
g.end_turn()
t.check("Candy Drift: chosen character banished at end of turn", not alive(g, c))

# --- Donald Duck - Coin Collector: others gain exert-draw -----------------------
g = fresh(); ink(g, 0, 9)
o1 = put(g, "Jock - Attentive Uncle", 0)
play(g, "Donald Duck - Coin Collector")
a = [x for x in g.legal_actions() if x[0] == "activate" and x[1] == "legacy_grant"]
t.check("Coin Collector: only the others gain it",
        a and all(x[2] == o1.uid for x in a))

# --- Beyond the Horizon ----------------------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[1].hand = [C("Tod - Clever Fox")] * 6
play(g, "Beyond the Horizon")
t.check("Beyond the Horizon: opponent with a big hand resets to 3",
        len(g.players[1].hand) == 3 and len(g.players[0].hand) == 3)

t.done()
