"""Forced-scenario tests for the rest of Set 14 (Hyperia City), beyond the
meta-deck cards covered by test_set14_meta.py.

Run:  python3 test/test_set14_full.py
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


# --- every Set 14 card is covered -------------------------------------------
raw = json.load(open(DBPATH))
s14 = [n for n, r in raw.items() if r.get("Set") == "14" and db.get(n)]
import sys, os  # noqa: E401
sys.path.insert(0, os.path.join(_ROOT, "tools"))
from list_unimplemented import is_covered  # noqa: E402
missing = [n for n in s14 if not is_covered(db.get(n))]
check("all Set 14 cards implemented", not missing, missing[:5])

# --- ink drop payment choice + "if you removed an ink drop" -----------------
g = fresh(); ink(g, 0, 3, drops=1)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)       # 6 Willpower
g.players[0].hand.append(C("Jousting Match"))
ps = plays(g, "Jousting Match")
check("drop-bonus card offers a pay-with-drop variant", len(ps) == 2
      and any(dict(a[2]).get("use_drop") for a in ps))
g.apply([a for a in ps if dict(a[2]).get("use_drop")][0])
check("Jousting Match: 5 damage when a drop paid", foe.damage == 5
      and g.players[0].ink_drops == 0 and g.players[0].ink_well == 1)
g = fresh(); ink(g, 0, 3, drops=1)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Jousting Match")
check("Jousting Match: 2 damage paid from inkwell", foe.damage == 2
      and g.players[0].ink_drops == 1)

g = fresh(); ink(g, 0, 2, drops=1)
play(g, "Intense Research", pick=1)
check("Intense Research with drop", len(g.players[0].hand) == 1)

g = fresh(); ink(g, 0, 8, drops=2)
play(g, "Madam Mim - Resourceful Trickster", pick=1)
check("Mim RT: draw 2 when a drop paid", len(g.players[0].hand) == 2)
h = len(g.players[0].hand)
g.players[0].hand.append(C("Higitus Figitus"))
g.pay_ink(0, 0)
g.remove_ink_drops(0, 1)
check("Mim RT: draw on drop removal (once/turn)", len(g.players[0].hand) == h + 2)

# --- Baymax - Amped Up ------------------------------------------------------
g = fresh(); ink(g, 0, 0, drops=2)
put(g, "Baymax - Qualified Physician", 0)
g.players[0].hand.append(C("Baymax - Amped Up"))
ps = plays(g, "Baymax - Amped Up")
check("Baymax AU: Shift by removing 2 drops", len(ps) == 1)
g.apply(ps[0])
check("Baymax AU: drops spent", g.players[0].ink_drops == 0
      and mine(g, "Baymax")[0].card.name == "Baymax - Amped Up")
t = g.players[0].ink_total
g.gain_ink_drop(0, 1)
check("Baymax AU SUPERCHARGE: ink instead of drop", g.players[0].ink_total == t + 1
      and g.players[0].ink_drops == 0)

# --- singing --------------------------------------------------------------
g = fresh(); ink(g, 0, 0)
mig = put(g, "Miguel Rivera - Promising Musician", 0)
g.players[0].hand = [C("Strike a Good Match")]
lore = g.players[0].lore
g.apply(("sing", "Strike a Good Match"))
check("Miguel PM: +1 lore when he sings", g.players[0].lore == lore + 1)

g = fresh(); ink(g, 0, 0)
hec = put(g, "Héctor Rivera - Worldwide Sensation", 0)
g.players[0].deck = [C("Tod - Clever Fox")] * 5 + [C("Strike a Good Match")] + [C("Tod - Clever Fox")] * 2
g.players[0].hand = [C("Another Tale to Spin")]
g.apply(("sing", "Another Tale to Spin"))
check("Héctor WS: sing digs a song, rest to discard",
      any(c.name == "Strike a Good Match" for c in g.players[0].hand)
      and sum(c.name == "Tod - Clever Fox" for c in g.players[0].discard) == 2)

g = fresh()
ss = put_item(g, "Speaker Stack", 0)
ang = put(g, "Angel - Siren Singer", 0)
tod = put(g, "Tod - Clever Fox", 0)
check("Speaker Stack: Singer +1/+1", g.eff_strength(ang) == 3 and g.eff_willpower(ang) == 3
      and g.eff_strength(tod) == 1)
pw = put(g, "Powerline - Megastar", 0)
check("Powerline: +1 Lore per other Singer", g.eff_lore(pw) == 2)
pj = put(g, "P.J. Pete - Devoted Fan", 0)
check("P.J. Pete: +1 Lore with a Singer", g.eff_lore(pj) == 3)
gf = put(g, "Goofy - Enthusiastic Tourist", 0)
check("Goofy ET: +3 Str with a Singer", g.eff_strength(gf) == 3)

g = fresh(); ink(g, 0, 1)
bless = put_item(g, "Mamá Imelda's Blessing", 0)
sing = put(g, "Ursula - Vanessa", 1)
activate(g, bless)
g.end_turn()
g.players[1].hand = [C("Strike a Good Match")]
check("Mamá Imelda's Blessing: can't sing", not any(a[0] == "sing" for a in g.legal_actions()))

g = fresh()
put(g, "Lady Tremaine - Scornful Snob", 1)
ink(g, 0, 3)
play(g, "Angel - Siren Singer")
check("Lady Tremaine: opposing Singer enters with 1 damage", mine(g, "Angel")[0].damage == 1)

# --- locations ---------------------------------------------------------------
g = fresh(); ink(g, 0, 4)
pa = put_loc(g, "Port Authority - Center Hub", 0)
a = put(g, "Tod - Clever Fox", 0)
g.apply(("move", a.uid, pa.uid))
check("Port Authority: each player drop + lore", g.players[0].ink_drops == 1
      and g.players[1].ink_drops == 1 and g.players[0].lore == 1 and g.players[1].lore == 1)

g = fresh(); ink(g, 0, 2)
cs = put_loc(g, "Central Station - Transportation Hub", 0)
a = put(g, "Tod - Clever Fox", 0)
g.apply(("move", a.uid, cs.uid))
check("Central Station: drop on move", g.players[0].ink_drops == 1)

g = fresh()
bs = put_loc(g, "The Beanstalk - Onward and Upward", 0)
a = put(g, "Tod - Clever Fox", 0); a.location = bs.uid
check("Beanstalk: +1 Str and Evasive here", g.eff_strength(a) == 2 and g.has_evasive(a))

g = fresh()
ki = put_loc(g, "Khan Industries - Greenway Landmark", 1)
d = put(g, "Tod - Clever Fox", 1, exerted=True); d.location = ki.uid
att = put(g, "Prince Phillip - Vanquisher of Foes", 0)
check("Khan Industries: can't be challenged here",
      not any(a[0] == "challenge" and a[3] == d.uid for a in g.legal_actions()))

g = fresh()
lod = put_loc(g, "Land of the Dead - Marigold Bridge", 0)
check("Land of the Dead: 1 lore", g.loc_lore(lod) == 1)
g.players[0].discard = list(FILLER[:10])
check("Land of the Dead: 3 lore with 10+ discard", g.loc_lore(lod) == 3)

g = fresh()
inst = put_loc(g, "Institute of Technology - Honey Lemon's Lab", 0)
hl = put(g, "Honey Lemon - Endlessly Curious", 0); hl.location = inst.uid
g.players[0].discard = [C("Speaker Stack")]
g.apply(("quest", hl.uid))
check("Institute: Super quests here -> item back", any(c.name == "Speaker Stack" for c in g.players[0].hand))

g = fresh(); ink(g, 0, 3)
put_loc(g, "Central Station - Transportation Hub", 0)
play(g, "Arthur - Merlin's Assistant")
ar = mine(g, "Arthur")[0]
check("Arthur MA: moves on play, drop from move + station",
      ar.location is not None and g.players[0].ink_drops == 2)

g = fresh()
l1 = put_loc(g, "Central Station - Transportation Hub", 0)
l2 = put_loc(g, "Khan Stadium - State of the Art", 0)
hh = put(g, "Heihei - At the Crosswalk", 0); hh.location = l1.uid
lore = g.players[0].lore
check("Heihei: move offered", activate(g, hh))
check("Heihei: moved + 1 lore", hh.location == l2.uid and g.players[0].lore == lore + 1
      and g.eff_strength(hh) == 5)

# --- items ------------------------------------------------------------------
g = fresh(); ink(g, 0, 1)
put(g, "Bobby Zimuruski - Soundboard Whiz", 0)
towers = [put_item(g, "Leaning Tower of Cheese-a", 0) for _ in range(3)]
check("Leaning Tower: Bobby grants drop activation", activate(g, towers[0])
      and g.players[0].ink_drops == 1)
check("Leaning Tower: no Ward at 3", not schema.item_has_ward(g, towers[0]))
put_item(g, "Leaning Tower of Cheese-a", 0)
check("Leaning Tower: Ward at 4", schema.item_has_ward(g, towers[0]))

g = fresh(); ink(g, 0, 3)
ball = put_item(g, "Blinding Chem Ball", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
s0 = g.eff_strength(foe)
play(g, "Honey Lemon - Testing the Limits")
check("Honey Lemon TtL banishes Chem Ball: draw, drops, -2 Str",
      ball not in g.items[0] and g.players[0].ink_drops == 2
      and g.eff_strength(foe) == s0 - 2 and len(g.players[0].hand) == 1)

g = fresh(); ink(g, 0, 1)
purse = put_item(g, "Upgraded Chem Purse", 0)
other = put_item(g, "Prototype Chem Ball", 0)
put(g, "Tod - Clever Fox", 0)
g.players[0].deck = list(FILLER[:5]) + [C("Speaker Stack")]     # top = end
activate(g, purse)
check("Chem Purse: banishes another item, digs an item",
      other not in g.items[0] and any(c.name == "Speaker Stack" for c in g.players[0].hand))

g = fresh(); ink(g, 0, 3)
ar = put(g, "Ariel - Collector of Oddities", 0)
put_item(g, "Speaker Stack", 0)
check("Ariel: +1 Lore per distinct item", g.eff_lore(ar) == 2)
play(g, "Pirate Plane")
check("Ariel: draw on new item name", len(g.players[0].hand) == 1)

# --- characters ---------------------------------------------------------------
g = fresh(); ink(g, 0, 4)
g.players[0].hand = [C("Clawhauser - Safety Officer")]
check("Clawhauser: unplayable first", not plays(g, "Clawhauser - Safety Officer"))
play(g, "Higgins - Undercover Officer")
check("Clawhauser: playable after another character", bool(plays(g, "Clawhauser - Safety Officer")))

g = fresh(); ink(g, 0, 6)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1, exerted=True)
play(g, "Tia Victoria - Disapproving Ancestor")
g.end_turn()
check("Tia Victoria: no ready", foe.exerted)

g = fresh(); ink(g, 0, 2)
coco = put(g, "Mamá Coco - Visiting the Park", 0)
l0 = g.eff_lore(coco)
play(g, "Though I Have to Say Goodbye")
check("Mamá Coco: +1 Lore on self-mill", g.eff_lore(coco) == l0 + 1)

g = fresh(); ink(g, 0, 6)
fred = put(g, "Fred - Awesome Boss", 0)
play(g, "Hiro Hamada - Versatile Inventor")
check("Fred AB: drop when a Super is played", g.players[0].ink_drops == 1)

g = fresh(); ink(g, 0, 5)
merl = put(g, "Merlin - Profoundly Curious", 0)
g.players[0].hand = [C("Merlin - Ink Drop Tinkerer")]
sh = [a for a in plays(g, "Merlin - Ink Drop Tinkerer") if dict(a[2]).get("shift") is not None]
g.apply(sh[0])
check("Merlin IDT: 2 drops via Shift", g.players[0].ink_drops == 2)

g = fresh(); ink(g, 0, 3)
g.players[0].hand = [C("Strike a Good Match"), C("Strike a Good Match")]
belle = put(g, "Belle - Exceptional Writer", 0)
g.apply(("quest", belle.uid))
check("Belle EW: exert -> next action 2 cheaper", g.play_cost(0, C("Strike a Good Match")) == 0)
g.players[0].hand = [C("Khan Transport Delivery")] * 3
for _ in range(2):
    g.apply(plays(g, "Khan Transport Delivery")[0])
lore = g.players[0].lore
ink(g, 0, 5)
g.apply(plays(g, "Khan Transport Delivery")[0])
check("Belle EW: 3rd action -> 3 lore", g.players[0].lore == lore + 3)

g = fresh()
gd = put(g, "Goofy - Dancing Superstar", 0)
ang = put(g, "Angel - Siren Singer", 0)
tod = put(g, "Tod - Clever Fox", 0)
g.apply(("quest", gd.uid))
check("Goofy DS: other Singers +1 Lore", g.eff_lore(ang) == 2 and g.eff_lore(tod) == 1)

g = fresh(); ink(g, 0, 2)
att = put(g, "Tod - Clever Fox", 0)
d = put(g, "Prince Phillip - Vanquisher of Foes", 1, exerted=True)
play(g, "Pushing Boundaries")
g.apply(("challenge", att.uid, "char", d.uid))
check("Pushing Boundaries: no damage while challenging + drop",
      att.uid in g.chars and att.damage == 0 and g.players[0].ink_drops == 1)

g = fresh(); ink(g, 0, 0)
jb = put_item(g, "Jukebox", 0)
s1 = put(g, "Angel - Siren Singer", 0)
g.players[0].discard = [C("Strike a Good Match")]
g.players[0].hand = [C("Strike a Good Match")]
g.apply(("sing", "Strike a Good Match"))
check("Jukebox: readies the singer when the song repeats", not s1.exerted)

g = fresh(); ink(g, 0, 5, drops=1)
a = put(g, "Tod - Clever Fox", 0)
play(g, "Wasabi - Future Thinker", pick=1)
check("Wasabi FT: others Resist +1 & Ward with drop", g.eff_resist(a) >= 1
      and abilities.has_ward(g, a))

g = fresh(); ink(g, 0, 0)
baloo = put(g, "Baloo - Delivery Pilot", 0)
check("Baloo: can't quest without a drop this turn",
      not any(a[0] == "quest" and a[1] == baloo.uid for a in g.legal_actions()))
g.gain_ink_drop(0, 1)
check("Baloo: quests after getting a drop",
      any(a[0] == "quest" and a[1] == baloo.uid for a in g.legal_actions()))

g = fresh()
marie = put(g, "Marie - Caught in the Act", 0)
f = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.deal_damage(f, 1)
g.apply(("quest", marie.uid))
check("Marie: drop after opposing damage", g.players[0].ink_drops == 1)

g = fresh()
put(g, "Mr. Big - Distribution Magnate", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
put(g, "Tod - Clever Fox", 0, exerted=True)
g.players[0].ink_total = 2; g.players[0].ink_well = 0
g.apply(("pass",))
check("Mr. Big: chosen opposing can't challenge on their turn",
      not any(a[0] == "challenge" and a[1] == foe.uid for a in g.legal_actions()))

g = fresh(); ink(g, 0, 7)
g.players[0].hand = [C("Central Station - Transportation Hub")]
g.players[0].deck = list(FILLER[:5])
play(g, "Tiana - Party Hostess")
check("Tiana PH: discarded location played free", len(list(g.my_locs(0))) == 1)

g = fresh(); ink(g, 0, 0)
singer = put(g, "Prince Phillip - Vanquisher of Foes", 0)
g.players[0].discard = [C("Khan Stadium - State of the Art")]
g.players[0].hand = [C("People Gonna Come Here")]
g.apply(("sing", "People Gonna Come Here"))
loc = list(g.my_locs(0))
check("People Gonna Come Here: location from discard + singer moves",
      len(loc) == 1 and singer.location == loc[0].uid)

g = fresh(); ink(g, 0, 3)
cheap = put(g, "Angel - Siren Singer", 0, exerted=True)
big = put(g, "Prince Phillip - Vanquisher of Foes", 0, exerted=True)
play(g, "Un Poco Loco")
check("Un Poco Loco: both back to hand", not g.my_chars(0) and len(g.players[0].hand) == 2)

g = fresh(); ink(g, 0, 2)
weak = put(g, "Dante - Strange and Endearing", 1)
g.players[0].hand = [C("Tramp - Quick on His Feet")]
modes = plays(g, "Tramp - Quick on His Feet")
check("Tramp: modes are separate actions", len(modes) == 2)
g.apply([a for a in modes if dict(a[2]).get("mode") == 1][0])
check("Tramp: Rush mode", g.has_rush(mine(g, "Tramp")[0]) and not weak.exerted)

g = fresh(); ink(g, 0, 7)
put(g, "Chief Bogo - Police Commissioner", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
bogo = mine(g, "Chief Bogo")[0]
activate(g, bogo)
g.apply(("pass",))
check("Chief Bogo: STOP RIGHT THERE lasts through their turn",
      not any(a[0] == "challenge" and a[1] == foe.uid for a in g.legal_actions()))

g = fresh()
th = put(g, "Thomas O'Malley - Savvy Vagabond", 0)
g.players[0].deck.append(C("Prince Phillip - Vanquisher of Foes"))
g.players[1].deck.append(C("Angel - Siren Singer"))
g.apply(("quest", th.uid))
check("Thomas: highest cost revealed to hand", any(c.name.startswith("Prince Phillip")
                                                   for c in g.players[0].hand)
      and not g.players[1].hand)

g = fresh(); ink(g, 0, 1)
tgt = put(g, "Angel - Siren Singer", 1)
play(g, "Scram!")
check("Scram!: cost<=2 into their inkwell", tgt.uid not in g.chars and g.players[1].ink_total == 1)

g = fresh(); ink(g, 0, 0)
arch = put(g, "Archimedes - Messenger Owl", 0, exerted=True)
g.active = 1
att = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.apply(("challenge", att.uid, "char", arch.uid))
check("Archimedes: drop when banished in a challenge", g.players[0].ink_drops == 1)

g = fresh(); ink(g, 0, 4)
tod = put(g, "Tod - Clever Fox", 0); tod.damage = 1
f = put(g, "Angel - Siren Singer", 1)
play(g, "Air Drop")
check("Air Drop banishes", f.uid not in g.chars)

g = fresh(); ink(g, 0, 5)
g.players[1].hand = [C("Strike a Good Match"), C("Tod - Clever Fox"), C("Speaker Stack")]
play(g, "Shed Your Weary Load")
check("Shed Your Weary Load: all non-characters", [c.name for c in g.players[1].hand] == ["Tod - Clever Fox"])

# --- full smoke: every Set 14 card in real games ------------------------------
from lorcana.cli import run_game, make_policy
inks = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]


def deck(a, b, rng):
    pool = [db.get(n) for n in s14 if db.get(n).ink_types <= {a, b}]
    d = []
    while len(d) < 60:
        rng.shuffle(pool)
        d += pool
    return d[:60]


pols = [make_policy("greedy", 0, seed=1), make_policy("random", 0, seed=2)]
crashes = []
pairs = list(itertools.combinations(inks, 2))
for i, (pa, pb) in enumerate(itertools.product(pairs, pairs)):
    rng = random.Random(i)
    try:
        run_game(deck(*pa, rng), deck(*pb, rng), pols[i % 2], pols[1 - i % 2], seed=i)
    except Exception as e:  # noqa: BLE001
        crashes.append(f"{pa} v {pb}: {type(e).__name__}: {e}")
check("Set 14 mono-set smoke: no crashes", not crashes, crashes[:3])

print(f"PASS {PASS}  FAIL {len(FAIL)}")
for f in FAIL:
    print("  FAIL:", f)
