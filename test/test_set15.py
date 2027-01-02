"""Forced-scenario tests for the leaked Set 15 (Into the Inkdark) cards.

They use card_lists/master_list-core-future.json, whose _Guessed fields are
placeholders. Positions avoid relying on guessed stats where possible, so
most checks should survive the real numbers.

Run:  python3 test/test_set15.py
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import random

from lorcana import abilities, schema
from lorcana.cards import CardDB
from lorcana.policies import greedy_policy

db, C, FILLER = cards("card_lists/master_list-core-future.json")
from list_unimplemented import is_covered  # noqa: E402

raw = raw_cards()
s15 = [n for n, r in raw.items() if r.get("Set") == "15"]
check("47 leaked cards, all load", len(s15) == 47 and all(db.get(n) for n in s15))
missing = [n for n in s15 if not is_covered(db.get(n))]
check("all Set 15 cards implemented", not missing, missing)
core = raw_cards("core")
check("the Core cards are unchanged", all(raw.get(n) == r for n, r in core.items()))
check("guessed cards are flagged", all(bool(raw[n].get("_Guessed")) == db.get(n).placeholder
                                       for n in s15))

TOD = "Tod - Clever Fox"                      # 1/2/1, cost 3
BIG = "Headless Manhorse - Manny"               # 5/10/1, cost 6, vanilla
VILLAIN = next(n for n, r in raw.items() if r["CardType"] == "Character"
               and "Villain" in r["Classification"] and "Description" not in r
               and r["Set"] != "15" and int(r["Cost Ink"]) <= 4)


def cast(g, name):
    return [a for a in g.legal_actions() if a[0] == "cast" and a[1] == name]


def declined(g, name):
    """The play action for `name` that declines its "you may"."""
    return [a for a in plays(g, name) if isinstance(a[-1], tuple) and a[-1]
            and a[-1][0] == "decline"]


def hold(g, name, p=0):
    g.players[p].hand.append(C(name)); register(g, name)


# --- Amber ----------------------------------------------------------------
BARLEY = "Barley Lightfoot - Noble Paladin"
g = fresh(active=1)
b = put(g, BARLEY, 0); big = put(g, BIG, 0, exerted=True)
big.damage = g.eff_willpower(big) - 1
atk = put(g, TOD, 1)
challenge(g, atk, big)
check("Barley: banished instead, damage removed", alive(g, big) and big.damage == 0 and not alive(g, b))
g = fresh(active=0)
b = put(g, BARLEY, 0); big = put(g, BIG, 0)
g.banish_char(big, cause="effect")
check("Barley: not on your own turn", not alive(g, big) and alive(g, b))
g = fresh(active=1)
b = put(g, BARLEY, 0); small = put(g, TOD, 0)
g.banish_char(small, cause="effect")
check("Barley: keeps himself over a lesser body", not alive(g, small) and alive(g, b))
g = fresh(active=1)
b = put(g, BARLEY, 0)
g.banish_char(b, cause="effect")
check("Barley: can't save himself", not alive(g, b))
g = fresh(active=1); ink(g, 1, 9)
b = put(g, BARLEY, 0); big = put(g, "Cheshire Cat - Giant Mischief-Maker", 0, exerted=True)   # 2/9/3
big.damage = 8
scar = put(g, "Scar - Undisputed Ruler", 1); hold(g, VILLAIN, 1)
challenge(g, scar, big)
check("Barley: a saved character wasn't banished in the challenge",
      len(g.my_chars(1)) == 1 and alive(g, scar) and alive(g, big) and not alive(g, b))

g = fresh()
w = put(g, "Wilden Lightfoot - Just a Regular Guy", 0); base = g.eff_lore(w)
loc = put_loc(g, "Phantasmal River - Eerie Waterfall", 0); loc.under.append(C(TOD))
check("Wilden: a card under a location doesn't count", g.eff_lore(w) == base)
t = put(g, TOD, 0); t.boosted.append(C(TOD))
check("Wilden: +1 Lore with a card under a character", g.eff_lore(w) == base + 1)

g = fresh()
r = put(g, "The Raven - Faithful Companion", 0); o = put(g, BIG, 1); s0 = g.eff_strength(o)
quest(g, r)
check("Raven: -1 Strength", g.eff_strength(o) == s0 - 1)
g.apply(("pass",))
check("Raven: lasts through the opponent's turn", g.eff_strength(o) == s0 - 1)
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Raven: ends at your next turn", g.eff_strength(o) == s0)

g = fresh()
sw = put(g, "Snow White - Inkdark Adventurer", 0)
dwarf = next(n for n, r in raw.items() if "Seven Dwarfs" in r.get("Classification", "") and r["Set"] != "15")
g.players[0].deck = [C(TOD)] * 5 + [C("Reveal to Me"), C(BIG), C(dwarf), C("Reveal to Me")]
quest(g, sw)
check("Snow White: takes a Dwarf and another character",
      sorted(c.name for c in g.players[0].hand) == sorted([dwarf, BIG]))
g = fresh()
sw = put(g, "Snow White - Inkdark Adventurer", 0)
g.players[0].deck = [C(TOD)] * 9
quest(g, sw)
check("Snow White: only one without a Dwarf", len(g.players[0].hand) == 1 and len(g.players[0].deck) == 8)

g = fresh()
loc = put_loc(g, "Phantasmal River - Eerie Waterfall", 0); l0 = g.loc_lore(loc)
a, b2 = put(g, TOD, 0), put(g, BIG, 0)
g.banish_char(a); g.banish_char(b2)
check("Phantasmal River: one card per turn, +1 Lore", len(loc.under) == 1
      and g.loc_lore(loc) == l0 + 1 and len(g.players[0].discard) == 1)
g.apply(("pass",))
g.banish_char(put(g, TOD, 0))
check("Phantasmal River: again on the opponent's turn", len(loc.under) == 2)
g.banish_char(put(g, TOD, 1))
check("Phantasmal River: not for opposing characters", len(loc.under) == 2)

# --- Amethyst -------------------------------------------------------------
MIM = "Madam Mim - Filling the Whole Shop"
other_mim = next(n for n in raw if n.startswith("Madam Mim - ") and n != MIM and raw[n]["Set"] != "15")
g = fresh(); ink(g, 0, 9)
g.players[0].deck = [C(BIG)] * 5 + [C(other_mim), C(TOD), C(MIM), C(TOD)]
play(g, MIM)
m = mine(g, "Madam Mim")[0]
check("Mim: both Mims from the top 4 go under her", len(m.boosted) == 2 and len(g.players[0].deck) == 7)
o = put(g, BIG, 1); t = put(g, BIG, 0, damage=2)
check("Mim: moves 1 damage", activate(g, m) and t.damage == 1 and o.damage == 1 and len(m.boosted) == 1
      and len(g.players[0].discard) == 1)
check("Mim: again while cards remain", activate(g, m) and o.damage == 2 and not m.boosted)
check("Mim: not without a card under her", not activate(g, m))

HYDRA = "Hydra - Many-Headed Monster"
g = fresh(active=1)
h = put(g, HYDRA, 0, exerted=True); h.boosted = [C(TOD), C(TOD)]
check("Hydra: +1/+1/+1 per card", (g.eff_strength(h), g.eff_willpower(h), g.eff_lore(h)) == (3, 3, 3))
atk = put(g, BIG, 1)
challenge(g, atk, h)
hs = mine(g, "Hydra")
check("Hydra: returns exerted with nothing under it", len(hs) == 1 and hs[0].uid != h.uid
      and hs[0].exerted and not hs[0].boosted and len(g.players[0].discard) == 2)
g = fresh(active=1)
h = put(g, HYDRA, 0, exerted=True); atk = put(g, BIG, 1)
challenge(g, atk, h)
check("Hydra: stays down without a card under it", not mine(g, "Hydra"))
g = fresh(active=1)
h = put(g, HYDRA, 0); h.boosted = [C(TOD)]
g.banish_char(h, cause="effect")
check("Hydra: only in a challenge", not mine(g, "Hydra"))
g = fresh(); ink(g, 0, 2); h = put(g, HYDRA, 0)
check("Hydra: Boost 2 offered", bool(acts(g, "boost")))

SPELL = "Reveal to Me"
g = fresh(); ink(g, 0, 4)
play(g, SPELL)
check("Reveal to Me: paid for, draws 2 and no lore", len(g.players[0].hand) == 2 and g.players[0].lore == 0)
g = fresh(); hold(g, SPELL)
j = put(g, "Jafar - Seeker of Knowledge", 0); big = put(g, BIG, 0); small = put(g, "Hydra - Many-Headed Monster", 0)
wet = put(g, "Megara - Double Agent", 0, turn=10)
cs = cast(g, SPELL)
check("Reveal to Me: castable by a Sorcerer or another character", {a[2] for a in cs} == {j.uid, big.uid})
g.apply(next(a for a in cs if a[2] == j.uid))
check("Reveal to Me: cast by a Sorcerer", j.exerted and g.players[0].lore == 1 and len(g.players[0].hand) == 2
      and g.players[0].discard[-1].name == SPELL)
g = fresh(); hold(g, SPELL); big = put(g, BIG, 0)
g.apply(cast(g, SPELL)[0])
check("Reveal to Me: cast by someone else, no lore", big.exerted and g.players[0].lore == 0
      and len(g.players[0].hand) == 2)
g = fresh(); hold(g, SPELL)
put(g, TOD, 0)
check("Reveal to Me: cost 3 can't cast it", not cast(g, SPELL))
check("Reveal to Me: a spell isn't a song", not C(SPELL).is_song and not acts(g, "sing"))

g = fresh()
s = put(g, "Stitch - Big Troublemaker", 0); o = put(g, BIG, 1, exerted=True)
quest(g, s); g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Stitch: they stay exerted", o.exerted)

PASCAL = "Pascal - Giant Chameleon"
g = fresh()
p_ = put(g, PASCAL, 0); t = put(g, TOD, 0); l0 = g.eff_lore(t)
check("Pascal: nothing under him", not activate(g, p_))
p_.under = [C(TOD)]
check("Pascal: +1 Lore and Evasive", activate(g, p_) and g.eff_lore(t) == l0 + 1 and g.has_evasive(t) and not p_.under)
g.apply(("pass",))
check("Pascal: until your next turn", g.has_evasive(t))
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Pascal: then it ends", not g.has_evasive(t) and g.eff_lore(t) == l0)
g = fresh(); p_ = put(g, PASCAL, 0); p_.under = [C(TOD)]
check("Pascal: needs another character", not activate(g, p_))

MEG = "Megara - Double Agent"
g = fresh(); meg = put(g, MEG, 0)
g.players[1].lore = 19; g.gain_lore(1, 5)
check("Megara: 24 isn't enough", g.winner is None)
put(g, MEG, 0)
g.gain_lore(1, 1)
check("Megara: two copies stack to 30", g.winner is None)
g.players[0].lore = 19; g.gain_lore(0, 1)
check("Megara: doesn't affect you", g.winner == 0)
g = fresh(active=1); meg = put(g, MEG, 0, exerted=True); atk = put(g, BIG, 1)
g.players[1].lore = 22
atk2 = put(g, "Megara - Double Agent", 1)               # Evasive attacker
challenge(g, atk2, meg)
check("Megara: once she's gone, 22 lore wins", not alive(g, meg) and g.winner == 1)

IAN = "Ian Lightfoot - Giant Wizard"


def flair(g, ian, mode):
    """Use MAGICAL FLAIR's `mode` (0 exert, 1 draw) if it is offered."""
    a = [x for x in g.legal_actions() if x[0] == "activate" and x[2:] == (ian.uid, mode)]
    if a:
        g.apply(a[0])
    return bool(a)


