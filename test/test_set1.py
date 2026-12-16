"""Forced-scenario tests for Set 1 (The First Chapter) and the engine pieces
it added (now in the lorcana/schema package).

Run:  python3 test/test_set1.py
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
t.set_covered(1)

# --- Prince Phillip: challenges and is banished -> banish the challenged ----
g = fresh()
ph = put(g, "Prince Phillip - Dragonslayer", 0)
big = put(g, "Hades - King of Olympus", 1, exerted=True)
ph.damage = 2
challenge(g, ph, big)
t.check("Phillip: dies challenging and takes the defender with him",
        not alive(g, ph) and not alive(g, big))

# --- Cheshire Cat - Not All There ------------------------------------------
g = fresh()
cat = put(g, "Cheshire Cat - Not All There", 1, exerted=True, damage=2)
atk = put(g, "Hades - King of Olympus", 0)
challenge(g, atk, cat)
t.check("Cheshire: challenged and banished -> challenger banished",
        not alive(g, cat) and not alive(g, atk))

# --- Rapunzel - Gifted with Healing ------------------------------------------
g = fresh(); ink(g, 0, 9)
hurt = put(g, "Hades - King of Olympus", 0, damage=2)
play(g, "Rapunzel - Gifted with Healing")
t.check("Rapunzel GwH: heals 2 and draws 2",
        hurt.damage == 0 and len(g.players[0].hand) == 2)

# --- Hades - King of Olympus: +1 lore per other Villain ----------------------
g = fresh()
h = put(g, "Hades - King of Olympus", 0)
base = g.eff_lore(h)
put(g, "Jafar - Dreadnought", 0)
put(g, "Ursula - Power Hungry", 0)
t.check("Hades: +1 lore per other Villain", g.eff_lore(h) == base + 2,
        f"{base} -> {g.eff_lore(h)}")

# --- Mother Gothel - Selfish Manipulator -------------------------------------
g = fresh(1)
gothel = put(g, "Mother Gothel - Selfish Manipulator", 0, exerted=True)
q = put(g, "Hades - King of Olympus", 1)
t.check("Gothel exerted: opponent can't quest", not can_quest(g, q))
gothel.exerted = False
t.check("Gothel ready: opponent can quest", can_quest(g, q))

# --- Captain Hook - Ruthless Pirate: opposing Evasive gain Reckless ---------
g = fresh(1)
put(g, "Captain Hook - Ruthless Pirate", 0, exerted=True)
ev = put(g, "Jetsam - Ursula's Spy", 1)          # printed Evasive
t.check("Hook: Evasive opponent is Reckless (can't quest)", not can_quest(g, ev))

# --- Captain Hook - Thinking a Happy Thought / Gantu --------------------------
g = fresh()
hook = put(g, "Captain Hook - Thinking a Happy Thought", 1, exerted=True)
cheap = put(g, "Timon - Grub Rustler", 0)        # cost 1
t.check("Hook HT: cost<=3 can't challenge him", not can_challenge(g, cheap, hook))
g = fresh()
put(g, "Gantu - Galactic Federation Captain", 1)
tgt = put(g, "Hades - King of Olympus", 1, exerted=True)
t.check("Gantu: cost<=2 can't challenge your characters",
        not can_challenge(g, cheap if False else put(g, "Timon - Grub Rustler", 0), tgt))

# --- Belle - Strange but Special: an extra ink each turn ---------------------
g = fresh(); ink(g, 0, 3)
put(g, "Belle - Strange but Special", 0)
g.players[0].hand = [C("Tod - Clever Fox"), C("Tod - Clever Fox")]
g.apply(acts(g, "ink")[0])
t.check("Belle: second ink offered", bool(acts(g, "ink")))
g.apply(acts(g, "ink")[0])
t.check("Belle: no third ink", not acts(g, "ink") and g.players[0].ink_total == 5)

# --- Mickey Mouse - Wayward Sorcerer: Brooms cost 1 less ---------------------
g = fresh()
put(g, "Mickey Mouse - Wayward Sorcerer", 0)
t.check("Mickey WS: Broom costs 1 less",
        g.play_cost(0, C("Magic Broom - Bucket Brigade")) ==
        C("Magic Broom - Bucket Brigade").cost - 1)

# --- Elsa - Ice Surfer readies when Anna is played ----------------------------
g = fresh(); ink(g, 0, 9)
elsa = put(g, "Elsa - Ice Surfer", 0, exerted=True)
play(g, "Anna - Heir to Arendelle")
t.check("Elsa IS: readied by Anna, can't quest",
        not elsa.exerted and not can_quest(g, elsa))

# --- Poisoned Apple ----------------------------------------------------------
g = fresh(); ink(g, 0, 3)
apple = put_item(g, "Poisoned Apple", 0)
pr = put(g, "Ariel - On Human Legs", 1)          # Princess
activate(g, apple)
t.check("Poisoned Apple: banishes a Princess", not alive(g, pr))

# --- Musketeer Tabard -------------------------------------------------------
g = fresh()
put_item(g, "Musketeer Tabard", 0)
bg = put(g, "Goofy - Musketeer", 0)               # Bodyguard
g.banish_char(bg)
t.check("Tabard: Bodyguard banished -> draw", len(g.players[0].hand) == 1)

# --- A Whole New World -------------------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[1].hand = [C("Tod - Clever Fox")] * 2
play(g, "A Whole New World")
t.check("AWNW: each player has 7",
        len(g.players[0].hand) == 7 and len(g.players[1].hand) == 7)

# --- Dr. Facilier - Agent Provocateur ----------------------------------------
g = fresh()
put(g, "Dr. Facilier - Agent Provocateur", 0)
ally = put(g, "Hades - King of Olympus", 0)
g.banish_char(ally, cause="challenge")
t.check("Facilier AP: banished-in-challenge ally returns to hand",
        C("Hades - King of Olympus") in g.players[0].hand)

# --- Steal from the Rich -----------------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[1].lore = 5
q = put(g, "Hades - King of Olympus", 0)
play(g, "Steal from the Rich")
quest(g, q)
t.check("Steal from the Rich: questing drains 1", g.players[1].lore == 4)

# --- Vicious Betrayal prefers a Villain ------------------------------------
g = fresh(); ink(g, 0, 9)
v = put(g, "Jafar - Dreadnought", 0)
s0 = g.eff_strength(v)
play(g, "Vicious Betrayal")
t.check("Vicious Betrayal: Villain +3", g.eff_strength(v) == s0 + 3)

# --- Tamatoa - So Shiny!: +1 lore per item -----------------------------------
g = fresh()
tam = put(g, "Tamatoa - So Shiny!", 0)
b = g.eff_lore(tam)
put_item(g, "Dinglehopper", 0); put_item(g, "Frying Pan", 0)
t.check("Tamatoa: +1 lore per item", g.eff_lore(tam) == b + 2)

# --- Mulan - Imperial Soldier ----------------------------------------------
g = fresh()
mu = put(g, "Mulan - Imperial Soldier", 0)
pal = put(g, "Hades - King of Olympus", 0)
lb = g.eff_lore(pal); ml = g.eff_lore(mu)
victim = put(g, "Timon - Grub Rustler", 1, exerted=True)
challenge(g, mu, victim)
t.check("Mulan IS: other characters +1 lore, not herself",
        g.eff_lore(pal) == lb + 1 and g.eff_lore(mu) == ml)

# --- Scar - Shameless Firebrand ----------------------------------------------
g = fresh(); ink(g, 0, 9)
cheapx = put(g, "Timon - Grub Rustler", 0, exerted=True)
dear = put(g, "Hades - King of Olympus", 0, exerted=True)
play(g, "Scar - Shameless Firebrand")
t.check("Scar SF: readies cost<=3 only, no quest",
        not cheapx.exerted and dear.exerted and not can_quest(g, cheapx))

t.done()
