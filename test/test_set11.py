"""Forced-scenario tests for Set 11, plus the engine pieces it needs:
"card put into your inkwell" watchers and discard-left tracking.

Run:  python3 test/test_set11.py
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
s11 = [n for n, r in raw.items() if r.get("Set") == "11" and db.get(n)]
missing = [n for n in s11 if not is_covered(db.get(n))]
check("all Set 11 cards implemented", not missing, missing[:5])

# --- inkwell watchers -------------------------------------------------------
g = fresh()
put(g, "Scrooge McDuck - Miserly Ebenezer", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
g.players[0].hand = [C("Tod - Clever Fox")]
g.apply(("ink", "Tod - Clever Fox"))
check("Scrooge ME: inking from hand -> -1 Str", g.eff_strength(foe) == 5)
g = fresh(); ink(g, 0, 4)
put(g, "Scrooge McDuck - Miserly Ebenezer", 0)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Judy Hopps - Helpful Officer")
play(g, "Judy Hopps - Day Camp Instructor")       # effect-inks the top card
check("Scrooge ME: effect inking also triggers", g.eff_strength(foe) == 5)
g = fresh()
tui = put(g, "Chief Tui - Weaving a Tale", 0)
g.players[0].deck = list(FILLER[:5]) + [C("Prince Phillip - Vanquisher of Foes")]  # uncastable soon
g.players[0].hand = [C("Tod - Clever Fox")]
g.apply(("ink", "Tod - Clever Fox"))
check("Chief Tui: scry on ink bottoms a far-off card", g.players[0].deck[0].name.startswith("Prince Phillip"))

# --- discard-left tracking / Anna - Soothing Sister ---------------------------
g = fresh(); ink(g, 0, 0)
anna = put(g, "Anna - Little Sister", 0)
g.players[0].hand = [C("Anna - Soothing Sister")]
check("Anna SS: no Shift 0 before a card leaves a discard",
      not any(dict(a[2]).get("cond_shift") for a in plays(g, "Anna - Soothing Sister")))
g.players[1].discard = [C("Tod - Clever Fox")]
g.players[1].discard.remove(g.players[1].discard[0])
check("Anna SS: Shift 0 once a card left a discard",
      any(dict(a[2]).get("cond_shift") for a in plays(g, "Anna - Soothing Sister")))
g.apply([a for a in plays(g, "Anna - Soothing Sister") if dict(a[2]).get("cond_shift")][0])
check("Anna SS: shifted for 0", anna.card.name == "Anna - Soothing Sister")
g.end_turn()
check("discard-left resets each turn", not g.players[1].discard_left)
g = fresh()
an = put(g, "Anna - Soothing Sister", 0)
g.players[0].discard = [C("Prince Phillip - Vanquisher of Foes")]
g.apply(("quest", an.uid))
check("Anna WARM HEART: lore from a discard character, bottomed",
      g.players[0].lore == 1 + 3 and not g.players[0].discard)

# --- cost reductions ----------------------------------------------------------
g = fresh()
for _ in range(3):
    put(g, "Tod - Clever Fox", 0)
check("Jumba: 1 less per character", g.play_cost(0, C("Jumba Jookiba - Prolific Inventor")) == 5)
put(g, "Tod - Clever Fox", 1, exerted=True); put(g, "Tod - Clever Fox", 0, exerted=True)
check("Eeyore: 1 less per exerted character", g.play_cost(0, C("Eeyore - In the Way")) == 7)
ink(g, 0, 7)
check("Gramma Tala: 1 less per inkwell card", g.play_cost(0, C("Gramma Tala - Connected to Nature")) == 5)

# --- characters / items ---------------------------------------------------------
g = fresh()
rb = put(g, "Reuben - Sandwich Expert", 0)
hurt = put(g, "Prince Phillip - Vanquisher of Foes", 0); hurt.damage = 2
activate(g, rb)
check("Reuben: heal 2 -> next character 2 cheaper", hurt.damage == 0
      and g.play_cost(0, C("Tod - Clever Fox")) == 1)

g = fresh(); ink(g, 0, 6)
g.players[0].discard = [C("Tod - Clever Fox"), C("Prince Phillip - Vanquisher of Foes")]
play(g, "Widow Tweed - Kindly Soul")
check("Widow Tweed: Tod returned and played free", bool(mine(g, "Tod")))

g = fresh()
pc = put(g, "Percy - Pupsicle", 0)
put(g, "Tod - Clever Fox", 1, exerted=True)
check("Percy: can't challenge", not any(a[0] == "challenge" and a[1] == pc.uid for a in g.legal_actions()))

g = fresh(); ink(g, 0, 2)
q = put(g, "Prince Phillip - Vanquisher of Foes", 0, exerted=True)
play(g, "Mother Will Protect You")
g.active = 1
att = put(g, "Tod - Clever Fox", 1)
check("Mother Will Protect You: can't be challenged",
      not any(a[0] == "challenge" and a[3] == q.uid for a in g.legal_actions()))

g = fresh(); ink(g, 0, 4)
a1 = put(g, "Tod - Clever Fox", 0); a2 = put(g, "Angel - Siren Singer", 0)
play(g, "Wisdom of the Willow")
h = len(g.players[0].hand)
g.apply(("quest", a1.uid)); g.apply(("quest", a2.uid))
check("Wisdom of the Willow: draw per quest", len(g.players[0].hand) == h + 2)

g = fresh()
js = put(g, "John Smith - Snow Tracker", 0, exerted=True)
g.apply(("pass",))
check("John Smith ST: +1 lore if exerted and no challenge", g.players[0].lore == 1)

g = fresh()
comp = put_item(g, "John Smith's Compass", 0)
g.players[0].deck = list(FILLER[:5]) + [C("Angel - Siren Singer")]
g.apply(("pass",))
check("Compass: no challenge -> cheap character to hand", any(c.name.startswith("Angel") for c in g.players[0].hand))
g = fresh()
comp = put_item(g, "John Smith's Compass", 0)
att = put(g, "Prince Phillip - Vanquisher of Foes", 0)
d = put(g, "Tod - Clever Fox", 1, exerted=True)
g.apply(("challenge", att.uid, "char", d.uid))
g.apply(("pass",))
check("Compass: challenged -> banished", comp not in g.items[0])

g = fresh()
al = put(g, "Alice - Well-Read Whisper", 0)
al.boosted = [C("Tod - Clever Fox"), C("Angel - Siren Singer")]
g.apply(("quest", al.uid))
check("Alice WRW: cards under -> hand", len(g.players[0].hand) == 2 and not al.boosted)

g = fresh(); ink(g, 0, 6)
mo = put(g, "Morgana Macawber - Reformed Spellcaster", 0) if False else None
a = put(g, "Tod - Clever Fox", 0); a.damage = 1
b = put(g, "Angel - Siren Singer", 0); b.damage = 1
foe = put(g, "Higgins - Undercover Officer", 1)
play(g, "Morgana Macawber - Reformed Spellcaster")
check("Morgana: 1 damage from each other character onto them", foe.uid not in g.chars
      and a.damage == 0 and b.damage == 0)

g = fresh()
tb = put(g, "Tinker Bell - Snowflake Collector", 0)
g.players[0].hand = [C("Tod - Clever Fox")] * 4
check("Tinker Bell SC: Evasive with 4 cards", g.has_evasive(tb) and g.eff_lore(tb) == 1)
g.players[0].hand = [C("Tod - Clever Fox")] * 7
check("Tinker Bell SC: +3 Lore with 7 cards", g.eff_lore(tb) == 4)

g = fresh()
ms = put(g, "Marshmallow - Cranky Climber", 0)
f1 = put(g, "Prince Phillip - Vanquisher of Foes", 1, exerted=True)
f2 = put(g, "Tod - Clever Fox", 1, exerted=True)
g.apply(("quest", ms.uid)); g.apply(("pass",))
check("Marshmallow: opponent readies only 1", (not f1.exerted) and f2.exerted)

g = fresh(); ink(g, 0, 3)
t = put(g, "Tod - Clever Fox", 1)
play(g, "Do You Want to Build A Snowman?")
check("Snowman: opponent bottoms a cheap character", t.uid not in g.chars and g.players[0].lore == 0)
g = fresh(); ink(g, 0, 3)
t = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Do You Want to Build A Snowman?")
check("Snowman: opponent keeps a valuable one (YES!)", t.uid in g.chars and g.players[0].lore == 3)

g = fresh(); ink(g, 0, 4)
g.players[0].deck.append(C("Tod - Clever Fox"))        # Emerald
g.players[1].deck.append(C("Angel - Siren Singer"))    # Amber
play(g, "Colors of the Wind")
check("Colors of the Wind: draw per ink type revealed", len(g.players[0].hand) == 2)

g = fresh(); ink(g, 0, 3)
mi = put_item(g, "Mystical Inkcaster", 0)
g.players[0].hand = [C("Prince Phillip - Vanquisher of Foes"), C("Tod - Clever Fox")]
activate(g, mi)
summoned = mine(g, "Tod")
check("Mystical Inkcaster: plays cost<=5 with Rush", summoned and g.has_rush(summoned[0]))
g.apply(("pass",))
check("Mystical Inkcaster: banished at end of turn", not mine(g, "Tod"))

g = fresh()
fv = put_loc(g, "The Frozen Vine - Monstrous Plant", 0)
x = put(g, "Tod - Clever Fox", 0, exerted=True); x.location = fv.uid
g.banish_loc(fv)
check("The Frozen Vine: returns to hand if an exerted character was here",
      any(c.name.startswith("The Frozen Vine") for c in g.players[0].hand))

g = fresh()
jim = put(g, "Jiminy Cricket - Ghost of Christmas Past", 0)
roo = put(g, "Roo - Little Helper", 0)
g.players[0].discard = [C("Tod - Clever Fox")]
t = g.players[0].ink_total
activate(g, roo)
check("Roo hops under a Boost character; Jiminy inks from discard",
      roo.uid not in g.chars and len(jim.boosted) == 1 and g.players[0].ink_total == t + 1)

g = fresh()
put(g, "Piglet - Cocoa Maker", 0)
a = put(g, "Prince Phillip - Vanquisher of Foes", 0); a.damage = 3
b = put(g, "Tod - Clever Fox", 0); b.damage = 1
g.apply(("pass",))
check("Piglet CM: heals 2 from each", a.damage == 1 and b.damage == 0)

g = fresh()
tam = put(g, "Tamatoa - Seeker of Shine", 0)
mor = put(g, "Morty Fieldmouse - Tiny Tim", 0)
other = put(g, "Alice - Well-Read Whisper", 0)
ink(g, 0, 2)
l0 = g.eff_lore(tam)
g.apply(("boost", "char", other.uid))
check("Morty: card under another -> card under himself (+1 Lore)", len(mor.boosted) == 1
      and g.eff_lore(mor) == 2)
check("Tamatoa: +1 Lore per card put under (2 this turn)", g.eff_lore(tam) == l0 + 2)

g = fresh(); ink(g, 0, 2)
bg = put(g, "Lionheart - Incumbent Mayor", 1)
play(g, "Wipe Out!")
check("Wipe Out!: Bodyguard into inkwell", bg.uid not in g.chars and g.players[1].ink_total == 1)

g = fresh()
dd = put(g, "Darkwing Duck - Darkwarrior", 0)
it = put_item(g, "Speaker Stack", 1)
g.banish_item(it)
check("Darkwarrior: item banished on your turn -> Resist +1", g.eff_resist(dd) >= 1)

g = fresh(); ink(g, 0, 2)
play(g, "Keep the Ancient Ways")
g.end_turn(); ink(g, 1, 5)
g.players[1].hand = [C("Speaker Stack"), C("Intimidation Tactics")]
check("Keep the Ancient Ways: no items or actions", not any(a[0] == "play" for a in g.legal_actions()))

g = fresh(); ink(g, 0, 2)
foe = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Containment Unit")
g.active = 1
check("Containment Unit: chosen can't quest", not any(a[0] == "quest" and a[1] == foe.uid
                                                       for a in g.legal_actions()))
g.active = 0
g.banish_item(g.items[0][0])
g.active = 1
check("Containment Unit: lock ends with the item", any(a[0] == "quest" and a[1] == foe.uid
                                                        for a in g.legal_actions()))

g = fresh()
tower = put_loc(g, "Darkwing Tower - Icy Headquarters", 0)
here = put(g, "Prince Phillip - Vanquisher of Foes", 0, exerted=True); here.location = tower.uid
vil = put(g, "Shere Khan - Khan Industries CEO", 1)      # Storyborn;Villain
assert "Villain" in vil.card.classifications
g.banish_char(vil)
check("Darkwing Tower: opposing Villain banished -> ready a character here",
      not here.exerted)

g = fresh(); ink(g, 0, 5)
mine0 = put(g, "Tod - Clever Fox", 0)
lore0 = g.players[0].lore
play(g, "Witches of Morva - Orddu, Orwen, and Orgoch")
check("Witches of Morva: returns another character, +1 lore",
      mine0.uid not in g.chars and g.players[0].lore == lore0 + 1)

# --- full smoke: Sets 11-14 ----------------------------------------------------
from lorcana.cli import run_game, make_policy
inks = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]
pool = [n for n, r in raw.items() if r.get("Set") in ("11", "12", "13", "14") and db.get(n)]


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
check("Sets 11-14 smoke: no crashes", not crashes, crashes[:3])

print(f"PASS {PASS}  FAIL {len(FAIL)}")
for f in FAIL:
    print("  FAIL:", f)