g = fresh(); ink(g, 0, 7); big = put(g, BIG, 1)
g.players[0].discard = [C(TOD), C(SPELL), C("Under the Sea")]
play(g, IAN); i = mine(g, "Ian Lightfoot")[0]
check("Ian: a spell goes from discard under him", [c.name for c in i.boosted] == [SPELL]
      and [c.name for c in g.players[0].discard] == [TOD, "Under the Sea"])
check("Ian: exert mode, without exerting or needing to dry", flair(g, i, 0) and big.exerted
      and not i.exerted and not i.boosted and g.players[0].discard[-1].name == SPELL)
check("Ian: nothing left under him", not flair(g, i, 1))
g = fresh(); ink(g, 0, 7); g.players[0].discard = [C(SPELL)]; hold(g, IAN)
g.apply(declined(g, IAN)[0])
check("Ian: may decline", not mine(g, "Ian Lightfoot")[0].boosted and len(g.players[0].discard) == 1)
g = fresh(); ink(g, 0, 7); g.players[0].discard = [C("Under the Sea")]; hold(g, IAN)
check("Ian: no spell in discard, nothing to choose", not declined(g, IAN))
g.apply(plays(g, IAN)[0])
check("Ian: an action that isn't a spell stays", not mine(g, "Ian Lightfoot")[0].boosted)
g = fresh(); i = put(g, IAN, 0); i.boosted = [C(TOD)] * 4
b1, b2 = put(g, BIG, 1), put(g, BIG, 1); n = len(g.players[0].hand)
check("Ian: each mode once a turn", flair(g, i, 1) and flair(g, i, 0) and not flair(g, i, 1)
      and not flair(g, i, 0) and len(i.boosted) == 2 and len(g.players[0].hand) == n + 1
      and b1.exerted + b2.exerted == 1)
