"""Forced-scenario tests for Set 4 (Ursula's Return).

Run:  python3 test/test_set4.py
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
t.set_covered(4)

# --- Shift: Discard a song card (Ursula - Eric's Bride) ----------------------
g = fresh(); ink(g, 0, 0)
put(g, "Ursula - Sea Witch Queen", 0)
g.players[0].hand = [C("Friend Like Me"), C("Ursula - Eric's Bride")]
sh = [a for a in acts(g, "play", "Ursula - Eric's Bride") if dict(a[2]).get("discard_shift")]
t.check("Discard-Shift offered with a song in hand and no ink", bool(sh))
if sh:
    g.apply(sh[0])
t.check("Discard-Shift: song discarded, Ursula shifted",
        C("Friend Like Me") in g.players[0].discard
        and any(c.card.name == "Ursula - Eric's Bride" for c in g.my_chars(0)))
g = fresh(); ink(g, 0, 0)
put(g, "Ursula - Sea Witch Queen", 0)
g.players[0].hand = [C("Tod - Clever Fox"), C("Ursula - Eric's Bride")]
t.check("Discard-Shift: not offered without a song",
        not [a for a in acts(g, "play", "Ursula - Eric's Bride")
             if dict(a[2]).get("discard_shift")])

# --- Flotsam & Jetsam: discard 2, onto Flotsam or Jetsam ----------------------
g = fresh(); ink(g, 0, 0)
put(g, "Jetsam - Riffraff", 0)
g.players[0].hand = [C("Tod - Clever Fox")] * 2 + [C("Flotsam & Jetsam - Entangling Eels")]
sh = [a for a in acts(g, "play", "Flotsam & Jetsam - Entangling Eels")
      if dict(a[2]).get("discard_shift")]
t.check("F&J: shift onto Jetsam by discarding 2", bool(sh))

# --- Ursula - Sea Witch Queen: others can't sing ----------------------------
g = fresh()
put(g, "Ursula - Sea Witch Queen", 1)
s = put(g, "Cinderella - Melody Weaver", 0)
g.players[0].hand = [C("Friends on the Other Side")]
t.check("Sea Witch Queen: other characters can't sing",
        not [a for a in g.legal_actions() if a[0] == "sing"])

# --- Vision Slab: damage can't be removed -----------------------------------
g = fresh(); ink(g, 0, 9)
put_item(g, "Vision Slab", 1)
h = put(g, "Luisa Madrigal - Rock of the Family", 0, damage=2)
play(g, "First Aid")
t.check("Vision Slab: no healing", h.damage == 2)

# --- Isabela - Golden Child: +3 lore only as first quester -----------------
g = fresh()
isa = put(g, "Isabela Madrigal - Golden Child", 0)
other = put(g, "Luisa Madrigal - Rock of the Family", 0)
quest(g, isa)
t.check("Isabela: first quester gets +3", g.players[0].lore == isa.card.lore + 3)
t.check("Isabela: others can't quest after her", not can_quest(g, other))

# --- Flotsam - Ursula's "Baby": Jetsam returns to hand -----------------------
g = fresh()
put(g, "Flotsam - Ursula's \"Baby\"", 0)
j = put(g, "Jetsam - Riffraff", 0)
g.banish_char(j, cause="challenge")
t.check("Flotsam grants Jetsam return-to-hand", C("Jetsam - Riffraff") in g.players[0].hand)

# --- Hades - Double Dealer ------------------------------------------------------
g = fresh()
hd = put(g, "Hades - Double Dealer", 0)
put(g, "Luisa Madrigal - Rock of the Family", 0)
g.players[0].hand = [C("Luisa Madrigal - Rock of the Family")]
activate(g, hd)
t.check("Hades DD: banish Luisa, play the Luisa in hand free",
        len(mine(g, "Luisa Madrigal")) == 1 and not g.players[0].hand)

# --- Panic - Immortal Sidekick ----------------------------------------------
g = fresh(1)
put(g, "Panic - Immortal Sidekick", 0, exerted=True)
put(g, "Pain - Underworld Imp", 0)
v = put(g, "Hades - Double Dealer", 0, exerted=True)
a = put(g, "Luisa Madrigal - Rock of the Family", 1)
t.check("Panic: Villains can't be challenged", not can_challenge(g, a, v))

# --- Ursula's Garden: -1 lore to opposing characters ----------------------
g = fresh()
gd = put_loc(g, "Ursula's Garden - Full of the Unfortunate", 0)
mine_c = put(g, "Luisa Madrigal - Rock of the Family", 0, exerted=True); mine_c.location = gd.uid
opp = put(g, "Isabela Madrigal - Golden Child", 1)
t.check("Ursula's Garden: opposing -1 lore", g.eff_lore(opp) == opp.card.lore - 1)

# --- Triton - Champion: -1 str per location -----------------------------------
g = fresh()
put(g, "Triton - Champion of Atlantica", 0)
put_loc(g, "Ursula's Garden - Full of the Unfortunate", 0)
put_loc(g, "Thebes - The Big Olive", 0)
opp = put(g, "Luisa Madrigal - Rock of the Family", 1)
t.check("Triton Champion: -2 with two locations",
        g.eff_strength(opp) == max(0, opp.card.strength - 2))

# --- Prince Phillip - Gallant Defender: Support target gains Resist +1 -----
g = fresh()
put(g, "Prince Phillip - Gallant Defender", 0)
sup = put(g, "Mickey Mouse - Leader of the Band", 0)
tgt = put(g, "Luisa Madrigal - Rock of the Family", 0)
quest(g, sup)
t.check("Phillip GD: supported character gains Resist +1", g.eff_resist(tgt) >= 1)

# --- The Wall --------------------------------------------------------------
g = fresh(1)
wall = put_loc(g, "The Wall - Border Fortress", 0)
other_loc = put_loc(g, "Thebes - The Big Olive", 0)
guard = put(g, "Luisa Madrigal - Rock of the Family", 0, exerted=True); guard.location = wall.uid
atk = put(g, "Hades - Double Dealer", 1)
t.check("The Wall: other locations can't be challenged",
        not any(a[0] == "challenge" and a[3] == other_loc.uid for a in g.legal_actions()))

# --- Thebes: banish while here -> 2 lore --------------------------------------
g = fresh()
th = put_loc(g, "Thebes - The Big Olive", 0)
a = put(g, "Luisa Madrigal - Rock of the Family", 0); a.location = th.uid
d = put(g, "Pain - Underworld Imp", 1, exerted=True, damage=3)
challenge(g, a, d)
t.check("Thebes: +2 lore for a banish from here", g.players[0].lore == 2 and not alive(g, d))

# --- Record Player: Stitch sings as +1 ---------------------------------------
g = fresh()
put_item(g, "Record Player", 0)
st = put(g, "Stitch - Team Underdog", 0)
t.check("Record Player: Stitch +1 to sing",
        abilities.singer_value(g, st) == st.card.cost + 1)

# --- Megara - Captivating Cynic: discard or banish ---------------------------
g = fresh(); ink(g, 0, 9)
play(g, "Megara - Captivating Cynic")
t.check("Megara CC: no card to discard -> banished", not mine(g, "Megara"))

# --- Triton's Decree ---------------------------------------------------------
g = fresh(); ink(g, 0, 9)
o = put(g, "Luisa Madrigal - Rock of the Family", 1)
play(g, "Triton's Decree")
t.check("Triton's Decree: opponent deals 2 to their own", o.damage == 2)

# --- Olaf - Carrot Enthusiast --------------------------------------------------
g = fresh()
olaf = put(g, "Olaf - Carrot Enthusiast", 0)
pal = put(g, "Luisa Madrigal - Rock of the Family", 0)
s0 = g.eff_strength(pal)
quest(g, olaf)
t.check("Olaf CE: others +Olaf's Strength", g.eff_strength(pal) == s0 + g.eff_strength(olaf))

t.done()
