"""Forced-scenario tests for Set 12 plus the healing-trigger plumbing
(Game.remove_damage) that older healing code now goes through.

Run:  python3 test/test_set12.py
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
import itertools
import json
import random
import traceback

from lorcana.cards import CardDB
from lorcana.engine import Game, CharInPlay, LocInPlay, ItemInPlay
from lorcana import abilities, schema

DBPATH = "card_lists/master_list-core.json"
db = CardDB(DBPATH)
C = lambda n: db.get(n)
FILLER = [C("Tod - Clever Fox")] * 30
PASS, FAIL = 0, []


def check(name, cond, info=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} {info}")


def fresh(active=0):
    g = Game(FILLER, FILLER, seed=1)
    g.turn = 10
    g.active = active
    for p in (0, 1):
        g.players[p].deck = list(FILLER[:20])
        g.players[p].hand = []
    return g


def put(g, name, owner, exerted=False, turn=1):
    ch = CharInPlay(g.next_uid(), C(name), owner, turn, exerted)
    g.chars[ch.uid] = ch
    return ch


def put_loc(g, name, owner):
    l = LocInPlay(g.next_uid(), C(name), owner)
    g.locs[l.uid] = l
    return l


def put_item(g, name, owner):
    it = ItemInPlay(g.next_uid(), C(name), owner, 1)
    g.items[owner].append(it)
    return it


def ink(g, p, n, drops=0):
    g.players[p].ink_total = n
    g.players[p].ink_well = n
    g.players[p].ink_drops = drops


def plays(g, name):
    return [a for a in g.legal_actions() if a[0] == "play" and a[1] == name]


def play(g, name, p=0, pick=0):
    g.players[p].hand.append(C(name))
    acts = plays(g, name)
    assert acts, f"{name} not playable"
    g.apply(acts[pick])


def activate(g, obj):
    acts = [a for a in g.legal_actions() if a[0] == "activate" and a[2] == obj.uid]
    if acts:
        g.apply(acts[0])
    return bool(acts)


def mine(g, base, p=0):
    return [c for c in g.my_chars(p) if c.card.base_name == base]



import sys, os  # noqa: E401
sys.path.insert(0, os.path.join(_ROOT, "tools"))
from list_unimplemented import is_covered  # noqa: E402

raw = json.load(open(DBPATH))
s12 = [n for n, r in raw.items() if r.get("Set") == "12" and db.get(n)]
missing = [n for n in s12 if not is_covered(db.get(n))]
check("all Set 12 cards implemented", not missing, missing[:5])

# --- healing triggers, including older hand-coded healing ------------------
g = fresh(); ink(g, 0, 6)
isa = put(g, "Isabela Madrigal - Caring Cultivator", 0)
pepa = put(g, "Pepa Madrigal - Calm Before the Storm", 0)
hurt = put(g, "Prince Phillip - Vanquisher of Foes", 0); hurt.damage = 3
h = len(g.players[0].hand)
play(g, "Ohana Means Family")
check("Ohana Means Family (hand-coded) fires heal triggers: lore per damage + Pepa draw",
      hurt.damage == 0 and g.players[0].lore == 3 and len(g.players[0].hand) == h + 3 + 1)
check("healed flag set", ("healed", 0) in g.turn_flags)

g = fresh(); ink(g, 0, 3)
alma = put(g, "Alma Madrigal - Keeper of the Flame", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
hurt = put(g, "Tod - Clever Fox", 0); hurt.damage = 1
play(g, "Isabela Madrigal - Such a Lovely Voice")
check("Isabela SLV: no lore before healing", g.players[0].lore == 0)
g.remove_damage(hurt, 1)
check("Alma KotF: heal -> exert opposing", foe.exerted)
g.players[0].hand = [C("Isabela Madrigal - Such a Lovely Voice")]; ink(g, 0, 3)
g.apply(plays(g, "Isabela Madrigal - Such a Lovely Voice")[0])
check("Isabela SLV: +1 lore after healing this turn", g.players[0].lore == 1)

g = fresh(); ink(g, 0, 5)
bruno = put(g, "Bruno Madrigal - Oasis Oracle", 0)
hurt = put(g, "Tod - Clever Fox", 0); hurt.damage = 1
h = len(g.players[0].hand)
g.remove_damage(hurt, 1)
check("Bruno OO: heal -> dig 2, take 1 (once/turn)", len(g.players[0].hand) == h + 1)

g = fresh(); ink(g, 0, 4)
casa = put_loc(g, "Casa Madrigal - Courtyard", 0); casa.damage = 3
q = put(g, "Prince Phillip - Vanquisher of Foes", 0); q.damage = 2; q.location = casa.uid
g.apply(("quest", q.uid))
check("Casa Madrigal: heals quester and itself", q.damage == 0 and casa.damage == 1)

g = fresh()
put(g, "Julieta Madrigal - Caring Baker", 0)
put_item(g, "Julieta's Arepas", 0)
hurt = put(g, "Prince Phillip - Vanquisher of Foes", 0); hurt.damage = 3
g.active = 1; g.end_turn()
check("Julieta's Arepas: start of turn heals 2", hurt.damage == 1)
ar = g.items[0][0]
check("Arepas: +1 lore after healing", activate(g, ar) and g.players[0].lore == 1)

g = fresh(); ink(g, 0, 6)
isp = put(g, "Isabela Madrigal - Perfectly in Control", 0)
other = put(g, "Tod - Clever Fox", 0); other.damage = 1
g.apply(("quest", isp.uid))
check("Isabela PiC: moves all damage onto herself", other.damage == 0 and isp.damage == 1)
g.apply(("pass",))
check("Isabela PiC SELF-CARE: removes it at end of turn", isp.damage == 0)

g = fresh(); ink(g, 0, 2)
ped = None
play(g, "Pedro Madrigal - Family Patriarch")
ped = mine(g, "Pedro Madrigal")[0]
check("Pedro: enters with 1 damage (no other Madrigal)", ped.damage == 1)
g = fresh(); ink(g, 0, 2)
put(g, "Julieta Madrigal - Caring Baker", 0)
play(g, "Pedro Madrigal - Family Patriarch")
check("Pedro: heals himself with another Madrigal", mine(g, "Pedro Madrigal")[0].damage == 0)

g = fresh(); ink(g, 0, 3)
a = put(g, "Tod - Clever Fox", 0)
play(g, "Pepa Madrigal - Calm Before the Storm")
check("Pepa: 1 damage to each other character", a.damage == 1)

# --- moving damage off a character counts as removing it -------------------
g = fresh(); ink(g, 0, 2)
cult = put(g, "Isabela Madrigal - Caring Cultivator", 0)
src = put(g, "Prince Phillip - Vanquisher of Foes", 0); src.damage = 3
foe = put(g, "Higgins - Undercover Officer", 1)
play(g, "Mim's Malice")
check("Mim's Malice: move counts as removal (+1 lore per damage)",
      src.damage == 0 and g.players[0].lore == 3 and foe.uid not in g.chars)
g = fresh(); ink(g, 0, 6)
pepa = put(g, "Pepa Madrigal - Calm Before the Storm", 0)
other = put(g, "Tod - Clever Fox", 0); other.damage = 1
h = len(g.players[0].hand)
play(g, "Isabela Madrigal - Perfectly in Control")
check("Isabela PiC moving damage onto herself fires Pepa's draw",
      other.damage == 0 and len(g.players[0].hand) == h + 1)
g = fresh()
mir = put(g, "Mirabel Madrigal - Family Guardian", 0)
gol = put(g, "Goliath - Transformed Warrior", 0, exerted=True); gol.damage = 3
put(g, "Tod - Clever Fox", 1)
g.players[0].hand = [C("Tod - Clever Fox")]
activate(g, gol)                     # no exert cost: usable while exerted
check("Goliath TW: damage moved off him counts (Mirabel readies him)",
      gol.damage == 1 and not gol.exerted)
g = fresh()
cult = put(g, "Isabela Madrigal - Caring Cultivator", 0)
a1 = put(g, "Tod - Clever Fox", 0); a1.damage = 2
a2 = put(g, "Prince Phillip - Vanquisher of Foes", 0)
g.move_damage(a1, a2, 2)
check("Game.move_damage between your own characters: removal fires, no Resist",
      a1.damage == 0 and a2.damage == 2 and g.players[0].lore == 2)

# --- other mechanics -----------------------------------------------------------
g = fresh()
mj = put(g, "Monterey Jack - Hypnotized by Cheese", 0)
check("Monterey Jack: can't quest without a 4-Willpower character",
      not any(a[0] == "quest" and a[1] == mj.uid for a in g.legal_actions()))
put(g, "Prince Phillip - Vanquisher of Foes", 0)
check("Monterey Jack: quests with one", any(a[0] == "quest" and a[1] == mj.uid for a in g.legal_actions()))

g = fresh()
put(g, "Bo Peep - Caring Shepherd", 0)
w = put(g, "Woody - Jungle Guide", 0)
check("Bo Peep: Woody gains Bodyguard", g.has_bodyguard(w))

g = fresh(); ink(g, 0, 4)
dash = None
play(g, "Dash Parr - Lava Runner")
dash = mine(g, "Dash Parr")[0]
check("Dash Parr LR: quests the turn he's played", any(a[0] == "quest" and a[1] == dash.uid
                                                      for a in g.legal_actions()))

g = fresh(); ink(g, 0, 5)
put(g, "Tod - Clever Fox", 0, exerted=True)
mo = None
play(g, "Mor'du - Savage Cursed Prince")
mo = mine(g, "Mor'du")[0]
t = mine(g, "Tod")[0]
g.end_turn(); g.end_turn()
check("Mor'du: others don't ready", t.exerted and not mo.exerted)

g = fresh()
dop = put(g, "Dopey - Drawn to Music", 0)
g.players[0].hand = [C("Strike a Good Match")]
check("Dopey: can't sing", not any(a[0] == "sing" for a in g.legal_actions()))

g = fresh(); ink(g, 0, 3)
hh = None
g.players[0].hand = [C("Hamish, Hubert & Harris - Making Mischief")]
opts = plays(g, "Hamish, Hubert & Harris - Making Mischief")
check("HH&H: may enter play exerted", len(opts) == 2)
g.apply([a for a in opts if dict(a[2]).get("exerted")][0])
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1, exerted=True)
g.apply(("pass",))
check("HH&H CLEVER TRAP: exerted foe won't ready", foe.exerted)

g = fresh(); ink(g, 0, 4)
ring = put_loc(g, "Ring of Stones - Place of Legends", 0)
ex = put(g, "Tod - Clever Fox", 0, exerted=True)
g.players[0].ink_well = 0
mv = [a for a in g.legal_actions() if a[0] == "move" and a[1] == ex.uid]
check("Ring of Stones: exerted characters move free", len(mv) == 1)
g.apply(mv[0])
check("Ring of Stones: +1 lore on move", g.players[0].lore == 1)

g = fresh()
andy = put_loc(g, "Andy's Room - Home Base", 0)
w = put(g, "Woody - Jungle Guide", 0); w.location = andy.uid
check("Andy's Room: alone -> +2 Will, +1 Lore", g.eff_willpower(w) == C("Woody - Jungle Guide").willpower + 2
      and g.eff_lore(w) == C("Woody - Jungle Guide").lore + 1)
x = put(g, "Tod - Clever Fox", 0); x.location = andy.uid
check("Andy's Room: not with 2 here", g.eff_lore(w) == C("Woody - Jungle Guide").lore)

g = fresh(); ink(g, 0, 3)
it = put_item(g, "Club Door", 1)
loc = put_loc(g, "Ring of Stones - Place of Legends", 1)
small = put(g, "Angel - Siren Singer", 0)              # cost 2
big = put(g, "Tod - Clever Fox", 0)                   # cost 3
check("Club Door: cost<=2 can't challenge locations",
      not any(a[0] == "challenge" and a[1] == small.uid and a[2] == "loc" for a in g.legal_actions())
      and any(a[0] == "challenge" and a[1] == big.uid and a[2] == "loc" for a in g.legal_actions()))

g = fresh(); ink(g, 0, 3)
base = put(g, "Judy Hopps - Helpful Officer", 0)
g.players[0].discard = [C("Judy Hopps - Always Vigilant")]
play(g, "Metamorphosis")
check("Metamorphosis: shifts from discard for free", base.card.name == "Judy Hopps - Always Vigilant")

g = fresh(); ink(g, 0, 4)
h = put(g, "Woody - Jungle Guide", 0, exerted=True)
play(g, "Super Relocation Program")
check("Super Relocation Program: returns a Hero, draws 2", h.uid not in g.chars
      and len(g.players[0].hand) == 3)

g = fresh(); ink(g, 0, 5)
put(g, "Doc - Taking Notes", 0); put(g, "Dopey - Drawn to Music", 0)
g.players[0].deck = list(FILLER[:5]) + [C("Snow White - Merry as the Morning")] + list(FILLER[:5])
play(g, "Don't Be Nervous")
check("Don't Be Nervous: tutors a Princess, draws 2 + 2 lore",
      any(c.name.startswith("Snow White") for c in g.players[0].hand) and g.players[0].lore == 2)

g = fresh(); ink(g, 0, 3)
put(g, "Gadget Hackwrench - Resourceful Mechanic", 0)
sup = put(g, "Judy Hopps - Day Camp Instructor", 0)
check("Gadget RM: Support characters +1 Lore", g.eff_lore(sup) == 2)

g = fresh(); ink(g, 0, 5)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.players[0].discard = list(FILLER[:2])
g.players[0].hand = [C("Escape Plan")]
check("Escape Plan: unplayable without 2 discards", not plays(g, "Escape Plan"))
g.turn_discards[0] = 2
mine0 = put(g, "Tod - Clever Fox", 0)
g.apply(plays(g, "Escape Plan")[0])
check("Escape Plan: characters into inkwells", foe.uid not in g.chars and mine0.uid not in g.chars
      and g.players[1].ink_total == 1)

g = fresh(); ink(g, 0, 2)
put(g, "Woody - Jungle Guide", 0)
play(g, "Super Suit")
check("Super Suit: +1 lore with a Hero", g.players[0].lore == 1)

g = fresh()
put(g, "Fergus - Outpost Builder", 0)
fg = mine(g, "Fergus")[0]
g.players[0].hand = [C("Ring of Stones - Place of Legends")]
g.apply(("quest", fg.uid))
check("Fergus: exerting plays a location free", len(list(g.my_locs(0))) == 1)

g = fresh()
put(g, "Snow White - Merry as the Morning", 0, exerted=True)
sw = mine(g, "Snow White")[0]
g.active = 1
att = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.apply(("challenge", att.uid, "char", sw.uid))
check("Snow White: banished in a challenge on their turn -> back to hand",
      any(c.name.startswith("Snow White") for c in g.players[0].hand))

# --- full smoke: Sets 12-14 in real games ------------------------------------
from lorcana.cli import run_game, make_policy
inks = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]
pool = [n for n, r in raw.items() if r.get("Set") in ("12", "13", "14") and db.get(n)]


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
check("Sets 12-14 smoke: no crashes", not crashes, crashes[:3])

print(f"PASS {PASS}  FAIL {len(FAIL)}")
for f in FAIL:
    print("  FAIL:", f)