i2 = put(g, IAN, 0); i2.boosted = [C(TOD)]
check("Ian: a second Ian chooses for himself", flair(g, i2, 1))
g.apply(("pass",)); g.apply(("pass",))
check("Ian: both modes again next turn", flair(g, i, 1) and flair(g, i, 0) and not i.boosted)
g = fresh(); i = put(g, IAN, 0); i.boosted = [C(TOD)]; put(g, BIG, 1, exerted=True)
check("Ian: no ready character to exert, not offered", not flair(g, i, 0) and flair(g, i, 1))
g = fresh(); ink(g, 0, 5); base = put(g, "Morph - Little Imitator", 0); hold(g, IAN)
g.apply(next(a for a in plays(g, IAN) if dict(a[2]).get("shift") == base.uid))
check("Ian: Shift 5 (on Morph) gives one use", flair(g, base, 1) and not flair(g, base, 0))

REG = "Ian Lightfoot - Regular-Sized Wizard"
g = fresh(); ink(g, 0, 3)
g.players[0].deck = [C(BIG), C(TOD), C(SPELL), C("Under the Sea"), C(TOD)]   # top is last
play(g, REG)
check("Regular Ian: takes the spell, the rest go to the bottom",
      [c.name for c in g.players[0].hand] == [SPELL] and len(g.players[0].deck) == 4
      and g.players[0].deck[-1].name == BIG)
g = fresh(); ink(g, 0, 3); g.players[0].deck = [C(TOD)] * 6; play(g, REG)
check("Regular Ian: no spell, no card", not g.players[0].hand and len(g.players[0].deck) == 6)
g = fresh(); ink(g, 0, 20); i = put(g, REG, 0); g.players[0].deck = [C(BIG)] * 20
play(g, "Under the Sea")
check("Regular Ian: an action that isn't a spell does nothing", not i.boosted)
play(g, SPELL)
check("Regular Ian: a spell puts the top card under him", [c.name for c in i.boosted] == [BIG])
play(g, SPELL)
check("Regular Ian: once a turn", len(i.boosted) == 1)
g = fresh(); ink(g, 0, 5); i = put(g, REG, 0); i.boosted = [C(BIG)]; hold(g, IAN)
g.players[0].discard = [C(SPELL)]
g.apply(next(a for a in plays(g, IAN) if dict(a[2]).get("shift") == i.uid))
check("Ian: Shift onto Regular Ian keeps the cards under him", i.card.name == IAN
      and schema.cards_under(i) == 3)

