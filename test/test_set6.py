"""Forced-scenario tests for Set 6 (Azurite Sea).

Run:  python3 test/test_set6.py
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
t.set_covered(6)

# --- inkwell watchers: Peter Pan - Shadow Catcher ------------------------------
g = fresh(); ink(g, 0, 3)
put(g, "Peter Pan - Shadow Catcher", 0)
v = put(g, "Mr. Big - Shrewd Tycoon", 1)
g.players[0].hand = [C("Tod - Clever Fox")]
g.apply(acts(g, "ink")[0])
t.check("Shadow Catcher: inking exerts an opposing character", v.exerted)

# --- Lilo - Escape Artist plays herself from discard at start of turn -----------
g = fresh(1); ink(g, 0, 9)
g.players[0].discard = [C("Lilo - Escape Artist")]
g.end_turn()
lilo = mine(g, "Lilo")
t.check("Lilo EA: returns from discard exerted", lilo and lilo[0].exerted)

# --- Peter Pan - Never Land Prankster ----------------------------------------
g = fresh(1)
put(g, "Peter Pan - Never Land Prankster", 0, exerted=True)
q = put(g, "Mr. Big - Shrewd Tycoon", 1)
quest(g, q)
t.check("NL Prankster: opponent can't gain lore without a challenge", g.players[1].lore == 0)

# --- Genie - Wonderful Trickster ---------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Genie - Wonderful Trickster", 0)
play(g, "Tod - Clever Fox") if False else play(g, "Making Magic")
t.check("Genie WT: drew for the card played", len(g.players[0].hand) >= 2)
g.end_turn()
t.check("Genie WT: hand to the bottom at end of turn", len(g.players[0].hand) == 0)

# --- Tiana - Restaurant Owner: challenger pays 3 or gets -3 -----------------
g = fresh(1); ink(g, 1, 0)
put(g, "Tiana - Restaurant Owner", 0, exerted=True)
d = put(g, "Rabbit - Indignant Pirate", 0, exerted=True)
a = put(g, "Hades - Strong Arm", 1)
s0 = g.eff_strength(a)
challenge(g, a, d)
t.check("Tiana RO: unpaid -> -3 Strength", g.eff_strength(a) == max(0, s0 - 3))

# --- Kanga / Safe and Sound: can't be challenged -------------------------------
g = fresh(); ink(g, 0, 9)
mine1 = put(g, "Mr. Big - Shrewd Tycoon", 0, exerted=True)
play(g, "Safe and Sound")
g.end_turn()
a = put(g, "Hades - Strong Arm", 1)
t.check("Safe and Sound: can't be challenged", not can_challenge(g, a, mine1))

# --- Jasmine - Royal Commodore -------------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Jasmine - Royal Commodore", 0) if False else None
base = put(g, "Rabbit - Indignant Pirate", 0)
base.card = C("Rabbit - Indignant Pirate")
j0 = put(g, "Alistair Krei - Ambitious Entrepreneur", 0, exerted=True)
o = put(g, "Hades - Strong Arm", 1, exerted=True)
jas_base = put(g, "Rabbit - Indignant Pirate", 0)
g.players[0].hand.append(C("Jasmine - Royal Commodore"))
# shift onto a Jasmine: build one
jb = [n for n in db.cards if n.startswith("Jasmine -") and n != "Jasmine - Royal Commodore"][0]
jj = put(g, jb, 0)
sh = [x for x in acts(g, "play", "Jasmine - Royal Commodore") if dict(x[2]).get("shift")]
g.apply(sh[0])
t.check("Jasmine RC: other exerted characters returned",
        not alive(g, j0) and not alive(g, o) and alive(g, jj))

# --- Captain Hook - Underhanded: opposing Pirates can't quest ------------------
g = fresh(1)
put(g, "Captain Hook - Underhanded", 0, exerted=True)
pir = put(g, "Rabbit - Indignant Pirate", 1)
t.check("Hook U: opposing Pirate can't quest", not can_quest(g, pir))

# --- Yokai - Scientific Supervillain: Microbots free ------------------------
g = fresh()
put(g, "Yokai - Scientific Supervillain", 0)
t.check("Yokai SS: Microbots cost 0", g.play_cost(0, C("Microbots")) == 0)

# --- We Could Be Immortals goes to the inkwell -------------------------------
g = fresh(); ink(g, 0, 9)
play(g, "We Could Be Immortals")
t.check("We Could Be Immortals: into the inkwell", g.players[0].ink_total == 10
        and C("We Could Be Immortals") not in g.players[0].discard)

# --- Sail the Azurite Sea: an extra ink this turn ------------------------------
g = fresh(); ink(g, 0, 9)
g.players[0].hand = [C("Tod - Clever Fox"), C("Tod - Clever Fox")]
g.apply(acts(g, "ink")[0])
play(g, "Sail the Azurite Sea")
t.check("Sail the Azurite Sea: second ink allowed", bool(acts(g, "ink")))

# --- Galactic Council Chamber -------------------------------------------------
g = fresh(1)
gcc = put_loc(g, "Galactic Council Chamber - Courtroom", 0)
al = put(g, "Pleakley - Scientific Expert", 0); al.location = gcc.uid
a = put(g, "Hades - Strong Arm", 1)
t.check("Council Chamber: can't be challenged with an Alien here",
        not any(x[0] == "challenge" and x[3] == gcc.uid for x in g.legal_actions()))

# --- Heihei - Not-So-Tricky Chicken: item stays exerted ----------------------
g = fresh(); ink(g, 0, 9)
it = put_item(g, "Gold Coin", 1)
play(g, "Heihei - Not-So-Tricky Chicken")
g.end_turn()
t.check("Heihei NSTC: item exerted and not readied", it.exerted)

# --- Mr. Big: can't be challenged by 2+ Strength --------------------------------
g = fresh(1)
mb = put(g, "Mr. Big - Shrewd Tycoon", 0, exerted=True)
a = put(g, "Hades - Strong Arm", 1)
t.check("Mr. Big: strong characters can't challenge him", not can_challenge(g, a, mb))

# --- Maleficent's Staff ------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
put_item(g, "Maleficent's Staff", 0)
put(g, "Mr. Big - Shrewd Tycoon", 1)
play(g, "Galactic Communicator")
gc = g.items[0][-1]
activate(g, gc)
t.check("Maleficent's Staff: +1 lore on an opposing return", g.players[0].lore == 1)

# --- Owl Island: first action 1 less per character here ---------------------
g = fresh()
oi = put_loc(g, "Owl Island - Secluded Entrance", 0)
for _ in range(2):
    c = put(g, "Rabbit - Indignant Pirate", 0); c.location = oi.uid
t.check("Owl Island: first action 2 less with two characters here",
        g.play_cost(0, C("Thievery")) == max(0, C("Thievery").cost - 2))

# --- Sugar Rush Speedway - Finish Line ------------------------------------
g = fresh(); ink(g, 0, 9)
a_loc = put_loc(g, "Skull Rock - Isolated Fortress", 0)
fin = put_loc(g, "Sugar Rush Speedway - Finish Line", 0)
c = put(g, "Rabbit - Indignant Pirate", 0); c.location = a_loc.uid
mv = [x for x in g.legal_actions() if x[0] == "move" and x[1] == c.uid and x[2] == fin.uid]
g.apply(mv[0])
t.check("Finish Line: moved from another location -> 3 lore, 3 cards",
        g.players[0].lore == 3 and len(g.players[0].hand) == 3)

t.done()
