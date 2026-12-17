"""Forced-scenario tests for Set 10, plus the engine pieces it needs:
effect-exert watchers, per-turn draw counting, location-granted abilities.

Run:  python3 test/test_set10.py
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import itertools
import json
import random
import traceback

from lorcana.cards import CardDB
from lorcana.engine import Game, CharInPlay, LocInPlay, ItemInPlay
from lorcana import abilities, schema

db, C, FILLER = cards("core")


import sys, os  # noqa: E401
sys.path.insert(0, os.path.join(_ROOT, "tools"))
from list_unimplemented import is_covered  # noqa: E402

raw = raw_cards()
s10 = [n for n, r in raw.items() if r.get("Set") == "10" and db.get(n)]
missing = [n for n in s10 if not is_covered(db.get(n))]
check("all Set 10 cards implemented", not missing, missing[:5])

# --- Grimorum Arcanorum: opposing characters becoming exerted ---------------
g = fresh(); ink(g, 0, 1)
put_item(g, "Grimorum Arcanorum", 0)
put(g, "Tod - Clever Fox", 1); put(g, "Angel - Siren Singer", 1)
play(g, "Swooping Strike")
check("Grimorum: +1 lore when an opposing character is exerted", g.players[0].lore == 1)
g = fresh(); ink(g, 0, 7)
put_item(g, "Grimorum Arcanorum", 0)
put(g, "Tod - Clever Fox", 1); put(g, "Angel - Siren Singer", 1, exerted=True)
play(g, "Demona - Scourge of the Wyvern Clan")
check("Grimorum: hand-coded Demona exerting all counts only ready ones", g.players[0].lore == 1)
g = fresh()
gr = put_item(g, "Grimorum Arcanorum", 0)
dem = put(g, "Demona - Imperious Spellcaster", 0, turn=10)
check("Grimorum: Demona gains Rush", g.has_rush(dem))

# --- Ink Amplifier: opponent's second draw ------------------------------------
g = fresh(active=0)
put_item(g, "Ink Amplifier", 1)
g.turn_draws = 0
g.draw(0, 1)
check("Ink Amplifier: no trigger on first draw", g.players[1].ink_total == 0)
g.draw(0, 1)
check("Ink Amplifier: second draw -> opponent inks", g.players[1].ink_total == 1)
g.draw(0, 1)
check("Ink Amplifier: only the second", g.players[1].ink_total == 1)

# --- The Great Illuminary: location-granted activated ability -----------------
g = fresh()
gi = put_loc(g, "The Great Illuminary - Abandoned Laboratory", 0)
ch = put(g, "Tod - Clever Fox", 0); ch.location = gi.uid
acts = [a for a in g.legal_actions() if a[0] == "activate" and a[1] == "schema_here"]
check("Great Illuminary: exert-to-draw offered here", len(acts) == 1)
h = len(g.players[0].hand)
g.apply(acts[0])
check("Great Illuminary: exerts and draws", ch.exerted and len(g.players[0].hand) == h + 1)

# --- Daisy Duck - Paranormal Investigator ---------------------------------------
g = fresh(active=1)
put(g, "Daisy Duck - Paranormal Investigator", 0, exerted=True)
g.players[1].hand = [C("Tod - Clever Fox")]
r = g.players[1].ink_ready
g.apply(("ink", "Tod - Clever Fox"))
check("Daisy PI: opponent's inked card enters exerted", g.players[1].ink_ready == r
      and g.players[1].ink_total == 1)

# --- Boost / cards under --------------------------------------------------------
g = fresh(); ink(g, 0, 3)
sim = put(g, "Simba - King in the Making", 0)
g.players[0].deck = list(FILLER[:5]) + [C("Angel - Siren Singer"), C("Tod - Clever Fox")]
g.apply(("boost", "char", sim.uid))
ang = mine(g, "Angel")
check("Simba: card under -> reveal and play a character exerted", ang and ang[0].exerted)

g = fresh(); ink(g, 0, 6)
put(g, "Scrooge McDuck - Cavern Prospector", 0)
g.players[0].hand = [C("Merlin - Completing His Research")]
g.apply(plays(g, "Merlin - Completing His Research")[0])
mer = mine(g, "Merlin")[0]
check("Scrooge CP: Boost character played gets a card under", len(mer.boosted) == 1)

g = fresh()
web = put(g, "Webby Vanderquack - Knowledge Seeker", 0)
check("Webby: 1 Lore with nothing under", g.eff_lore(web) == 1)
k = put(g, "Kristoff - Mining the Ruins", 0); k.boosted.append(C("Tod - Clever Fox"))
check("Webby: +1 Lore with a card under something", g.eff_lore(web) == 2)
t = g.players[0].ink_total
g.apply(("quest", k.uid))
check("Kristoff: quest with a card under -> ink", g.players[0].ink_total == t + 1)

g = fresh(); ink(g, 0, 3)
fg = put(g, "Fairy Godmother - Magical Benefactor", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.players[1].deck = list(FILLER[:5]) + [C("Speaker Stack")]
g.apply(("boost", "char", fg.uid))
check("Fairy Godmother: card under -> banish; they play their revealed item",
      foe.uid not in g.chars and any(i.card.name == "Speaker Stack" for i in g.items[1]))

g = fresh(); ink(g, 0, 2)
mag = put(g, "Magica De Spell - Spiteful Sorceress", 0)
kr = put(g, "Kristoff - Mining the Ruins", 0); kr.damage = 1
foe = put(g, "Tod - Clever Fox", 1)
g.apply(("boost", "char", kr.uid))
check("Magica SS: card under -> move 1 damage", kr.damage == 0 and foe.damage == 1)

# --- banish-in-challenge watchers --------------------------------------------------
g = fresh()
put(g, "Minnie Mouse - Amethyst Champion", 0)
hk = put(g, "The Horned King - Wicked Ruler", 0)
ally = put(g, "Merlin - Completing His Research", 0, exerted=True)   # Amethyst, cost 2
g.players[0].hand = []
g.active = 1
att = put(g, "Prince Phillip - Vanquisher of Foes", 1)
h = len(g.players[0].hand)
g.apply(("challenge", att.uid, "char", ally.uid))
check("Minnie AC: other Amethyst banished in a challenge -> draw", len(g.players[0].hand) >= h + 1)
g = fresh()
nibs = put(g, "Nibs - Lost Boy", 0, exerted=True)
g.active = 1
att = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.apply(("challenge", att.uid, "char", nibs.uid))
check("Nibs: back to hand after a challenge banish", any(c.name.startswith("Nibs") for c in g.players[0].hand))

# --- misc --------------------------------------------------------------------------
g = fresh(); ink(g, 0, 4)
a = put(g, "Tod - Clever Fox", 0); a.damage = 1
b = put(g, "Angel - Siren Singer", 1); b.damage = 1
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1); foe.damage = 4
play(g, "Can't Hold It Back Anymore")
check("Can't Hold It Back: exert + gather all damage", foe.uid not in g.chars
      and a.damage == 0 and b.damage == 0)

g = fresh(); ink(g, 0, 3)
weak = put(g, "Angel - Siren Singer", 1)
play(g, "Fragile as a Flower")
g.end_turn()
check("Fragile as a Flower: exerted cost<=2 stays exerted", weak.exerted)

g = fresh(); ink(g, 0, 4)
g.players[0].hand = [C("Tod - Clever Fox")]
g.players[1].hand = [C("Tod - Clever Fox")] * 5
put(g, "Higgins - Undercover Officer", 0)
play(g, "Search for Clues")
check("Search for Clues: most-cards player discards 2; Detective -> +1 lore",
      len(g.players[1].hand) == 3 and g.players[0].lore == 1)

g = fresh()
put_item(g, "Munchings and Crunchings", 0)
check("Munchings: Gurgi 1 cheaper", g.play_cost(0, C("Gurgi - Apple Lover")) == 1)

g = fresh(); ink(g, 0, 1)
fz = put_loc(g, "Duckburg - Funso's Funzone", 0)
q = put(g, "Tod - Clever Fox", 0); q.location = fz.uid
g.apply(("quest", q.uid))
check("Funzone: quest here -> next character 2 cheaper", g.play_cost(0, C("Tod - Clever Fox")) == 1)

g = fresh(); ink(g, 0, 8)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Goofy - Galumphing Gumshoe")
g.end_turn()
check("Goofy GG: -1 Str lasts through their turn", g.eff_strength(foe) == 5)

g = fresh()
hc = put(g, "The Horned King - Triumphant Ghoul", 0)
check("Horned King TG: base lore", g.eff_lore(hc) == 1)
g.players[1].discard = [C("Tod - Clever Fox")]
g.players[1].discard.pop()
check("Horned King TG: +2 once a card left a discard", g.eff_lore(hc) == 3)

g = fresh(); ink(g, 0, 5)
g.players[0].discard = [C("Lexington - Fearless Flier"), C("Goliath - Clan Leader")]
play(g, "Coldstone - Reincarnated Cyborg")
check("Coldstone: 2 Gargoyles in discard -> +2 lore", g.players[0].lore == 2)

g = fresh(); ink(g, 0, 4)
mine0 = put(g, "Tod - Clever Fox", 0, exerted=True)
g.players[0].hand = [C("Olaf - Helping Hand")]
g.apply(plays(g, "Olaf - Helping Hand")[0])
olaf = mine(g, "Olaf")[0]
g.chars.pop(olaf.uid); schema.dispatch_leave_play(g, olaf)
check("Olaf: leaves play -> returns an exerted character", mine0.uid not in g.chars)

g = fresh(); ink(g, 0, 4)
g.players[0].deck = list(FILLER[:2]) + [C("Speaker Stack"), C("Tod - Clever Fox"), C("Angel - Siren Singer"), C("Strike a Good Match")]
play(g, "Might Solve a Mystery")
check("Might Solve a Mystery: a character and an item", sum(c.is_character for c in g.players[0].hand) == 1
      and sum(c.is_item for c in g.players[0].hand) == 1)

g = fresh(); ink(g, 0, 4)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Sudden Scare")
check("Sudden Scare: into inkwell + they ink top", foe.uid not in g.chars and g.players[1].ink_total == 2)

g = fresh(); ink(g, 0, 1)
bd = put_item(g, "Detective's Badge", 0)
c0 = put(g, "Tod - Clever Fox", 0)
activate(g, bd)
check("Detective's Badge: Resist +1 and Detective", g.eff_resist(c0) >= 1
      and abilities.has_classification(g, c0, "Detective"))

g = fresh(); ink(g, 0, 2)
loc = put_loc(g, "Central Station - Transportation Hub", 0)
a = put(g, "Tod - Clever Fox", 0); b = put(g, "Angel - Siren Singer", 0)
play(g, "The Game's Afoot!")
check("The Game's Afoot!: 2 move, location Resist +2", a.location == loc.uid and b.location == loc.uid
      and abilities.location_resist(g, loc) >= 2)

g = fresh(); ink(g, 0, 2)
dev = put_item(g, "Ingenious Device", 0)
foe = put(g, "Angel - Siren Singer", 1)
g.players[0].hand = []
activate(g, dev)
check("Ingenious Device: banished on your turn -> 3 damage", foe.uid not in g.chars)

g = fresh(); ink(g, 0, 2)
put(g, "Tod - Clever Fox", 1)
play(g, "The Sword of Hercules")
att = put(g, "Prince Phillip - Vanquisher of Foes", 0)
d = put(g, "Angel - Siren Singer", 1, exerted=True)
g.apply(("challenge", att.uid, "char", d.uid))
check("Sword of Hercules: your banish in a challenge -> +1 lore", g.players[0].lore == 1)

g = fresh(); ink(g, 0, 8)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.players[0].deck = list(FILLER[:5]) + [C("Intimidation Tactics")] * 3
g.players[1].deck = list(FILLER[:5]) + [C("Intimidation Tactics")] * 3
play(g, "The Headless Horseman - Cursed Rider")
check("Headless Horseman: 2 damage per action discarded (6 actions -> banish)", foe.uid not in g.chars)

# --- full smoke: Sets 10-14 ----------------------------------------------------
from lorcana.cli import run_game, make_policy
inks = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]
pool = [n for n, r in raw.items() if r.get("Set") in ("10", "11", "12", "13", "14") and db.get(n)]


def deck(a, b, rng):
    cards = [db.get(n) for n in pool if db.get(n).ink_types <= {a, b}]
    d = []
    while len(d) < 60:
        rng.shuffle(cards)
        d += cards
    return d[:60]


pols = [make_policy("greedy", 0, seed=1), make_policy("random", 0, seed=2)]
crashes = []
pairs = list(itertools.combinations(inks, 2))
for i, (pa, pb) in enumerate(itertools.product(pairs, pairs)):
    for s in range(2):
        rng = random.Random(i * 10 + s)
        try:
            run_game(deck(*pa, rng), deck(*pb, rng), pols[s], pols[1 - s], seed=i * 10 + s)
        except Exception as e:  # noqa: BLE001
            crashes.append(f"{pa} v {pb}: {type(e).__name__}: {e} @ {traceback.format_exc().splitlines()[-3].strip()}")
check("Sets 10-14 smoke: no crashes", not crashes, crashes[:3])


# --- Hercules - Mighty Leader: the challenger is not "being challenged" -----
# Whispers in the Well release notes: he can't be dealt damage when he's
# challenging (or outside a challenge), only while he's being challenged.
# EVER VALIANT gives the same to your other Heroes while he's exerted. Before
# Dec 17 the engine dealt him (and them) damage when they challenged.
HERC = "Hercules - Mighty Leader"
BULL = "Taurus Bulba - Steerminator"        # 5/3, no abilities

g = fresh()
h = put(g, HERC, 0)
d = put(g, BULL, 1, exerted=True)
challenge(g, h, d)
check("Hercules challenges: no damage to him", h.damage == 0 and alive(g, h),
      (h.damage, alive(g, h)))
check("Hercules challenges: the defender takes 5", not alive(g, d))

g = fresh(active=1)
h = put(g, HERC, 0, exerted=True)
a = put(g, "Fox Xanatos - Charismatic Outlaw", 1)   # 5/6
challenge(g, a, h)
check("Hercules being challenged: he takes damage", not alive(g, h))

g = fresh()
h = put(g, HERC, 0, exerted=True)
hero = put(g, "Dash Parr - Super Speedy", 0)          # Hero, 6/5
other = put(g, BULL, 0)                              # not a Hero
d1 = put(g, BULL, 1, exerted=True)
d2 = put(g, BULL, 1, exerted=True)
challenge(g, hero, d1)
challenge(g, other, d2)
check("EVER VALIANT: a Hero challenging takes no damage", hero.damage == 0,
      hero.damage)
check("EVER VALIANT: a non-Hero challenging still takes damage",
      not alive(g, other))

g = fresh()
put(g, HERC, 0)                                      # ready: no EVER VALIANT
hero = put(g, "Dash Parr - Super Speedy", 0)
d1 = put(g, BULL, 1, exerted=True)
challenge(g, hero, d1)
check("EVER VALIANT needs Hercules exerted", hero.damage == 5, hero.damage)

from lorcana.policies import greedy_policy  # noqa: E402
g = fresh()
h = put(g, HERC, 0)
d = put(g, BULL, 1, exerted=True)
a = greedy_policy(g, random.Random(1), epsilon=0)
check("greedy: Hercules challenges a 5-Strength character he can banish",
      a[0] == "challenge" and a[1] == h.uid, a)

done()