LITTLE, GIANT = "Stitch - Little Troublemaker", "Stitch - Giant Troublemaker"
g = fresh(); ink(g, 0, 2); o = put(g, BIG, 1); play(g, LITTLE)
check("Little Stitch: exerts an opposing character", o.exerted)
g = fresh(); ink(g, 0, 2); play(g, LITTLE)
check("Little Stitch: playable with no target", len(mine(g, "Stitch")) == 1)
g = fresh(); ink(g, 0, 5); base = put(g, LITTLE, 0); o = put(g, BIG, 1); hold(g, GIANT)
g.apply(next(a for a in plays(g, GIANT) if dict(a[2]).get("shift") == base.uid))
check("Giant Stitch: Shift 5 gives one use", activate(g, base) and o.exerted
      and not base.exerted and not activate(g, base))
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Giant Stitch: they stay exerted", g.active == 1 and o.exerted)
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Giant Stitch: for one turn only", g.active == 1 and not o.exerted)
g = fresh(); s = put(g, GIANT, 0); s.boosted = [C(TOD)] * 3
o1, o2 = put(g, BIG, 1), put(g, TOD, 1, exerted=True)
check("Giant Stitch: a second use takes another character", activate(g, s) and activate(g, s)
      and o1.exerted and {e["target"] for e in g.effects if e["kind"] == "no_ready"} == {o1.uid, o2.uid})
check("Giant Stitch: nobody left to freeze, not offered", not activate(g, s) and len(s.boosted) == 1)

# --- Emerald --------------------------------------------------------------
HEI = "Heihei - Giant Rooster"
g = fresh(); ink(g, 0, 6)
d = put(g, TOD, 0); d.boosted = [C(BIG)]
play(g, HEI)
h = mine(g, "Heihei")[0]
check("Heihei: takes a card from under an ally", h.boosted == [C(BIG)] and not d.boosted)
o = put(g, BIG, 1)
check("Heihei: returns an opposing character", activate(g, h) and not alive(g, o)
      and g.players[1].hand[-1].name == BIG and g.players[0].discard == [C(BIG)] and not h.exerted)
g = fresh(); ink(g, 0, 4)
base = put(g, "Heihei - Created by the Vine", 0); hold(g, HEI)
sh = [a for a in plays(g, HEI) if dict(a[2]).get("shift") == base.uid]
g.apply(sh[0]); o1, o2 = put(g, BIG, 1), put(g, TOD, 1)
check("Heihei: Shift 4 gives one use", activate(g, base) and not activate(g, base) and len(g.my_chars(1)) == 1)
g = fresh(); ink(g, 0, 6)
d = put(g, TOD, 0); d.boosted = [C(BIG)]; hold(g, HEI)
check("Heihei: taking the card is optional", bool(declined(g, HEI)))
g = fresh(); ink(g, 0, 6); hold(g, HEI); put(g, TOD, 0)
check("Heihei: no choice when nothing is under an ally", not declined(g, HEI))

g = fresh(); k = put(g, "Shere Khan - Ruthless Tycoon", 0)
g.players[0].hand = [C(TOD)] * 5; g.players[1].hand = [C(TOD)] * 6
g.apply(("pass",))
check("Shere Khan: both down to 3 (then P1 draws)", len(g.players[0].hand) == 3 and len(g.players[1].hand) == 4)
g.players[1].hand = [C(TOD)] * 6
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Shere Khan: not at the end of their turn", len(g.players[1].hand) == 6)

JACK = "Jack-Jack Parr - Giant Baby"
g = fresh(); j = put(g, JACK, 0)
check("Jack-Jack: nothing under him", not activate(g, j))
j.boosted = [C(TOD)]; weak, big = put(g, TOD, 1), put(g, BIG, 1)
# top 3: a cheap action, a character and Feeding Frenzy; a costlier action is 4th
g.players[0].deck = [C(TOD)] * 4 + [C("Under the Sea"), C("Sudden Chill"), C(BIG), C("Feeding Frenzy")]
check("Jack-Jack: plays the best action in the top 3 free", activate(g, j) and not alive(g, weak)
      and alive(g, big) and [c.name for c in g.players[0].discard] == [TOD, "Feeding Frenzy"])
check("Jack-Jack: the rest go to the bottom", len(g.players[0].deck) == 7
      and {c.name for c in g.players[0].deck[:2]} == {"Sudden Chill", BIG}
      and g.players[0].deck[-1].name == "Under the Sea" and not j.exerted)
check("Jack-Jack: once per card under him", not activate(g, j))
g = fresh(); j = put(g, JACK, 0); j.boosted = [C(TOD)]; g.players[0].deck = [C(BIG)] * 5
check("Jack-Jack: no action, no play", activate(g, j) and len(g.my_chars(0)) == 1 and len(g.players[0].deck) == 5)
g = fresh(); ink(g, 0, 5); base = put(g, "Jack-Jack Parr - Incredible Potential", 0); hold(g, JACK)
g.apply(next(a for a in plays(g, JACK) if dict(a[2]).get("shift") == base.uid))
check("Jack-Jack: Shift 5 gives one use", activate(g, base) and not activate(g, base))

# --- Ruby -----------------------------------------------------------------
g = fresh(); t = put(g, "Tigger - Eager Barbarian", 0, turn=10); w = put(g, TOD, 0, turn=10)
check("Tigger: quests the turn he's played", can_quest(g, t) and not can_quest(g, w))

