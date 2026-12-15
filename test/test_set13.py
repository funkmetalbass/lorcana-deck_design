"""Forced-scenario tests for Set 13 (Attack of the Vine!) plus the engine
fixes made alongside it (stale card names, discard tracking).

Run:  python3 test/test_set13.py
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
s13 = [n for n, r in raw.items() if r.get("Set") == "13" and db.get(n)]
missing = [n for n in s13 if not is_covered(db.get(n))]
check("all Set 13 cards implemented", not missing, missing[:5])

# --- stale-name fixes ---------------------------------------------------------
g = fresh()
wp = put(g, "Winnie the Pooh & Piglet - Hunny Mages", 0)       # Amethyst;Sapphire
check("Hunny Mages: +1 Lore per ink type (2 inks)", g.eff_lore(wp) == 2 and g.eff_strength(wp) == 3)
put(g, "Tod - Clever Fox", 0)                                   # Emerald
check("Hunny Mages: 3 inks -> 3 Lore", g.eff_lore(wp) == 3)
g = fresh()
arch = put(g, "Winnie the Pooh - Hunny Archmage", 0)
put(g, "Lumpy - Hunny Druid", 0); put(g, "Winnie the Pooh & Piglet - Hunny Mages", 0)
check("Hunny Archmage: +2 Lore with 2 other Hunny", g.eff_lore(arch) == 3)
g = fresh(); ink(g, 0, 2)
book = put_item(g, "Big Book of Hunny", 0)
check("Big Book of Hunny activation offered", any(a[0] == "activate" and a[2] == book.uid
                                                for a in g.legal_actions()))
g = fresh(); ink(g, 0, 2)
play(g, "Strike a Good Match")
check("Strike a Good Match resolves once (draw 2, discard 1)", len(g.players[0].hand) == 1
      and len(g.players[0].discard) == 2)

# --- Shift family ---------------------------------------------------------------
g = fresh(); ink(g, 0, 3)
mad = put(g, "Antonio Madrigal - Animal Doctor", 0)
g.players[0].hand = [C("The Madrigal Family - Every Generation")]
sh = [a for a in plays(g, "The Madrigal Family - Every Generation") if dict(a[2]).get("shift")]
check("Madrigal Shift onto any Madrigal", len(sh) == 1)
g = fresh(); ink(g, 0, 7)
put(g, "Heihei - Created by the Vine", 0)
g.players[0].hand = [C("The Vine - Towering Stalk")]
check("Floodborn Shift 7 onto a Floodborn", any(dict(a[2]).get("shift") for a in plays(g, "The Vine - Towering Stalk")))
g = fresh(); ink(g, 0, 5)
pot = put_item(g, "Potato", 0)
g.players[0].hand = [C("Posey - Vampire Potato")]
sh = [a for a in plays(g, "Posey - Vampire Potato") if dict(a[2]).get("shift_item")]
check("Potato Shift onto an item named Potato", len(sh) == 1)
g.apply(sh[0])
check("Posey: item under her, in play", pot not in g.items[0] and mine(g, "Posey")
      and mine(g, "Posey")[0].under)
g = fresh(); ink(g, 0, 4)
morph = put(g, "Morph - Little Imitator", 0)
g.players[0].hand = [C("Judy Hopps - Always Vigilant")]       # Shift 2 onto a Judy
check("Morph accepts any Shift", any(dict(a[2]).get("shift") == morph.uid
                                     for a in plays(g, "Judy Hopps - Always Vigilant")))
g = fresh(); ink(g, 0, 2)
belle = put(g, "Belle - Always Reading", 0)
g.players[0].hand = [C("Belle - Exceptional Writer")]         # Shift 3
sh = [a for a in plays(g, "Belle - Exceptional Writer") if dict(a[2]).get("shift")]
check("Belle AR: shift onto her costs 1 less", len(sh) == 1)
g.apply(sh[0])
check("Belle AR: paid 2", g.players[0].ink_ready == 0)
g = fresh(); ink(g, 0, 3)
mi = put(g, "Mrs. Incredible - Created by the Vine", 0)
judy = put(g, "Judy Hopps - Helpful Officer", 0)
g.apply(("quest", mi.uid))
check("Mrs. Incredible: next shift 1 less", g.shift_price(0, C("Judy Hopps - Always Vigilant"), {"shift": judy.uid}) == 1)
g = fresh(); ink(g, 0, 0)
put(g, "Maleficent - Mistress of All Evil", 0) if C("Maleficent - Mistress of All Evil") else put(g, "Morph - Little Imitator", 0)
g.players[0].discard = [C("Tod - Clever Fox")] * 5
g.players[0].hand = [C("Maleficent & Diablo - Evil Incarnate")]
alt = [a for a in plays(g, "Maleficent & Diablo - Evil Incarnate") if dict(a[2]).get("alt_shift")]
check("M&D FOOLS!: free shift by bottoming 5 characters", len(alt) >= 1)
if alt:
    g.apply(alt[0])
    check("M&D FOOLS!: discard bottomed", not g.players[0].discard and mine(g, "Maleficent & Diablo"))
def shift_onto(g, card_name, base):
    g.players[0].hand = [C(card_name)]
    sh = [a for a in plays(g, card_name) if dict(a[2]).get("shift") == base.uid]
    assert sh, f"no shift of {card_name}"
    g.apply(sh[0])


g = fresh(); ink(g, 0, 4)
gw = put(g, "Grandma Wu - Wise Grandmother", 0)
shift_onto(g, "Grandma Wu - Fierce Red Panda", gw)
check("Grandma Wu: shifted onto -> +1 lore", g.players[0].lore == 1)
g = fresh(); ink(g, 0, 3)
mso = put(g, "Meilin Lee - Superficially Obedient", 0)
shift_onto(g, "Meilin Lee - Popular Red Panda", mso)
check("Meilin Lee SO: shifted onto -> Evasive", g.has_evasive(mso))
g = fresh(); ink(g, 0, 7)
ml = put(g, "Ming Lee - Overprotective Parent", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1, exerted=True)
shift_onto(g, "Ming Lee - Giant Red Panda", ml)
g.end_turn()
check("Ming Lee OP: shifted onto -> exerted foe won't ready", foe.exerted)

# --- healing ----------------------------------------------------------------
g = fresh(); ink(g, 0, 5)
mir = put(g, "Mirabel Madrigal - Family Guardian", 0)
fam = put(g, "The Madrigal Family - Every Generation", 0)
hurt = put(g, "Prince Phillip - Vanquisher of Foes", 0, exerted=True); hurt.damage = 3
t = g.players[0].ink_total
play(g, "Antonio Madrigal - Animal Doctor")
check("Antonio: heals 3 and inks", hurt.damage == 0 and g.players[0].ink_total >= t + 1)
check("Madrigal Family: ink on heal (once)", g.players[0].ink_total == t + 2)
check("Mirabel: healed character readied, locked", not hurt.exerted
      and not any(a[0] == "quest" and a[1] == hurt.uid for a in g.legal_actions()))
g = fresh(); ink(g, 0, 5)
a = put(g, "Tod - Clever Fox", 0); a.damage = 1
b = put(g, "Prince Phillip - Vanquisher of Foes", 0); b.damage = 4
play(g, "I'm Never Not by Your Side")
check("I'm Never Not: heal 4 total, +4 lore", b.damage == 0 and g.players[0].lore == 4)

# --- Floodborn ----------------------------------------------------------------
g = fresh()
urs = put(g, "Ursula - Created by the Vine", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.apply(("quest", urs.uid))
check("Ursula CbtV: Floodborn quest -> -1 Str", g.eff_strength(foe) == 5)
g = fresh()
rh = put(g, "Robin Hood - Created by the Vine", 0)
hh = put(g, "Heihei - Created by the Vine", 0)
check("Robin Hood: Floodborn gain Alert", abilities.has_alert(g, hh) and abilities.has_alert(g, rh))
g = fresh()
vine = put(g, "The Vine - Towering Stalk", 0)
hh = put(g, "Heihei - Created by the Vine", 0, exerted=True)
check("The Vine SATURATE: exerted Floodborn gain Bodyguard", g.has_bodyguard(hh))
g.active = 1
att = put(g, "Prince Phillip - Vanquisher of Foes", 1)
f2 = put(g, "Tod - Clever Fox", 1)
g.apply(("challenge", att.uid, "char", hh.uid))
check("The Vine HOSTILE SWARM: 1 damage to each opposing", f2.damage == 1 or f2.uid not in g.chars)
g = fresh(); ink(g, 0, 6)
hh = put(g, "Heihei - Created by the Vine", 0)
foe = put(g, "Tod - Clever Fox", 1)
play(g, "Attack of the Vine!")
check("Attack of the Vine!: Resist +2 & challenge ready", g.eff_resist(hh) >= 2
      and any(a[0] == "challenge" and a[1] == hh.uid for a in g.legal_actions()))
g = fresh()
scar = put(g, "Scar - Created by the Vine", 0)
foe = put(g, "Tod - Clever Fox", 1, exerted=True)
g.apply(("challenge", scar.uid, "char", foe.uid))
check("Scar: Floodborn banish in challenge -> +1 lore", g.players[0].lore == 1)
g = fresh(); ink(g, 0, 1)
ve = put_loc(g, "Vine Entrance - Ominous Passageway", 0)
hh = put(g, "Heihei - Created by the Vine", 0)
foe = put(g, "Tod - Clever Fox", 1)
g.apply(("move", hh.uid, ve.uid))
check("Vine Entrance: Floodborn moves here -> 1 damage", foe.damage == 1)

# --- misc characters ------------------------------------------------------------
g = fresh(); ink(g, 0, 5)
hk = put(g, "The Horned King - Merciless Master", 0, exerted=True)
g.players[0].discard = [C("Tod - Clever Fox")]
check("Horned King: play from discard while exerted", ("play_discard", "Tod - Clever Fox") in g.legal_actions())
hk.exerted = False
check("Horned King: not while ready", ("play_discard", "Tod - Clever Fox") not in g.legal_actions())
g = fresh(); ink(g, 0, 0)
mll = put(g, "Meilin Lee - Lead Vocalist", 0)
g.players[0].hand = [C("Strike a Good Match")]
check("Meilin Lee LV: no solo sing", not any(a[0] == "sing" for a in g.legal_actions()))
g = fresh()
boo = put(g, "Boo - In Disguise", 1, exerted=True)
sul = put(g, "Sulley - Strategic Scarer", 1, exerted=True)
att = put(g, "Prince Phillip - Vanquisher of Foes", 0)
check("Boo ID: can't be challenged with exerted Sulley",
      not any(a[0] == "challenge" and a[3] == boo.uid for a in g.legal_actions()))
g = fresh(); ink(g, 0, 2)
staff = put_item(g, "Powhatan's Staff", 0)
activate(g, staff)
play(g, "Higgins - Undercover Officer")
hg = mine(g, "Higgins")[0]
check("Powhatan's Staff: next character exerted + Bodyguard", hg.exerted and g.has_bodyguard(hg))
g = fresh(); ink(g, 0, 0)
src = put_item(g, "Source of the Vine", 0)
g.active = 1
q = put(g, "Tod - Clever Fox", 1)
g.apply(("quest", q.uid))
check("Source of the Vine: opponent can't pay -> +1 lore", g.players[0].lore == 1)
g = fresh()
abu = put(g, "Abu - Wise Sultan", 0)
g.apply(("quest", abu.uid))
check("Abu: banished after questing", abu.uid not in g.chars and g.players[0].lore == 2)
g = fresh(); ink(g, 0, 4)
put(g, "Tod - Clever Fox", 0); put(g, "Angel - Siren Singer", 0)
play(g, "With a Few Good Friends", pick=0) if plays(g, "With a Few Good Friends") else None
g = fresh(); ink(g, 0, 6)
put(g, "Tod - Clever Fox", 0); put(g, "Angel - Siren Singer", 0)
g.players[0].hand = [C("With a Few Good Friends")]
g.apply(plays(g, "With a Few Good Friends")[0])
check("With a Few Good Friends: draw per ink type", len(g.players[0].hand) == 2)
g = fresh(); ink(g, 0, 3)
t1 = put(g, "Tod - Clever Fox", 1); t2 = put(g, "Tod - All Alone", 1)
mine_t = put(g, "Tod - Clever Fox", 0)
play(g, "One and Only")
check("One and Only: keeps ours, banishes their Tods", mine_t.uid in g.chars
      and t1.uid not in g.chars and t2.uid not in g.chars)
g = fresh(); ink(g, 0, 4)
r = put(g, "Randall Boggs - Scary Smart", 0)
cheap = put(g, "Higgins - Undercover Officer", 0)
t = g.players[0].ink_total
play(g, "Randall Boggs - Scary Smart")
check("Randall: inks your lowest-value character", cheap.uid not in g.chars and g.players[0].ink_total == t + 1)
g = fresh(); ink(g, 0, 5)
g.players[0].deck = list(FILLER[:5]) + [C("Speaker Stack")] * 2 + [C("Tod - Clever Fox")] * 2
foe = put(g, "Angel - Siren Singer", 1)
play(g, "Quackerjack - Loony Toymaker")
check("Quackerjack: 2 items milled -> 2 damage", foe.uid not in g.chars)
g = fresh()
mx = put(g, "Maximus - Relentless Stallion", 0)
foe = put(g, "Tod - Clever Fox", 1)
check("Maximus: no ready-challenge before discarding",
      not any(a[0] == "challenge" and a[1] == mx.uid for a in g.legal_actions()))
g.players[0].hand = [C("Tod - Clever Fox")]
g.discard_card(0, g.players[0].hand.pop())
check("Maximus: discard -> Challenger +2 and challenge ready",
      any(a[0] == "challenge" and a[1] == mx.uid for a in g.legal_actions())
      and abilities.challenger_bonus(g, mx) == 2)
g = fresh()
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
foe.damage = 4
g.players[1].ink_total = 2; g.players[1].ink_well = 2
gb = put(g, "Belle & Beast - Certain as the Sun", 0)
ink(g, 0, 8); g.players[0].ink_well = 0
g.apply(("quest", gb.uid))
check("Belle & Beast: quest readies inkwell", g.players[0].ink_well == 8)
g = fresh(); ink(g, 0, 2)
ch = put_item(g, "Closet Door Portal", 0)
g.players[0].deck = list(FILLER[:5]) + [C("Prince Phillip - Vanquisher of Foes")] * 0 + [C("Angel - Siren Singer")]
t = g.players[0].ink_total
activate(g, ch)
check("Closet Door Portal: plays a cost<=6 card free, goes to inkwell",
      len(list(g.my_chars(0))) == 1 and ch not in g.items[0] and g.players[0].ink_total == t + 1)
g = fresh(); ink(g, 0, 4)
it = put_item(g, "Speaker Stack", 1)
play(g, "Power Surge")
check("Power Surge: each player +2 ink", g.players[0].ink_total == 6 and g.players[1].ink_total == 2)
g = fresh(); ink(g, 0, 3)
play(g, "We've Got a Lot to Do!")
check("We've Got a Lot to Do!: no target -> no crash", True)
g = fresh(); ink(g, 0, 3)
it = put_item(g, "Speaker Stack", 1)
play(g, "We've Got a Lot to Do!")
check("We've Got a Lot to Do!: item into its owner's inkwell", it not in g.items[1] and g.players[1].ink_total == 1)
g = fresh(); ink(g, 0, 1)
hc = put_item(g, "Hana's Inkcaster", 0)
d = put(g, "Tod - Clever Fox", 0); d.damage = 1
activate(g, hc)
check("Hana's Inkcaster heals", d.damage == 0)
g = fresh(); ink(g, 0, 3)
put(g, "Ellie Fredricksen - Adventure Partner", 0, exerted=True)
ell = mine(g, "Ellie Fredricksen")[0]
g.banish_char(ell)
check("Ellie: banished into inkwell", g.players[0].ink_total == 4 and not g.players[0].discard)

# --- Roz: face-up top card survives determinization ---------------------------
from lorcana.mcts import determinize
g = fresh()
put(g, "Roz - Always Watching", 0)
g.players[1].deck = list(FILLER[:10]) + [C("Prince Phillip - Vanquisher of Foes")]
g.players[1].hand = [C("Angel - Siren Singer")] * 3
rng = random.Random(0)
check("Roz: opponent's faceup top stays put",
      all(determinize(g, 0, rng).players[1].deck[-1].name.startswith("Prince Phillip")
          for _ in range(30)))
g.players[0].deck = list(FILLER[:10]) + [C("Prince Phillip - Vanquisher of Foes")]
check("Roz: without Roz on their side, viewer's own top is shuffled",
      any(not determinize(g, 0, rng).players[0].deck[-1].name.startswith("Prince Phillip")
          for _ in range(30)))
g2 = fresh()
put(g2, "Roz - Always Watching", 1)              # P0's top is faceup
g2.players[0].deck = list(FILLER[:10]) + [C("Prince Phillip - Vanquisher of Foes")]
check("Roz: viewer's own faceup top stays put",
      all(determinize(g2, 0, rng).players[0].deck[-1].name.startswith("Prince Phillip")
          for _ in range(30)))

# --- Source of the Vine: questing player's choice is searched ------------------
g = fresh(); ink(g, 1, 2)
put_item(g, "Source of the Vine", 0)
g.active = 1
q = put(g, "Tod - Clever Fox", 1)
qs = [a for a in g.legal_actions() if a[0] == "quest" and a[1] == q.uid]
check("Siphon: pay and refuse variants offered", len(qs) == 2)
g2 = g.clone()
g2.apply([a for a in qs if a[-1] == ("siphon", "refuse")][0])
check("Siphon refuse: opponent gains 1 lore, ink kept", g2.players[0].lore == 1
      and g2.players[1].ink_ready == 2)
g.apply([a for a in qs if a[-1] != ("siphon", "refuse")][0])
check("Siphon pay: 1 ink spent, no lore", g.players[0].lore == 0 and g.players[1].ink_ready == 1)
from lorcana.policies import greedy_policy
g = fresh(); ink(g, 1, 2)
put_item(g, "Source of the Vine", 0)
g.active = 1
put(g, "Tod - Clever Fox", 1)
check("Siphon: greedy pays", all(greedy_policy(g, random.Random(i), epsilon=0)[-1] != ("siphon", "refuse")
                                 for i in range(10)))

# --- Laugh Canister: opponent's choice ---------------------------------------------
g = fresh()
lc = put_item(g, "Laugh Canister", 0)
activate(g, lc)
check("Laugh Canister: opponent takes the free ink normally", g.players[1].ink_total == 1)
g = fresh()
lc = put_item(g, "Laugh Canister", 0)
g.players[1].deck = list(FILLER[:5])
activate(g, lc)
check("Laugh Canister: declines near deck-out", g.players[1].ink_total == 0)
g = fresh()
lc = put_item(g, "Laugh Canister", 0)
put(g, "Roz - Always Watching", 0)
g.players[1].deck = list(FILLER[:10]) + [C("Prince Phillip - Vanquisher of Foes")]
activate(g, lc)
check("Laugh Canister: keeps a wanted faceup top card", g.players[1].ink_total == 0)

# --- full smoke: every Set 13 card in real games ---------------------------------
from lorcana.cli import run_game, make_policy
inks = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]
pool13 = s13 + [n for n, r in raw.items() if r.get("Set") == "14" and db.get(n)]


def deck(a, b, rng):
    pool = [db.get(n) for n in pool13 if db.get(n).ink_types <= {a, b}]
    d = []
    while len(d) < 60:
        rng.shuffle(pool)
        d += pool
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
check("Set 13+14 smoke: no crashes", not crashes, crashes[:3])

print(f"PASS {PASS}  FAIL {len(FAIL)}")
for f in FAIL:
    print("  FAIL:", f)
