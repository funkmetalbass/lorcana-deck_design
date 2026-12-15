"""Forced-scenario tests for Set 7 (Archazia's Island).

Run:  python3 test/test_set7.py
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
t.set_covered(7)

# --- Vanish: chosen by an opponent's action -> banished ------------------------
g = fresh(); ink(g, 0, 9)
cobra = put(g, "Giant Cobra - Ghostly Serpent", 1)
play(g, "Sven - Keen-Eyed Reindeer") if False else play(g, "Wake Up, Alice!") if False else None
g.players[0].hand.append(C("Control Your Temper!"))
g.apply(acts(g, "play", "Control Your Temper!")[0])
t.check("Vanish: chosen for an action -> banished", not alive(g, cobra))

# --- Universal Shift (Baymax - Giant Robot) -------------------------------------
g = fresh(); ink(g, 0, 4)
any_c = put(g, "Rhino - Motivational Speaker", 0, damage=1)
g.players[0].hand.append(C("Baymax - Giant Robot"))
sh = [a for a in acts(g, "play", "Baymax - Giant Robot") if dict(a[2]).get("shift")]
t.check("Universal Shift: onto any character", bool(sh))
if sh:
    g.apply(sh[0])
t.check("Baymax GR: shifted -> damage removed",
        any_c.card.name == "Baymax - Giant Robot" and any_c.damage == 0)

# --- Puppy Shift (Thunderbolt) --------------------------------------------------
g = fresh(); ink(g, 0, 3)
put(g, "Pepper - Quick-Thinking Puppy", 0)
g.players[0].hand.append(C("Thunderbolt - Wonder Dog"))
t.check("Puppy Shift: onto a Puppy",
        any(dict(a[2]).get("shift") for a in acts(g, "play", "Thunderbolt - Wonder Dog")))

# --- Donald Duck - Flustered Sorcerer: opponents need 25 ----------------------
g = fresh(1)
put(g, "Donald Duck - Flustered Sorcerer", 0)
g.gain_lore(1, 22)
t.check("Flustered Sorcerer: 22 lore isn't a win", g.winner is None)
g.gain_lore(1, 3)
t.check("Flustered Sorcerer: 25 is", g.winner == 1)

# --- Gantu - Experienced Enforcer: actions/items cost 2 more ---------------------
g = fresh()
put(g, "Gantu - Experienced Enforcer", 1)
t.check("Gantu EE: actions cost 2 more",
        g.play_cost(0, C("Double Trouble")) == C("Double Trouble").cost + 2)

# --- Yokai - Intellectual Schemer: shift 1 less ---------------------------------
g = fresh()
put(g, "Yokai - Intellectual Schemer", 0)
b = put(g, "Hiro Hamada - Future Champion", 0)
g.players[0].hand.append(C("Hiro Hamada - Armor Designer"))
sh = [a for a in g.legal_actions() if a[0] == "play" and a[1] == "Hiro Hamada - Armor Designer"
      and dict(a[2]).get("shift")]
pd = dict(sh[0][2]) if sh else {"shift": b.uid}
t.check("Yokai IS: Shift costs 1 less",
        g.shift_price(0, C("Hiro Hamada - Armor Designer"), pd) ==
        abilities.shift_cost(C("Hiro Hamada - Armor Designer")) - 1)

# --- Scrooge McDuck - Resourceful Miser: exert 4 items to play free ---------
g = fresh(); ink(g, 0, 0)
for _ in range(4):
    put_item(g, "Spaghetti Dinner", 0)
g.players[0].hand.append(C("Scrooge Mcduck - Resourceful Miser"))
a = acts(g, "play", "Scrooge Mcduck - Resourceful Miser")
t.check("Scrooge RM: playable by exerting 4 items", bool(a))
if a:
    g.apply(a[0])
t.check("Scrooge RM: items exerted", all(i.exerted for i in g.items[0]))

# --- Baloo - Ol' Iron Paws: 7+ Strength takes no damage ---------------------------
g = fresh()
put(g, "Baloo - Ol' Iron Paws", 0)
big = put(g, "Cy-Bug - Invasive Enemy", 0)
for _ in range(8):
    put(g, "Rhino - Motivational Speaker", 0)
g.deal_damage(big, 2)
t.check("Baloo: 7+ Strength can't be dealt damage", big.damage == 0)

# --- Queen of Hearts - Unpredictable Bully: damage on every other play ------
g = fresh(1); ink(g, 1, 9)
put(g, "Queen of Hearts - Unpredictable Bully", 0)
play(g, "Rhino - Motivational Speaker", p=1)
r = mine(g, "Rhino", 1)[0]
t.check("QoH UB: opponent's new character gets a damage counter", r.damage == 1)

# --- Lyle Rourke Crystallized: inking deals 2 to everything -----------------
g = fresh(); ink(g, 0, 3)
put(g, "Lyle Tiberius Rourke - Crystallized Mercenary", 0)
o = put(g, "Rhino - Motivational Speaker", 1)
g.players[0].hand = [C("Tod - Clever Fox")]
g.apply(acts(g, "ink")[0])
t.check("Lyle CM: 2 damage to each character", o.damage == 2 or not alive(g, o))

# --- Kronk - Laid Back: no forced discard ---------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Kronk - Laid Back", 1)
g.players[1].hand = [C("Tod - Clever Fox")] * 2
play(g, "Bend to My Will")
t.check("Kronk LB: keeps the hand", len(g.players[1].hand) == 2)

# --- Mushu - Majestic Dragon: Resist +2 while challenging -------------------
g = fresh()
put(g, "Mushu - Majestic Dragon", 0)
a = put(g, "Rhino - Motivational Speaker", 0)
d = put(g, "Cy-Bug - Invasive Enemy", 1, exerted=True)
challenge(g, a, d)
t.check("Mushu: challenger takes 2 less", a.damage == max(0, g.eff_strength(d) - 2)
        or not alive(g, a))

# --- Yzma - Above It All -------------------------------------------------------
g = fresh()
put(g, "Yzma - Above It All", 0)
a = put(g, "Cy-Bug - Invasive Enemy", 0)
d = put(g, "Rhino - Motivational Speaker", 1, exerted=True)
d.damage = g.eff_willpower(d) - 1
g.players[1].hand = []
challenge(g, a, d)
t.check("Yzma AIA: banished-in-challenge card goes back then a random discard",
        C("Rhino - Motivational Speaker") not in g.players[1].hand
        and C("Rhino - Motivational Speaker") in g.players[1].discard)

# --- Pongo - Dear Old Dad: Puppy from the inkwell ------------------------------
g = fresh(1); ink(g, 0, 5)
put(g, "Pongo - Dear Old Dad", 0)
g.players[0].ink_cards = [C("Pepper - Quick-Thinking Puppy")]
g.end_turn()
t.check("Pongo: plays a Puppy from the inkwell", bool(mine(g, "Pepper")))

# --- Gizmoduck - Suited Up: challenge ready damaged characters -------------
g = fresh()
gz = put(g, "Gizmoduck - Suited Up", 0)
d = put(g, "Rhino - Motivational Speaker", 1, damage=1)
t.check("Gizmoduck SU: can challenge a ready damaged character", can_challenge(g, gz, d))

# --- Fix-It Felix - Pint-Sized Hero: returning a Racer readies a Racer ------
g = fresh(); ink(g, 0, 9)
put(g, "Fix-It Felix, Jr. - Pint-Sized Hero", 0)
cand = put(g, "Candlehead - Dedicated Racer", 0, exerted=True)
g.players[0].discard = [C("Candlehead - Dedicated Racer")]
play(g, "Lady - Miss Park Avenue") if False else None
g.players[0].hand.append(C("Do It Again!")) if False else None
from lorcana import schema as _s
_s.apply_effect(g, 0, {"card": C("Do It Again!")},
                {"type": "return_from_discard", "filter": {"card_type": "character"}})
t.check("Felix PSH: Racer returned -> ready a Racer", not cand.exerted)

t.done()