FF = "Feeding Frenzy"
g = fresh(); ink(g, 0, 5)
own, weak, strong = put(g, TOD, 0), put(g, TOD, 1), put(g, BIG, 1)
low = put(g, BIG, 1); g.effects.append({"kind": "str", "target": low.uid, "amount": -9, "until": 0})
play(g, FF)
check("Feeding Frenzy: opposing characters with 2 Strength or less", not alive(g, weak) and not alive(g, low)
      and alive(g, strong) and alive(g, own) and g.players[0].ink_ready == 0)
check("Feeding Frenzy: uninkable, not a spell or song", not C(FF).inkable and not C(FF).is_spell and not C(FF).is_song)

DW = "The Seven Dwarfs - Found Family"
dwarfs = [n for n, r in raw.items() if "Seven Dwarfs" in r.get("Classification", "") and r["Set"] != "15"]
g = fresh(); ink(g, 0, 6)
d = put(g, dwarfs[0], 0); put(g, TOD, 0); hold(g, DW)
sh = [a for a in plays(g, DW) if dict(a[2]).get("shift")]
check("Seven Dwarfs: Shift 6 onto a Dwarf only", [dict(a[2])["shift"] for a in sh] == [d.uid])
g = fresh(); f = put(g, DW, 0)
g.players[0].discard = [C(n) for n in dwarfs[:3]] + [C(dwarfs[0]), C(TOD)]
check("Seven Dwarfs: +1 Lore per name", g.eff_lore(f) == 1 + len({C(n).base_name for n in dwarfs[:3]}))

LYLE = "Lyle Tiberius Rourke - In It for Himself"
for victim, gain in ((VILLAIN, 2), (TOD, 0)):
    g = fresh(); ink(g, 0, 4); v = put(g, victim, 0); g.players[1].lore = 5
    play(g, LYLE)
    check(f"Lyle: banishes {victim}", not alive(g, v) and g.players[1].lore == 3 and g.players[0].lore == gain)
g = fresh(); ink(g, 0, 4); g.players[1].lore = 5; hold(g, LYLE)
check("Lyle: no choice when alone", not declined(g, LYLE))
g.apply(plays(g, LYLE)[0])
check("Lyle: alone, nothing happens", g.players[1].lore == 5 and len(mine(g, "Lyle Tiberius Rourke")) == 1)
g = fresh(); ink(g, 0, 4); v = put(g, TOD, 0); hold(g, LYLE)
g.apply(declined(g, LYLE)[0])
check("Lyle: can decline", alive(g, v))

GAS = "Gaston - Ruthless Hunter"
g = fresh(); ink(g, 0, 3); v = put(g, TOD, 0); o = put(g, TOD, 1, exerted=True)
play(g, GAS); ga = mine(g, "Gaston")[0]
check("Gaston: 5 Strength and Rush", not alive(g, v) and g.eff_strength(ga) == 5 and can_challenge(g, ga, o))
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Gaston: this turn only", g.eff_strength(ga) == 2)

g = fresh(); ink(g, 0, 9); s = put(g, "Scar - Prowling the Inkdark", 0)
weak, strong = put(g, TOD, 1), put(g, BIG, 1); hold(g, "Scar - Undisputed Ruler")
g.apply(next(a for a in plays(g, "Scar - Undisputed Ruler") if dict(a[2]).get("shift")))
check("Scar PtI: exerts one with 1 Strength or less", weak.exerted and not strong.exerted)

SCAR = "Scar - Undisputed Ruler"
g = fresh(); s = put(g, SCAR, 0); o = put(g, TOD, 1, exerted=True); hold(g, VILLAIN); hold(g, TOD)
challenge(g, s, o)
check("Scar UR: plays a Villain free", len(g.my_chars(0)) == 2 and [c.name for c in g.players[0].hand] == [TOD])
g = fresh(); s = put(g, SCAR, 0); low = put(g, "Scar - Prowling the Inkdark", 0)
o = put(g, TOD, 1, exerted=True); hold(g, SCAR)
challenge(g, s, o)
check("Scar UR: or shifts one free", low.card.name == SCAR and len(g.my_chars(0)) == 2 and not low.exerted)
g = fresh(active=1); s = put(g, SCAR, 0, exerted=True); atk = put(g, TOD, 1); hold(g, VILLAIN)
challenge(g, atk, s)
check("Scar UR: only during your turn", not alive(g, atk) and len(g.players[0].hand) == 1)

# --- Sapphire -------------------------------------------------------------
MOANA = "Moana - Versatile Voyager"
g = fresh(); ink(g, 0, 5); g.players[0].ink_cards = [C(BIG)] * 5
g.players[0].hand = [C(TOD)] * 3; top = g.players[0].deck[-1]
play(g, MOANA)
pl = g.players[0]
check("Moana: hand and inkwell swap, plus the top card", pl.hand == [C(BIG)] * 5
      and pl.ink_cards == [C(TOD)] * 3 + [top] and pl.ink_total == 4 and pl.ink_ready == 0)
