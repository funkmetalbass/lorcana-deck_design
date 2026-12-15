"""Forced-scenario tests for Set 3 (Into the Inklands).

Run:  python3 test/test_set3.py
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
t.set_covered(3)

# --- Chernabog: cheaper per character card in discard; shuffles them in ------
g = fresh(); ink(g, 0, 9)
g.players[0].discard = [C("Tod - Clever Fox")] * 3
t.check("Chernabog: 3 less with 3 characters in discard",
        g.play_cost(0, C("Chernabog - Evildoer")) == C("Chernabog - Evildoer").cost - 3)
play(g, "Chernabog - Evildoer")
t.check("Chernabog: discard shuffled into deck",
        not g.players[0].discard and len(g.players[0].deck) == 23)

# --- Kida: all characters -3 until your next turn ------------------------------
g = fresh(); ink(g, 0, 9)
a = put(g, "Hydros - Ice Titan", 0); b = put(g, "Hydros - Ice Titan", 1)
play(g, "Kida - Protector of Atlantis")
t.check("Kida: everyone -3", g.eff_strength(a) == max(0, a.card.strength - 3)
        and g.eff_strength(b) == max(0, b.card.strength - 3))

# --- Jafar - Striking Illusionist: draw while exerted on your turn -> lore ----
g = fresh()
put(g, "Jafar - Striking Illusionist", 0, exerted=True)
g.draw(0, 2)
t.check("Jafar SI: +1 lore per card drawn", g.players[0].lore == 2)

# --- Hydra: dealt damage -> deals that much back -----------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Hydra - Deadly Serpent", 1)
v = put(g, "Hydros - Ice Titan", 0)
g.active = 0
hy = mine(g, "Hydra", 1)[0]
g.deal_damage(hy, 2)
t.check("Hydra: 2 damage reflected to an opposing character", v.damage == 2)

# --- Captain Hook - Master Swordsman: Peter Pan loses Evasive ---------------
g = fresh()
put(g, "Captain Hook - Master Swordsman", 0)
pp = put(g, "Peter Pan - Pirate's Bane", 1)
t.check("Hook MS: Peter Pan loses Evasive", not g.has_evasive(pp))

# --- Peter Pan - Pirate's Bane: no damage challenging a Pirate ----------------
g = fresh()
pp = put(g, "Peter Pan - Pirate's Bane", 0)
pir = put(g, "Mr. Smee - Bumbling Mate", 1, exerted=True)
challenge(g, pp, pir)
t.check("Peter Pan PB: no damage from a Pirate", pp.damage == 0)

# --- Locations: Fang (Ward), Jolly Roger (Rush), Pride Rock discount ---------
g = fresh()
fang = put_loc(g, "Fang - River City", 0)
c = put(g, "Hydros - Ice Titan", 0); c.location = fang.uid
t.check("Fang: Ward while here", abilities.has_ward(g, c))
jr = put_loc(g, "Jolly Roger - Hook's Ship", 0)
c2 = put(g, "Mr. Smee - Bumbling Mate", 0, turn=g.turn); c2.location = jr.uid
t.check("Jolly Roger: Rush while here", g.has_rush(c2))
pr = put_loc(g, "Pride Lands - Pride Rock", 0)
k = put(g, "Simba - Fighting Prince", 0); k.location = pr.uid
t.check("Pride Rock: characters 1 less with a Prince here",
        g.play_cost(0, C("Hydros - Ice Titan")) == C("Hydros - Ice Titan").cost - 1)

# --- Kuzco's Palace: challenged and banished here -> banish the challenger ----
g = fresh()
kp = put_loc(g, "Kuzco's Palace - Home of the Emperor", 1)
d = put(g, "Mr. Smee - Bumbling Mate", 1, exerted=True, damage=2); d.location = kp.uid
a = put(g, "Hydros - Ice Titan", 0)
challenge(g, a, d)
t.check("Kuzco's Palace: challenger banished", not alive(g, d) and not alive(g, a))

# --- Milo Thatch - King of Atlantis ------------------------------------------
g = fresh()
m = put(g, "Milo Thatch - King of Atlantis", 0)
o1 = put(g, "Hydros - Ice Titan", 1); o2 = put(g, "Mr. Smee - Bumbling Mate", 1)
g.banish_char(m)
t.check("Milo KoA: all opposing characters returned",
        not g.my_chars(1) and len(g.players[1].hand) == 2)

# --- Tinker Bell - Very Clever Fairy -----------------------------------------
g = fresh()
put(g, "Tinker Bell - Very Clever Fairy", 0)
it = put_item(g, "Lucky Dime", 0)
n0 = g.players[0].ink_total
g.banish_item(it)
t.check("Tinker Bell VCF: banished item -> inkwell", g.players[0].ink_total == n0 + 1)

# --- Olympus Would Be That Way ----------------------------------------------
g = fresh(); ink(g, 0, 9)
loc = put_loc(g, "Fang - River City", 1)
att = put(g, "Mr. Smee - Bumbling Mate", 0)
play(g, "Olympus Would Be That Way")
before = loc.damage
g.apply(("challenge", att.uid, "loc", loc.uid))
t.check("Olympus: +3 vs a location",
        loc.uid not in g.locs or loc.damage - before == g.eff_strength(att) + 3)

# --- Mr. Smee: exerted at end of turn with no Captain -> 1 damage -------------
g = fresh()
sm = put(g, "Mr. Smee - Bumbling Mate", 0, exerted=True)
g.end_turn()
t.check("Mr. Smee: takes 1 at end of turn", sm.damage == 1)

# --- Maui - Soaring Demigod loses Reckless when HeiHei quests -----------------
g = fresh()
maui = put(g, "Maui - Soaring Demigod", 0)
hh = put(g, "Heihei - Accidental Explorer", 0)
t.check("Maui: Reckless (can't quest)", not can_quest(g, maui))
quest(g, hh)
t.check("Maui: HeiHei quested -> loses Reckless", can_quest(g, maui))

# --- Divebomb ---------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
mm = put(g, "Maui - Soaring Demigod", 0)
weak = put(g, "Mr. Smee - Bumbling Mate", 1)
play(g, "Divebomb")
t.check("Divebomb: banish your Reckless to banish a weaker one",
        not alive(g, mm) and not alive(g, weak))

# --- Ursula - Deceiver of All: song again, then bottom ------------------------
g = fresh(); ink(g, 0, 0)
u = put(g, "Ursula - Deceiver of All", 0)
g.players[0].hand.append(C("Friends on the Other Side"))
sing = [a for a in g.legal_actions() if a[0] == "sing" and a[1] == "Friends on the Other Side"]
if sing:
    g.apply(sing[0])
t.check("Ursula DoA: song played twice, ends on the bottom",
        sing and len(g.players[0].hand) == 4
        and g.players[0].deck[0].name == "Friends on the Other Side")

# --- Gustav the Giant: enters exerted and doesn't ready ------------------------
g = fresh(); ink(g, 0, 9)
play(g, "Gustav the Giant - Terror of the Kingdom")
gu = mine(g, "Gustav the Giant")[0]
t.check("Gustav: enters exerted", gu.exerted)
g.end_turn(); g.end_turn()
t.check("Gustav: doesn't ready", gu.exerted)

# --- Sheriff of Nottingham ----------------------------------------------------
g = fresh(); ink(g, 0, 9)
put(g, "Sheriff of Nottingham - Corrupt Official", 0)
op = put(g, "Hydros - Ice Titan", 1)
g.players[0].hand = [C("Tod - Clever Fox")]
g.discard_card(0, g.players[0].hand.pop())
t.check("Sheriff: discard -> 1 damage", op.damage == 1)

# --- The Lamp ------------------------------------------------------------------
g = fresh()
put(g, "Jafar - Striking Illusionist", 0)
lamp = put_item(g, "The Lamp", 0)
activate(g, lamp)
t.check("The Lamp: with Jafar draws 2", len(g.players[0].hand) == 2)

# --- Map of Treasure Planet / RLS Legacy move discounts ------------------------
g = fresh(); ink(g, 0, 0)
rls = put_loc(g, "RLS Legacy - Solar Galleon", 0)
here = put(g, "Mr. Smee - Bumbling Mate", 0); here.location = rls.uid
mover = put(g, "Hydros - Ice Titan", 0)
t.check("RLS Legacy: move here for 2 less", any(
    a[0] == "move" and a[1] == mover.uid for a in g.legal_actions())
    if rls.card.move_cost <= 2 else True)

t.done()
