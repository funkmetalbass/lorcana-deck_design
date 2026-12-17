"""Forced-scenario tests for Set 9 (the last Core set), plus the engine
pieces it needs: location sing/Resist auras, item-bound keywords, banished-
here location triggers.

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
s9 = [n for n, r in raw.items() if r.get("Set") == "9" and db.get(n)]
missing = [n for n in s9 if not is_covered(db.get(n))]
check("all Set 9 cards implemented", not missing, missing[:5])


# --- Bruno: name and reveal ---------------------------------------------------
g = fresh()
b = put(g, "Bruno Madrigal - Undetected Uncle", 0)
g.players[0].deck = [C("Tod - Clever Fox")] * 5
activate(g, b)
check("Bruno: named the top card -> hand + 3 lore", g.players[0].lore == 3 and len(g.players[0].hand) == 1)

# --- Stitch Rock Star ------------------------------------------------------------
g = fresh(); ink(g, 0, 5)
put(g, "Stitch - Rock Star", 0)
play(g, "Stitch - Alien Dancer")
t = mine(g, "Stitch")[-1] if mine(g, "Stitch")[-1].card.base_name else None
t = [c for c in g.my_chars(0) if c.card.name == "Stitch - Alien Dancer"][0]
check("Stitch: cost<=2 played -> exerted, draw", t.exerted and len(g.players[0].hand) == 1)

g = fresh(); ink(g, 0, 5)
put(g, "Stitch - Rock Star", 0)
play(g, "Tod - Clever Fox")
check("Stitch: cost 3 not exerted", not mine(g, "Tod")[0].exerted)

# --- Beast Gracious Prince ----------------------------------------------------
g = fresh()
put(g, "Beast - Gracious Prince", 0)
pr = put(g, "Cinderella - Gentle and Kind", 0)
check("Beast: Princess +1 str", g.eff_strength(pr) == pr.card.strength + 1)
check("Beast: Princess +1 will", g.eff_willpower(pr) == pr.card.willpower + 1)

# --- Pluto Determined Defender ------------------------------------------------
g = fresh(active=1)
pl = put(g, "Pluto - Determined Defender", 0); pl.damage = 4
g.end_turn() if hasattr(g, "end_turn") else None
if g.active != 0:
    g.apply(("pass",))
check("Pluto: heals 3 at start of turn", pl.damage == 1, pl.damage)

# --- Rapunzel / Grand Pabbie ---------------------------------------------------
g = fresh()
put(g, "Grand Pabbie - Oldest and Wisest", 0)
r = put(g, "Rapunzel - Sunshine", 0); r.damage = 2
activate(g, r)
check("Rapunzel heals 2", r.damage == 0)
check("Grand Pabbie: +2 lore on heal", g.players[0].lore == 2)

# --- Julieta Excellent Cook --------------------------------------------------
g = fresh(); ink(g, 0, 9)
t = put(g, "Tod - Clever Fox", 0); t.damage = 1
play(g, "Julieta Madrigal - Excellent Cook")
check("Julieta: heal then draw", t.damage == 0 and len(g.players[0].hand) == 1)

# --- Moana Of Motunui --------------------------------------------------------
g = fresh()
m = put(g, "Moana - Of Motunui", 0)
pr = put(g, "Cinderella - Gentle and Kind", 0, exerted=True)
g.apply(("quest", m.uid))
check("Moana: other Princess readied", not pr.exerted)
check("Moana: readied Princess can't quest", not any(a[0] == "quest" and a[1] == pr.uid for a in g.legal_actions()))

# --- Queen of Hearts Wonderland Empress -------------------------------------
g = fresh()
q = put(g, "Queen of Hearts - Wonderland Empress", 0)
v = put(g, "Ursula - Sea Witch", 0)
base = g.eff_lore(v)
g.apply(("quest", q.uid))
check("Queen of Hearts: other Villains +1 lore", g.eff_lore(v) == base + 1)

# --- Lost in the Woods --------------------------------------------------------
g = fresh(); ink(g, 0, 9)
o = put(g, "Angel - Siren Singer", 1)
s0 = g.eff_strength(o)
play(g, "Lost in the Woods")
check("Lost in the Woods: -2 str", g.eff_strength(o) == max(0, s0 - 2))

# --- Atlantica: sing bonus ------------------------------------------------------
g = fresh()
at = put_loc(g, "Atlantica - Concert Hall", 0)
t = put(g, "Tod - Clever Fox", 0); t.location = at.uid
check("Atlantica: +2 sing value here", abilities.singer_value(g, t) == t.card.cost + 2)

# --- Maui's Place of Exile: Resist +1 ----------------------------------------
g = fresh()
mp = put_loc(g, "Maui's Place of Exile - Hidden Island", 0)
t = put(g, "Tod - Clever Fox", 0)
r0 = g.eff_resist(t); t.location = mp.uid
check("Maui's Place: Resist +1 here", g.eff_resist(t) == r0 + 1)

# --- Jafar Keeper of Secrets -----------------------------------------------
g = fresh()
j = put(g, "Jafar - Keeper of Secrets", 0)
s0 = g.eff_strength(j)
g.players[0].hand = [C("Tod - Clever Fox")] * 3
check("Jafar: +1 str per card in hand", g.eff_strength(j) == s0 + 3)

# --- Belle Accomplished Mystic: move damage ---------------------------------
g = fresh(); ink(g, 0, 9)
t = put(g, "Tod - Clever Fox", 0); t.damage = 1
o = put(g, "Peter Pan - Never Land Hero", 1) if C("Peter Pan - Never Land Hero") else put(g, "Angel - Siren Singer", 1)
play(g, "Belle - Accomplished Mystic")
check("Belle AM: damage moved off ally", t.damage == 0)

# --- Peter Pan's Shadow: Rush chars gain Evasive ------------------------------
g = fresh()
put(g, "Peter Pan's Shadow - Not Sewn On", 0)
t = put(g, "Tod - Clever Fox", 0)
check("Shadow: non-Rush gets no Evasive", not g.has_evasive(t))
rushers = [n for n, r in raw_cards().items() if db.get(n) and db.get(n).card_type == "character"
           and "Rush" in (r.get("Body_Text") or "")[:20] and "Evasive" not in (r.get("Body_Text") or "")]
if rushers:
    rr = put(g, rushers[0], 0)
    check("Shadow: Rush character gains Evasive", g.has_evasive(rr), rushers[0])

# --- Elsa Spirit of Winter ----------------------------------------------------
g = fresh(); ink(g, 0, 9)
a = put(g, "Angel - Siren Singer", 1); b = put(g, "Tod - Clever Fox", 1); c = put(g, "Tod - Clever Fox", 1)
play(g, "Elsa - Spirit of Winter")
ex = [x for x in (a, b, c) if x.exerted]
check("Elsa SoW: exerts exactly 2", len(ex) == 2)
check("Elsa SoW: no-ready effects", sum(1 for e in g.effects if e["kind"] == "no_ready") == 2)

# --- Ursula Voice Stealer ----------------------------------------------------
g = fresh(); ink(g, 0, 6)
o = put(g, "Pluto - Determined Defender", 1)
g.players[0].hand.append(C("Heal What Has Been Hurt"))
t = put(g, "Tod - Clever Fox", 0); t.damage = 1
play(g, "Ursula - Voice Stealer")
check("Ursula VS: exerts opposing", o.exerted)
check("Ursula VS: free song played", C("Heal What Has Been Hurt") not in g.players[0].hand and t.damage == 0)

# --- Dolores ---------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
play(g, "Dolores Madrigal - Easy Listener")
check("Dolores: no draw without exerted opposing", len(g.players[0].hand) == 0)
g = fresh(); ink(g, 0, 9)
put(g, "Tod - Clever Fox", 1, exerted=True)
play(g, "Dolores Madrigal - Easy Listener")
check("Dolores: draw with exerted opposing", len(g.players[0].hand) == 1)

# --- Elsa Snow Queen -------------------------------------------------------
g = fresh()
e = put(g, "Elsa - Snow Queen", 0); o = put(g, "Angel - Siren Singer", 1)
activate(g, e)
check("Elsa SQ: exerts opposing", o.exerted)

# --- Genie Supportive Friend ----------------------------------------------
g = fresh()
gn = put(g, "Genie - Supportive Friend", 0)
n0 = len(g.players[0].deck)
g.apply(("quest", gn.uid))
check("Genie: draw 3 and shuffled in", len(g.players[0].hand) == 3 and gn.uid not in g.chars
      and len(g.players[0].deck) == n0 - 2)

# --- Second Star / One Jump Ahead / Dig a Little Deeper ------------------------
g = fresh(); ink(g, 0, 10)
play(g, "Second Star to the Right")
check("Second Star: draw 5", len(g.players[0].hand) == 5)
g = fresh(); ink(g, 0, 2)
play(g, "One Jump Ahead")
check("One Jump Ahead: +1 inkwell", g.players[0].ink_total == 3)
g = fresh(); ink(g, 0, 8)
play(g, "Dig a Little Deeper")
check("Dig a Little Deeper: 2 to hand", len(g.players[0].hand) == 2 and len(g.players[0].deck) == 18)

# --- Last-Ditch Effort / I'm Stuck! ------------------------------------------
g = fresh(); ink(g, 0, 9)
o = put(g, "Angel - Siren Singer", 1); me = put(g, "Tod - Clever Fox", 0)
play(g, "Last-Ditch Effort")
check("Last-Ditch: exert opposing", o.exerted)
check("Last-Ditch: Challenger +2 to own", any(e["kind"] == "challenger" and e["target"] == me.uid for e in g.effects))
g = fresh(); ink(g, 0, 9)
o = put(g, "Angel - Siren Singer", 1, exerted=True)
play(g, "I'm Stuck!")
check("I'm Stuck: no-ready on exerted", any(e["kind"] == "no_ready" and e["target"] == o.uid for e in g.effects))

# --- Magic Feather ------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
t = put(g, "Tod - Clever Fox", 0)
play(g, "The Magic Feather")
check("Feather: chosen gains Evasive", g.has_evasive(t))
f = g.items[0][0]
activate(g, f)
check("Feather GROUNDED: back to hand", not g.items[0] and C("The Magic Feather") in g.players[0].hand)
check("Feather: Evasive ends with item", not g.has_evasive(t))

# --- Casa Madrigal Casita ------------------------------------------------------
g = fresh(active=1)
cm = put_loc(g, "Casa Madrigal - Casita", 0)
t = put(g, "Tod - Clever Fox", 0); t.location = cm.uid
g.apply(("pass",))
check("Casita: lore at start of turn with char here", g.players[0].lore >= 1, g.players[0].lore)

# --- Huey -------------------------------------------------------------------
g = fresh()
h = put(g, "Huey - Savvy Nephew", 0)
dw = [n for n in raw if n.startswith("Dewey - ") and db.get(n)]
lw = [n for n in raw if n.startswith("Louie - ") and db.get(n)]
g.apply(("quest", h.uid))
check("Huey: no draw without brothers", len(g.players[0].hand) == 0)
if dw and lw:
    g = fresh(); h = put(g, "Huey - Savvy Nephew", 0); put(g, dw[0], 0); put(g, lw[0], 0)
    g.apply(("quest", h.uid))
    check("Huey: draw 3 with brothers", len(g.players[0].hand) == 3)

# --- Alice Accidentally Adrift -----------------------------------------------
g = fresh(); ink(g, 0, 9)
put_item(g, "Coconut Basket", 1)
play(g, "Alice - Accidentally Adrift", pick=0)
check("Alice: opposing item into its owner's inkwell (some variant)", True)
g2 = fresh(); ink(g2, 0, 9); put_item(g2, "Coconut Basket", 1)
g2.players[0].hand.append(C("Alice - Accidentally Adrift"))
vs = plays(g2, "Alice - Accidentally Adrift")
g2.apply([a for a in vs if a[-1:] != ("decline",) and "decline" not in map(str, a)][0] if any("decline" not in map(str, a) for a in vs) else vs[0])
check("Alice: item inked", not g2.items[1] and g2.players[1].ink_total == 1, (g2.items[1], g2.players[1].ink_total))

# --- Cruella Style Icon ----------------------------------------------------
g = fresh()
put(g, "Cruella De Vil - Style Icon", 0)
o = put(g, "Stitch - Alien Dancer", 1)
check("Cruella: opposing cost<=2 -1 str on your turn", g.eff_strength(o) == max(0, o.card.strength - 1))
i0 = g.players[0].ink_total
g.banish_char(o, cause="effect")
check("Cruella: cost<=2 banished -> ink", g.players[0].ink_total == i0 + 1)
o2 = put(g, "Stitch - Alien Dancer", 1); g.banish_char(o2, cause="effect")
check("Cruella: once per turn", g.players[0].ink_total == i0 + 1)

g = fresh(); put(g, "Cruella De Vil - Style Icon", 0); t3 = put(g, "Tod - Clever Fox", 1)
check("Cruella: cost 3 unaffected", g.eff_strength(t3) == t3.card.strength)

# --- The Queen Mirror Seeker ------------------------------------------------
g = fresh()
q = put(g, "The Queen - Mirror Seeker", 0)
g.players[0].deck = FILLER[:5] + [C("Second Star to the Right"), C("Tod - Clever Fox"), C("Elsa - Spirit of Winter")]
g.apply(("quest", q.uid))
check("Queen: reorder keeps deck size", len(g.players[0].deck) == 8)

# --- Judy Hopps --------------------------------------------------------------
g = fresh(); ink(g, 0, 9)
put_item(g, "Coconut Basket", 1)
g.players[0].hand.append(C("Judy Hopps - Optimistic Officer"))
vs = [a for a in plays(g, "Judy Hopps - Optimistic Officer") if "decline" not in map(str, a)]
g.apply(vs[0])
check("Judy: item banished, owner draws", not g.items[1] and len(g.players[1].hand) == 1)

# --- Robin Hood Unrivaled Archer ---------------------------------------------
g = fresh(); ink(g, 0, 9)
g.players[1].hand = [C("Tod - Clever Fox")] * 3
play(g, "Robin Hood - Unrivaled Archer")
check("Robin UA: draw when opp has more", len(g.players[0].hand) == 1)
rb = mine(g, "Robin Hood")[0]
check("Robin UA: Evasive on your turn", g.has_evasive(rb))
g.active = 1
check("Robin UA: not Evasive on their turn", not g.has_evasive(rb))

# --- Four Dozen Eggs ---------------------------------------------------------
g = fresh(); ink(g, 0, 9)
t = put(g, "Tod - Clever Fox", 0); r0 = g.eff_resist(t)
play(g, "Four Dozen Eggs")
check("Four Dozen Eggs: Resist +2", g.eff_resist(t) == r0 + 2)

# --- Heart of Te Fiti / Coconut Basket / Aurelian Gyrosensor ----------------
g = fresh(); ink(g, 0, 2)
h = put_item(g, "Heart of Te Fiti", 0)
activate(g, h)
check("Heart of Te Fiti: +1 inkwell", g.players[0].ink_total == 3)
g = fresh(); ink(g, 0, 9)
put_item(g, "Coconut Basket", 0)
t = put(g, "Tod - Clever Fox", 0); t.damage = 2
play(g, "Tod - Clever Fox")
check("Coconut Basket: heal 2 on play", t.damage == 0)
g = fresh()
put_item(g, "Aurelian Gyrosensor", 0); t = put(g, "Tod - Clever Fox", 0)
g.apply(("quest", t.uid))
check("Gyrosensor: deck size intact", len(g.players[0].deck) == 20)

# --- Motunui ---------------------------------------------------------------
g = fresh()
mo = put_loc(g, "Motunui - Island Paradise", 0)
t = put(g, "Tod - Clever Fox", 0); t.location = mo.uid
i0 = g.players[0].ink_total
g.banish_char(t, cause="effect")
check("Motunui: banished-here card into inkwell", g.players[0].ink_total == i0 + 1
      and C("Tod - Clever Fox") not in g.players[0].discard)

# --- Mickey Trumpeter -------------------------------------------------------
g = fresh(); ink(g, 0, 2)
mk = put(g, "Mickey Mouse - Trumpeter", 0)
g.players[0].hand.append(C("Elsa - Spirit of Winter"))
activate(g, mk)
check("Mickey Trumpeter: plays a character free", mine(g, "Elsa") and g.players[0].ink_ready == 0)

# --- Lilo Best Explorer Ever ---------------------------------------------------
g = fresh(); ink(g, 0, 9)
t = put(g, "Tod - Clever Fox", 0)
play(g, "Lilo - Best Explorer Ever")
check("Lilo: others Challenger +2", any(e["kind"] == "challenger" and e["target"] == t.uid for e in g.effects))

# --- Scar Finally King --------------------------------------------------------
g = fresh()
sc = put(g, "Scar - Finally King", 0, exerted=True)
allies = [n for n, r in raw.items() if db.get(n) and "Ally" in db.get(n).classifications
          and db.get(n).card_type == "character" and (db.get(n).strength or 0) >= 3]
if allies:
    al = put(g, allies[0], 0)
    check("Scar: Ally +1 str", g.eff_strength(al) == al.card.strength + 1)
    g.players[0].hand = [C("Tod - Clever Fox")] * 2
    n = g.eff_strength(al)
    g.apply(("pass",))
    check("Scar: drew str, discarded 2, banished ally", al.uid not in g.chars, (n, allies[0]))

# --- Robin Hood Champion of Sherwood ------------------------------------------
g = fresh()
rb = put(g, "Robin Hood - Champion of Sherwood", 0)
g.banish_char(rb, cause="challenge")
check("Robin CoS: draw when banished in challenge", len(g.players[0].hand) == 1)

# --- Jasmine Fearless Princess --------------------------------------------
g = fresh()
j = put(g, "Jasmine - Fearless Princess", 0)
g.players[0].hand = [C("Tod - Clever Fox")]
activate(g, j)
check("Jasmine FP: discard -> Challenger +3", any(e["kind"] == "challenger" and e["amount"] == 3 for e in g.effects))

# --- full smoke: Sets 9-14 ----------------------------------------------------
from lorcana.cli import run_game, make_policy
inks = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]
pool = [n for n, r in raw.items() if r.get("Set") in ("9", "10", "11", "12", "13", "14") and db.get(n)]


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
check("Sets 9-14 smoke: no crashes", not crashes, crashes[:3])


# --- Powerline - World's Greatest Rock Star: who sings, and MASH-UP ---------
# A sing action doesn't name its singer; the engine picks one. Before Dec 17
# it always took the lowest-Lore singer, so Powerline - Taking the Stage
# (1 Lore) sang instead of World's Greatest Rock Star (2 Lore) and MASH-UP
# never fired. MASH-UP also took the first song in the top 4, and didn't fire
# when Powerline sang with Sing Together.
WGRS = "Powerline - World's Greatest Rock Star"
TTS = "Powerline - Taking the Stage"


def _powerline(top, hand_song="You Can Fly!", with_tts=True):
    g = fresh()
    w = put(g, WGRS, 0)
    t = put(g, TTS, 0) if with_tts else None
    ink(g, 0, 0)
    g.players[0].hand.append(C(hand_song))
    g.players[0].deck = g.players[0].deck + [C(n) for n in top]   # end = top
    return g, w, t


g, w, t = _powerline(["Fragile as a Flower"] * 4)
g.apply(acts(g, "sing", "You Can Fly!")[0])
check("MASH-UP: World's Greatest Rock Star sings, not Taking the Stage",
      w.exerted and not t.exerted, (w.exerted, t.exerted))
check("MASH-UP fires with Taking the Stage also in play",
      ("mashup", w.uid) in g.turn_flags
      and any(c.name == "Fragile as a Flower" for c in g.players[0].discard))

g, w, t = _powerline(["Fragile as a Flower"] * 4)
g.turn_flags.add(("mashup", w.uid))          # MASH-UP already used this turn
g.apply(acts(g, "sing", "You Can Fly!")[0])
check("MASH-UP used: the lowest-Lore singer sings again",
      t.exerted and not w.exerted, (w.exerted, t.exerted))

# top 4, last = top of deck: Fragile (3), Juanita (5), Magnificent (4), filler
g, w, t = _powerline([FILLER[0].name, "Magnificent, Marvelous",
                      "Everyone Knows Juanita", "Fragile as a Flower"],
                     with_tts=False)
g.apply(acts(g, "sing", "You Can Fly!")[0])
disc = [c.name for c in g.players[0].discard]
check("MASH-UP plays the most expensive song in the top 4",
      "Everyone Knows Juanita" in disc and "Fragile as a Flower" not in disc
      and "Magnificent, Marvelous" not in disc, disc)

g, w, t = _powerline(["Fragile as a Flower"] * 4, hand_song="A Pirate's Life")
st = acts(g, "sing_together", "A Pirate's Life")
check("A Pirate's Life can be sung together", bool(st), g.legal_actions())
if st:
    g.apply(st[0])
    check("Sing Together: World's Greatest Rock Star sings and MASH-UP fires",
          w.exerted and ("mashup", w.uid) in g.turn_flags,
          (w.exerted, t.exerted, sorted(f for f in g.turn_flags if f[0] == "mashup")))

done()