g = fresh(); ink(g, 0, 5); g.players[0].ink_cards = [C(BIG)] * 5; g.players[0].hand = [C(TOD)] * 3; hold(g, MOANA)
g.apply(declined(g, MOANA)[0])
check("Moana: can decline", g.players[0].ink_total == 5 and len(g.players[0].hand) == 3)
g = fresh(); ink(g, 0, 5); g.players[0].ink_cards = [C(BIG)] * 5; g.players[0].hand = [C(TOD)]
play(g, MOANA)
check("Moana: never leaves a tiny inkwell", g.players[0].ink_total == 5)

g = fresh(); ink(g, 0, 9); g.players[0].deck = [C(TOD)] * 6 + [C(BIG)] + [C(TOD)] * 4
play(g, "Jafar - Seeker of Knowledge")
check("Jafar: best of the top 5", [c.name for c in g.players[0].hand] == [BIG] and len(g.players[0].deck) == 10)

URS = "Ursula - Becoming Vanessa"
g = fresh(); ink(g, 0, 5); v = put(g, VILLAIN, 0); put(g, TOD, 0); o = put(g, BIG, 1); hold(g, URS)
sh = [a for a in plays(g, URS) if dict(a[2]).get("shift")]
check("Ursula: Villain Shift 5", [dict(a[2])["shift"] for a in sh] == [v.uid])
g.apply(sh[0])
check("Ursula: opposing character into their inkwell", not alive(g, o) and g.players[1].ink_total == 1
      and g.players[1].ink_ready == 0)
g = fresh(); ink(g, 0, 9); o = put(g, BIG, 1); play(g, URS)
check("Ursula: only if shifted", alive(g, o))

# --- Steel ----------------------------------------------------------------
g = fresh(); pe = put(g, "Pete - Intimidating Guard", 1, exerted=True)
a3, a8 = put(g, TOD, 0), put(g, BIG, 0)
check("Pete: cost 3 can't challenge him", not can_challenge(g, a3, pe) and can_challenge(g, a8, pe))

REX = "Rex - Ultimate Dinosaur"
g = fresh(); ink(g, 0, 9); play(g, REX); r = mine(g, "Rex")[0]
check("Rex: draws 2", len(g.players[0].hand) == 2)
g.players[0].hand.append(C(TOD)); g.banish_char(r)
check("Rex: discards 2 when banished", len(g.players[0].hand) == 1)
g.players[0].hand = []; g.banish_char(put(g, REX, 0))
check("Rex: empty hand is fine", not g.players[0].hand)

g = fresh(); ink(g, 0, 9); a, o = put(g, BIG, 0), put(g, BIG, 1); play(g, "Chernabog - Emerging Evil")
check("Chernabog: 2 to everyone, Resist +2 saves him", a.damage == o.damage == 2
      and mine(g, "Chernabog")[0].damage == 0)

TINK = "Tinker Bell - Return of the Giant Fairy"
g = fresh(); ink(g, 0, 3); play(g, TINK); t = mine(g, "Tinker Bell")[0]
check("Tinker Bell: a card goes under her", len(t.boosted) == 1 and len(g.players[0].deck) == 19)
t.turn_played = 1; o1, o2 = put(g, BIG, 1), put(g, BIG, 1)
quest(g, t)
check("Tinker Bell: questing deals 1 to each", o1.damage == o2.damage == 1 and not t.boosted)
g = fresh(); t = put(g, TINK, 0); t.boosted = [C(TOD)]
o1, o2 = put(g, TOD, 1, exerted=True, damage=1), put(g, BIG, 1)
challenge(g, t, o1)
check("Tinker Bell: challenging deals it before damage", not alive(g, o1) and o2.damage == 1 and t.damage == 0)
g = fresh(); t = put(g, TINK, 0); o = put(g, BIG, 1); quest(g, t)
check("Tinker Bell: nothing under her, no damage", o.damage == 0)

MEAN = "Mean As He Was Ruthless"
g = fresh(); ink(g, 0, 3); big = put(g, BIG, 1); play(g, MEAN)
check("Mean As He Was Ruthless: 2 damage and an ink drop", big.damage == 2
      and g.players[0].ink_drops == 1 and g.players[0].ink_well == 0)
g = fresh(); s, o = put(g, TOD, 0), put(g, TOD, 1); hold(g, MEAN)
g.apply(acts(g, "sing", MEAN)[0])
check("Mean As He Was Ruthless: a song, sung by cost 3", C(MEAN).is_song and not C(MEAN).inkable
      and s.exerted and not alive(g, o) and g.players[0].ink_drops == 1)

# --- the January 1 leaks ---------------------------------------------------
TRIX = "Trixie - Fully Armored Dinosaur"
g = fresh(); t = put(g, TRIX, 0); weak = put(g, TOD, 1, exerted=True)
challenge(g, t, weak)
check("Trixie: 2 lore for a small one", not alive(g, weak) and g.players[0].lore == 2)
g = fresh(); t = put(g, TRIX, 0); o = put(g, BIG, 1, exerted=True, damage=6)
challenge(g, t, o)
check("Trixie: 5 lore for 5 Strength, Resist 1", not alive(g, o) and g.players[0].lore == 5
      and t.damage == 4)
g = fresh(); t = put(g, TRIX, 0); o = put(g, TOD, 1, exerted=True)
g.effects.append({"kind": "str", "target": o.uid, "amount": 4, "until": 1})
challenge(g, t, o)
check("Trixie: counts the Strength it had, buffs included", g.players[0].lore == 5)
g = fresh(active=1); t = put(g, TRIX, 0, exerted=True); o = put(g, TOD, 1)
challenge(g, o, t)
check("Trixie: only on your turn", not alive(g, o) and g.players[0].lore == 0)

GEM = "Phoenix Gem"


def gem(g, it, mode):
    a = [x for x in g.legal_actions() if x[0] == "activate" and x[2:] == (it.uid, mode)]
    if a:
        g.apply(a[0])
    return bool(a)


g = fresh(); ink(g, 0, 2); it = put_item(g, GEM, 0); b = put(g, BIG, 0, damage=7)
check("Phoenix Gem: removes all damage", gem(g, it, 0) and b.damage == 0 and it.exerted)
g = fresh(); ink(g, 0, 5); it = put_item(g, GEM, 0); g.players[0].discard = [C(TRIX), C(TOD), C(IAN)]
check("Phoenix Gem: best character with cost 6 or less, then gone", gem(g, it, 1)
      and len(mine(g, "Trixie")) == 1 and not g.items[0]
      and sorted(c.name for c in g.players[0].discard) == sorted([TOD, IAN, GEM]))
g = fresh(); ink(g, 0, 9); it = put_item(g, GEM, 0); g.players[0].discard = [C(IAN), C(SPELL)]
check("Phoenix Gem: nothing to heal or play, not offered", not gem(g, it, 0) and not gem(g, it, 1))

INSP = "Barley Lightfoot - Inspiring Paladin"
g = fresh(); ink(g, 0, 3); pas = put(g, PASCAL, 0); n = len(g.players[0].deck); play(g, INSP)
check("Inspiring Barley: the top card goes under one that uses it", len(pas.boosted) == 1
      and len(g.players[0].deck) == n - 1)
pas.boosted.append(C(TOD)); h = len(g.players[0].hand)
check("Inspiring Barley: draws when a card leaves from under", activate(g, pas)
      and len(g.players[0].hand) == h + 1)
check("Inspiring Barley: once per turn", activate(g, pas) and len(g.players[0].hand) == h + 1)
g = fresh(); ink(g, 0, 3); hold(g, INSP); n = len(g.players[0].deck); g.apply(declined(g, INSP)[0])
check("Inspiring Barley: may decline", len(g.players[0].deck) == n)
g = fresh(); put(g, INSP, 0); tk = put(g, "Tinker Bell - Return of the Giant Fairy", 0)
put(g, BIG, 1); tk.boosted = [C(TOD)]; h = len(g.players[0].hand); quest(g, tk)
check("Inspiring Barley: GIANT SWIPE counts too", not tk.boosted and len(g.players[0].hand) == h + 1)
g = fresh(); put(g, INSP, 0); pas = put(g, PASCAL, 0); pas.boosted = [C(TOD)]
h = len(g.players[0].hand); g.banish_char(pas)
check("Inspiring Barley: not when a whole stack is banished", len(g.players[0].hand) == h)

QUEEN = "Queen of Hearts - Entitled Ruler"
g = fresh(); ink(g, 0, 4); o = put(g, BIG, 1); own = put(g, "Kuzco - Adorable Emperor", 0); play(g, QUEEN)
q = mine(g, "Queen of Hearts")[0]
check("Queen of Hearts: -10 Strength, and 0 Strength is Adventurous", g.eff_strength(o) == 0
      and abilities.has_adventurous(g, o))
check("Queen of Hearts: not herself or your own", not abilities.has_adventurous(g, q)
      and g.eff_strength(own) == 0 and not abilities.has_adventurous(g, own))
mark = put(g, TOD, 0, exerted=True)
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Queen of Hearts: it can't challenge and must quest", not can_challenge(g, o, mark)
      and can_quest(g, o) and ("pass",) not in g.legal_actions())
quest(g, o); g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Queen of Hearts: until your next turn", g.active == 0 and g.eff_strength(o) == 5
      and not abilities.has_adventurous(g, o))
quest(g, q)
check("Queen of Hearts: again when she quests", g.eff_strength(o) == 0)

WITCH = "Ursula - Giant Sea Witch"
g = fresh(); w = put(g, WITCH, 0); g.discard_card(1, C(TOD)); g.discard_card(1, C(TOD))
check("Giant Ursula: a card under her per card they discard", len(w.boosted) == 2
      and g.eff_strength(w) == 5 and g.eff_willpower(w) == 5)
g.discard_card(0, C(TOD))
check("Giant Ursula: not for your own discards", len(w.boosted) == 2)
g = fresh(active=1); w = put(g, WITCH, 0); g.discard_card(1, C(TOD))
check("Giant Ursula: only on your turn", not w.boosted)

HAD = "Hades - Dark Usurper"
INF = CardDB("card_lists/master_list-infinity.json")
TITANS = [INF.get(n) for n in ("Hydros - Ice Titan", "Stratos - Tornado Titan", "Lythos - Rock Titan",
                               "Pyros - Lava Titan", "Arges - The Cyclops")]
g = fresh(); ink(g, 0, 8); h = put(g, HAD, 0); g.players[0].ink_cards = TITANS[:4] * 2
quest(g, h)
check("Dark Usurper: 4 names don't win, and it isn't revealed", g.winner is None
      and g.players[0].lore == 2 and g.players[0].ink_ready == 8)
g = fresh(); ink(g, 0, 8); h = put(g, HAD, 0); g.players[0].ink_cards = TITANS + [C(TOD)] * 3
quest(g, h)
check("Dark Usurper: 5 different Titans win the game", g.winner == 0)

PLOT = "Hades - Underworld Plotter"
g = fresh(); ink(g, 0, 8); play(g, PLOT)
check("Underworld Plotter: alone, no card", not g.players[0].hand)
play(g, PLOT)
check("Underworld Plotter: draws with another Villain", len(g.players[0].hand) == 1)
CRU = "Cruella De Vil - Furious Shopper"
g = fresh(); c = put(g, CRU, 0); b = put(g, BIG, 0); quest(g, c)
check("Cruella: the damage goes where it hurts least", b.damage == 1 and c.damage == 0)
for n in ("Feral Unicorns - Dangerous Pests", "The Dark Illuminary - Hades's Stronghold"):
    check(f"{n}: unknown text is flagged", "Description" in raw[n]["_Guessed"] and C(n).placeholder)
ALOFT = "Aloft Elevar"
g = fresh(); ink(g, 0, 2); own = put(g, BIG, 0); play(g, ALOFT)
check("Aloft Elevar: paid for, only draws", len(g.players[0].hand) == 1 and not abilities.has_evasive(g, own))
g = fresh(); own, mim = put(g, BIG, 0), put(g, "Ian Lightfoot - Regular-Sized Wizard", 0); hold(g, ALOFT)
g.apply(next(a for a in cast(g, ALOFT) if a[2] == own.uid))
check("Aloft Elevar: cast by neither, only draws", own.exerted and len(g.players[0].hand) == 1
      and not any(abilities.has_evasive(g, c) for c in (own, mim)))
g = fresh(); own, ian = put(g, BIG, 0), put(g, "Ian Lightfoot - Regular-Sized Wizard", 0); hold(g, ALOFT)
g.apply(next(a for a in cast(g, ALOFT) if a[2] == ian.uid))
ev = [c for c in (own, ian) if abilities.has_evasive(g, c)]
check("Aloft Elevar: a Sorcerer also gives Evasive to one of yours", len(ev) == 1
      and len(g.players[0].hand) == 1 and len(ian.boosted) == 1)
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Aloft Elevar: through the opponent's turn", g.active == 1 and abilities.has_evasive(g, ev[0]))
g.apply(next(a for a in g.legal_actions() if a[0] == "pass"))
check("Aloft Elevar: until your next turn", g.active == 0 and not abilities.has_evasive(g, ev[0]))
ASC = "The Illuminary Ascends"
for n, got in ((25, 10), (4, 4)):
    g = fresh(); ink(g, 0, 9); pl = g.players[0]; pl.deck = [C(TOD)] * n
    k = len(pl.ink_cards); play(g, ASC)
    check(f"The Illuminary Ascends: {got} exerted ink from a {n}-card deck", pl.ink_total == 9 + got
          and pl.ink_ready == 0 and len(pl.ink_cards) == k + got and len(pl.deck) == n - got)
JAF, VAN, KHAN, RIV = (C(n) for n in ("Jafar - Seeker of Knowledge", URS, "Shere Khan - Ruthless Tycoon",
                                      "Phantasmal River - Eerie Waterfall"))
check("real numbers replaced the guesses", not any(c.placeholder for c in (JAF, VAN, KHAN, RIV))
      and (JAF.cost, JAF.inkable, JAF.lore) == (5, False, 2)
      and (VAN.cost, VAN.inkable, VAN.strength, VAN.willpower) == (5, True, 5, 5)
      and (RIV.inkable, RIV.willpower, RIV.lore) == (True, 7, 1))

# --- whole games ------------------------------------------------------------
def deck(inks):
    names = [n for n in s15 if db.get(n).ink_types <= set(inks)]
    names += sorted(n for n, r in core.items() if set(r["InkType"].split(";")) <= set(inks)
                    and is_covered(db.get(n)))[:40]
    out = [db.get(n) for n in names for _ in range(4)]
    return out[:60]


pairs = [("Amber", "Amethyst"), ("Emerald", "Ruby"), ("Sapphire", "Steel"), ("Amethyst", "Steel"),
         ("Amber", "Ruby"), ("Emerald", "Sapphire")]
bad = []
for seed in range(60):
    a, b = random.Random(seed).sample(pairs, 2)
    A_, B_ = deck(a), deck(b)
    g = Game(A_, B_, seed=seed); g.start(); rng = random.Random(seed)
    total = [len(A_), len(B_)]
    try:
        for step in range(3000):
            if g.winner is not None:
                break
            g.apply(greedy_policy(g, rng, 0.3))
            if step % 7 == 0:
                for q in (0, 1):
                    pl = g.players[q]
                    n = len(pl.deck) + len(pl.hand) + len(pl.discard) + len(pl.ink_cards)
                    n += sum(1 + schema.cards_under(x) for x in
                             g.my_chars(q) + g.my_locs(q) + list(g.items[q]))
                    if n != total[q] or len(pl.ink_cards) != pl.ink_total or pl.ink_well > pl.ink_total:
                        raise AssertionError(f"cards: P{q} {n}/{total[q]}, ink {len(pl.ink_cards)}/{pl.ink_total}")
        else:
            bad.append((seed, "no winner"))
    except Exception as e:                       # noqa: BLE001
        bad.append((seed, repr(e)))
check("60 random games finish and no card is lost or duplicated", not bad, bad[:3])

done()
