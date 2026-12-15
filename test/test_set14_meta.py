"""Forced-scenario tests for the Set 14 meta-deck cards and the engine
mechanics they need (ink drops, Adventurous, Stone by Day, Remember Me, ...).

Run:  python3 test/test_set14_meta.py
Uses card_lists/master_list-core.json and the lists in meta_decks/.
"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from lorcana.cards import CardDB, parse_decklist
from lorcana.engine import Game, CharInPlay, LocInPlay, ItemInPlay
from lorcana import abilities, schema

db = CardDB("card_lists/master_list-core.json")
deckA, _, _ = parse_decklist("meta_decks/set14meta_amber-emerald_circle.txt", db)
deckB, _, _ = parse_decklist("meta_decks/set14meta_amber-sapphire_detectives.txt", db)
C = lambda n: db.get(n)
PASS, FAIL = 0, []


def check(name, cond, info=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} {info}")


def fresh(active=0):
    g = Game(deckA, deckB, seed=1)
    g.turn = 10
    g.active = active
    for p in (0, 1):
        g.players[p].deck = list((deckA if p == 0 else deckB)[:20])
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


def put_item(g, name, owner, turn=1):
    it = ItemInPlay(g.next_uid(), C(name), owner, turn)
    g.items[owner].append(it)
    return it


def ink(g, p, n):
    g.players[p].ink_total = n
    g.players[p].ink_well = n


def play(g, name, p=0, **params):
    g.players[p].hand.append(C(name))
    acts = [a for a in g.legal_actions() if a[0] == "play" and a[1] == name]
    assert acts, f"{name} not playable: {g.legal_actions()}"
    g.apply(acts[0])


# --- every meta-deck card resolves in the DB --------------------------------
import glob
for path in sorted(glob.glob("meta_decks/*.txt")):
    cards, errs, warns = parse_decklist(path, db)
    check(f"{path} parses", not errs and len(cards) == 60, errs)

# --- ink drops ---------------------------------------------------------------
g = fresh()
ink(g, 0, 2)
g.gain_ink_drop(0, 2)
pl = g.players[0]
check("drops add to available ink", pl.ink_ready == 4)
g.pay_ink(0, 3)
check("well spent before drops", pl.ink_well == 0 and pl.ink_drops == 1)
c2 = g.clone()
check("clone keeps drops", c2.players[0].ink_drops == 1 and c2.players[0].ink_well == 0)
g.end_turn(); g.end_turn()
check("drops persist across turns", g.players[0].ink_drops == 1
      and g.players[0].ink_well == g.players[0].ink_total)

# --- Mickey Mouse - Best in Town: Adventurous + HOT DOG! ---------------------
g = fresh()
m = put(g, "Mickey Mouse - Best in Town", 0)
foe = put(g, "Tod - Clever Fox", 1, exerted=True)
acts = g.legal_actions()
check("Adventurous: can't challenge", not any(a[0] == "challenge" and a[1] == m.uid for a in acts))
check("Adventurous: must quest (no pass)", not any(a[0] == "pass" for a in acts)
      and any(a[0] == "quest" and a[1] == m.uid for a in acts))
g.apply(("quest", m.uid))
check("Adventurous: pass allowed after quest", any(a[0] == "pass" for a in g.legal_actions()))
d0, d1 = g.players[0].ink_drops, g.players[1].ink_drops
g.apply(("pass",))
check("HOT DOG: each player gets an ink drop",
      g.players[0].ink_drops == d0 + 1 and g.players[1].ink_drops == d1 + 1)

# --- Merlin's Shop and Smithy ------------------------------------------------
g = fresh()
ink(g, 0, 6)
shop = put_loc(g, "Merlin's Shop and Smithy - Magical Market", 0)
a = put(g, "Tod - Clever Fox", 0)
b = put(g, "Angel - Siren Singer", 0)
h, lore = len(g.players[0].hand), g.players[0].lore
g.apply(("move", a.uid, shop.uid))
check("Shop: draw + 1 lore on move", len(g.players[0].hand) == h + 1 and g.players[0].lore == lore + 1)
g.apply(("move", b.uid, shop.uid))
check("Shop: once per turn", len(g.players[0].hand) == h + 1 and g.players[0].lore == lore + 1)

# --- Hyperia City Express ----------------------------------------------------
g = fresh()
shop = put_loc(g, "Merlin's Shop and Smithy - Magical Market", 0)
exp = put_item(g, "Hyperia City Express", 0)
a = put(g, "Tod - Clever Fox", 0)
check("Express: +2 Willpower to Hyperia City location", g.eff_loc_willpower(shop) == 8)
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == exp.uid]
check("Express: activation offered", len(acts) == 1)
h = len(g.players[0].hand)
g.apply(acts[0])
check("Express: free move triggers Shop", a.location == shop.uid and len(g.players[0].hand) == h + 1
      and exp.exerted and g.players[0].ink_ready == 0)

# --- Strike a Good Match -----------------------------------------------------
g = fresh(); ink(g, 0, 2)
g.players[0].hand = [C("Tod - Clever Fox")]
play(g, "Strike a Good Match")
check("Strike: draw 2 discard 1", len(g.players[0].hand) == 2
      and len(g.players[0].discard) == 2)

# --- Stone by Day / Angela / Demona IS ---------------------------------------
g = fresh(active=1)
dem = put(g, "Demona - Imperious Spellcaster", 0, exerted=True)
g.players[0].hand = [C("Tod - Clever Fox")] * 3
g.end_turn()
check("Stone by Day: no ready with 3+ cards", dem.exerted)
g = fresh(active=1)
dem = put(g, "Demona - Imperious Spellcaster", 0, exerted=True)
put(g, "Angela - Night Warrior", 0)
g.players[0].hand = [C("Tod - Clever Fox")] * 3
g.end_turn()
check("Angela ETERNAL NIGHT removes Stone by Day", not dem.exerted)

g = fresh(); ink(g, 0, 3)
gol = put(g, "Goliath - Transformed Warrior", 0, turn=10)   # played this turn
dem = put(g, "Demona - Imperious Spellcaster", 0)
g.players[0].hand = [C("Tod - Clever Fox"), C("Strike a Good Match")]
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == dem.uid]
check("Demona IS: activation offered", len(acts) == 1)
g.apply(acts[0])
check("Demona IS: discard + wet Gargoyle gets Rush & Evasive",
      len(g.players[0].hand) == 1 and g.has_rush(gol) and g.has_evasive(gol))

# Angela SHADOW POWER
g = fresh(); ink(g, 0, 3)
big = put(g, "Prince Phillip - Vanquisher of Foes", 0)
play(g, "Angela - Night Warrior")
check("Angela: Challenger +2 / Resist +2", abilities.challenger_bonus(g, big) == 2
      and g.eff_resist(big) >= 2)

# --- Goliath - Transformed Warrior -------------------------------------------
g = fresh()
gol = put(g, "Goliath - Transformed Warrior", 0)
gol.damage = 3
foe = put(g, "Tod - Clever Fox", 1)
g.players[0].hand = [C("Tod - Clever Fox")]
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == gol.uid]
check("Goliath TW: offered when damaged", len(acts) == 1)
g.apply(acts[0])
check("Goliath TW: moves 2 damage (banishes 2-will Tod)", gol.damage == 1 and foe.uid not in g.chars)
check("Goliath TW: once per turn",
      not any(x[0] == "activate" and x[2] == gol.uid for x in g.legal_actions()))

# --- Goliath - Clan Leader ---------------------------------------------------
g = fresh()
put(g, "Goliath - Clan Leader", 0)
g.players[0].hand = [C("Tod - Clever Fox")] * 5
g.players[1].hand = []
g.apply(("pass",))
check("Clan Leader: active player discards to 2", len(g.players[0].hand) == 2)
# P1's turn now: they drew 1 at start; at their end they draw up to 2
g.apply(("pass",))
check("Clan Leader: opponent draws up to 2 at their end", len(g.players[1].hand) == 2)

# --- Lionheart ---------------------------------------------------------------
g = fresh(); ink(g, 0, 6)
a = put(g, "Tod - Clever Fox", 0); b = put(g, "Angel - Siren Singer", 0)
la, lb = g.eff_lore(a), g.eff_lore(b)
play(g, "Lionheart - Incumbent Mayor")
check("Lionheart: +1 lore to 2", g.eff_lore(a) == la + 1 and g.eff_lore(b) == lb + 1)

# --- Flash -------------------------------------------------------------------
g = fresh()
t = put(g, "Taran - Magically Armed", 1, turn=10)
check("Taran has printed Rush", g.has_rush(t))
put(g, "Flash - Efficient Clerk", 0)
check("Flash: all characters lose Rush", not g.has_rush(t))

# --- Peter Pan's Shadow ------------------------------------------------------
g = fresh(); ink(g, 0, 3)
foe = put(g, "Tod - Clever Fox", 1)
play(g, "Peter Pan's Shadow - Elusive Prankster")
check("Shadow: exerts chosen opposing", foe.exerted)

# --- Toulouse ----------------------------------------------------------------
g = fresh(); ink(g, 0, 2)
play(g, "Toulouse - Rough and Tumble")
g.end_turn()
ink(g, 1, 5)
g.players[1].hand = [C("Strike a Good Match"), C("Intimidation Tactics")]
put(g, "Angel - Siren Singer", 1)
acts = g.legal_actions()
check("Toulouse: opponent can't play or sing actions",
      not any(a[0] in ("play", "sing") and a[1] in ("Strike a Good Match", "Intimidation Tactics")
              for a in acts))
g.end_turn()
g.end_turn()
check("Toulouse: lock ends at your next turn",
      any(a[0] == "play" and a[1] == "Intimidation Tactics" for a in g.legal_actions()) or g.active != 1)

# --- Mickey Mouse - Amber Champion -------------------------------------------
g = fresh()
mk = put(g, "Mickey Mouse - Amber Champion", 0)
tod = put(g, "Angel - Siren Singer", 0)      # Amber, 2 Willpower
check("Amber Champion: +2 Willpower to other Amber", g.eff_willpower(tod) == 4)
check("Amber Champion: non-Amber unaffected",
      g.eff_willpower(put(g, "Tod - Clever Fox", 0)) == 2)
check("Amber Champion: no Singer 8 with 1 other Amber", abilities.singer_value(g, mk) == 4)
put(g, "Higgins - Undercover Officer", 0)     # Amber
check("Amber Champion: Singer 8 with 2 other Amber", abilities.singer_value(g, mk) == 8)

# --- Remember Me -------------------------------------------------------------
g = fresh(); ink(g, 0, 10)
g.players[0].discard = [C("Tod - Clever Fox"), C("Angel - Siren Singer")]
play(g, "Remember Me")
acts = [a for a in g.legal_actions() if a[0] == "play_discard"]
check("Remember Me: discard characters playable", len(acts) == 2)
g.apply(("play_discard", "Tod - Clever Fox"))
tods = [c for c in g.my_chars(0) if c.card.base_name == "Tod"]
check("Remember Me: enters exerted", tods and tods[0].exerted)
g.players[0].hand.append(C("Tod - Clever Fox"))
check("Remember Me: same name blocked", not any(a[0] == "play" and a[1] == "Tod - Clever Fox"
                                               for a in g.legal_actions()))

# --- Max Goof - Karaoke Star -------------------------------------------------
g = fresh(); ink(g, 0, 3)
g.players[0].hand = [C("Strike a Good Match")]
play(g, "Max Goof - Karaoke Star")
mx = [c for c in g.my_chars(0) if c.card.name == "Max Goof - Karaoke Star"][0]
check("Karaoke: discard song draw 2", len(g.players[0].hand) == 2
      and C("Strike a Good Match") in g.players[0].discard)
base = g.eff_lore(mx)
g.players[0].discard += [C("Circle of Life")] * 4
check("Karaoke: +3 lore with 5 songs in discard", g.eff_lore(mx) == base + 3)

# --- Shere Khan --------------------------------------------------------------
g = fresh(); ink(g, 0, 4)
att = put(g, "Prince Phillip - Vanquisher of Foes", 0)
foe = put(g, "Tod - Clever Fox", 1)          # ready
check("ready target not challengeable before", not any(a[0] == "challenge" and a[1] == att.uid
                                                       for a in g.legal_actions()))
play(g, "Shere Khan - Khan Industries CEO")
ch = [a for a in g.legal_actions() if a[0] == "challenge" and a[1] == att.uid]
check("Shere Khan: can challenge ready", len(ch) >= 1)
d = g.players[0].ink_drops
g.apply(ch[0])
check("Shere Khan: ally banish gives ink drop", foe.uid not in g.chars and g.players[0].ink_drops == d + 1)

# --- Rivera Family Photo / The Torn Corner -----------------------------------
g = fresh(); ink(g, 0, 2)
photo = put_item(g, "Rivera Family Photo", 0)
torn = C("The Torn Corner")
g.players[0].deck = list(deckA[:10]) + [torn, C("Tod - Clever Fox")]
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == photo.uid]
g.apply(acts[0])
check("Photo: mills 2 (<10 in discard)", len(g.players[0].discard) == 1)
check("Torn Corner: milled with Photo -> played free",
      any(i.card.name == "The Torn Corner" for i in g.items[0]))
g = fresh(); ink(g, 0, 2)
photo = put_item(g, "Rivera Family Photo", 0)
g.players[0].discard = list(deckA[:10])
lore = g.players[0].lore
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == photo.uid]
g.apply(acts[0])
check("Photo: gains lore with 10+ in discard", g.players[0].lore == lore + 1)
tc = put_item(g, "The Torn Corner", 0)
h = len(g.players[0].hand)
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == tc.uid]
g.apply(acts[0])
check("Torn Corner: draws with 10+ in discard", len(g.players[0].hand) == h + 1)

# --- Pudge -------------------------------------------------------------------
g = fresh(); ink(g, 0, 0)
g.players[0].hand = [C("Pudge - Controls the Weather")]
check("Pudge: not free without Lilo", not any(a[0] == "play" for a in g.legal_actions()))
put(g, "Lilo - Snow Artist", 0)
check("Pudge: free with Lilo", any(a[0] == "play" and a[1].startswith("Pudge") for a in g.legal_actions()))

# --- Aladdin & Genie ---------------------------------------------------------
g = fresh(); ink(g, 0, 5)
g.players[0].hand = [C("Prince Phillip - Vanquisher of Foes"), C("Tod - Clever Fox")]
play(g, "Aladdin & Genie - Mischievous Pals")
check("A&G: bottoms 1 expensive, draws 2", len(g.players[0].hand) == 3
      and C("Prince Phillip - Vanquisher of Foes") not in g.players[0].hand)

# --- Taran -------------------------------------------------------------------
g = fresh(); ink(g, 0, 5)
g.players[1].discard = [C("Tod - Clever Fox"), C("Circle of Life"), C("Ancestral Guitar")]
play(g, "Taran - Magically Armed")
check("Taran: 2 from opponent's discard to bottom", len(g.players[1].discard) == 1)

# --- Above the Crowd / Intimidation Tactics / Spooky Sight -------------------
g = fresh(); ink(g, 0, 5)
small = put(g, "Tod - Clever Fox", 1); bigf = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Above the Crowd")
check("Above the Crowd: bottoms <=3 Str", small.uid not in g.chars and bigf.uid in g.chars
      and g.players[1].deck[0].name == "Tod - Clever Fox")
g = fresh(); ink(g, 0, 2)
small = put(g, "Tod - Clever Fox", 1)
play(g, "Intimidation Tactics")
check("Intimidation Tactics: banish <=2 Str", small.uid not in g.chars)
g = fresh(); ink(g, 0, 6)
mine = put(g, "Tod - Clever Fox", 0); theirs = put(g, "Higgins - Undercover Officer", 1)
keep = put(g, "Prince Phillip - Vanquisher of Foes", 1)
t0, t1 = g.players[0].ink_total, g.players[1].ink_total
play(g, "Spooky Sight")
check("Spooky Sight: cost<=3 to owners' inkwells", mine.uid not in g.chars and theirs.uid not in g.chars
      and keep.uid in g.chars and g.players[0].ink_total == t0 + 1 and g.players[1].ink_total == t1 + 1)

# --- Everyone Knows Juanita --------------------------------------------------
g = fresh(); ink(g, 0, 5)
play(g, "Everyone Knows Juanita")
check("Juanita: draw 2", len(g.players[0].hand) == 2)
g = fresh(); ink(g, 0, 5)
g.players[0].discard = list(deckA[:10])
play(g, "Everyone Knows Juanita")
check("Juanita: draw 3 with 10+ discard", len(g.players[0].hand) == 3)

# --- Mulan - Martial Arts Master ---------------------------------------------
g = fresh(); ink(g, 0, 4)
att = put(g, "Prince Phillip - Vanquisher of Foes", 0)
foe = put(g, "Tod - Clever Fox", 1, exerted=True)
s0 = g.eff_strength(att)
play(g, "Mulan - Martial Arts Master")
check("Mulan: +2 Str", g.eff_strength(att) == s0 + 2)
h = len(g.players[0].hand)
g.apply(("challenge", att.uid, "char", foe.uid))
check("Mulan: granted draw on challenge", len(g.players[0].hand) == h + 1)
g = fresh(); ink(g, 0, 3)
mu = put(g, "Mulan - Martial Arts Master", 0)
play(g, "Tod - Clever Fox")
newb = [c for c in g.my_chars(0) if c.card.base_name == "Tod"][0]
g.apply(("quest", mu.uid))
check("Mulan: quest gives Rush to a fresh character", g.has_rush(newb))

# --- Wasabi ------------------------------------------------------------------
g = fresh()
w = put(g, "Wasabi - Called into Battle", 0)
check("Wasabi: base 4 Str", g.eff_strength(w) == 4)
g.gain_ink_drop(0, 1)
check("Wasabi: +2 Str with an ink drop", g.eff_strength(w) == 6)
f1 = put(g, "Tod - Clever Fox", 1, exerted=True)
f2 = put(g, "Prince Phillip - Vanquisher of Foes", 1)   # 6 Willpower, no Ward
g.apply(("challenge", w.uid, "char", f1.uid))
check("Wasabi TWIN BLADES: damage = Str to another", f2.uid not in g.chars or f2.damage >= 6)

# --- Merlin - Profoundly Curious ---------------------------------------------
g = fresh(); ink(g, 0, 4)
play(g, "Merlin - Profoundly Curious")
check("Merlin: ink drop on play", g.players[0].ink_drops == 1)
mer = [c for c in g.my_chars(0) if c.card.base_name == "Merlin"][0]
mer.turn_played = 1
h = len(g.players[0].hand)
g.apply(("quest", mer.uid))
check("Merlin: draw on quest", len(g.players[0].hand) == h + 1)

# --- Aurora - Delightful Musician --------------------------------------------
g = fresh(); ink(g, 0, 5)
play(g, "Strike a Good Match")
play(g, "Aurora - Delightful Musician")
check("Aurora: song played this turn returns to hand",
      any(c.name == "Strike a Good Match" for c in g.players[0].hand))
lore = g.players[0].lore
g.apply(("pass",))
check("Aurora: +1 lore at end of turn after a song", g.players[0].lore == lore + 1)

# --- Don Karnage - Debonair Pirate -------------------------------------------
g = fresh(); ink(g, 0, 6)
f = put(g, "Flash - Efficient Clerk", 1)   # Resist +1
play(g, "Don Karnage - Debonair Pirate")
check("Karnage: 1 damage ignoring Resist", f.damage == 1)
dk = [c for c in g.my_chars(0) if c.card.base_name == "Don Karnage"][0]
l0 = g.eff_lore(f)
dk.exerted = True
check("Karnage SO SUAVE: damaged opposing -1 Lore while exerted", g.eff_lore(f) == l0 - 1)

# --- Ancestral Guitar --------------------------------------------------------
g = fresh(); ink(g, 0, 3)
put(g, "Tod - Clever Fox", 0)                 # cost 3
g.players[0].hand = [C("Remember Me")]        # cost 6 -> no
h0 = len(g.players[0].hand)
play(g, "Ancestral Guitar")
check("Guitar: draws on play", len(g.players[0].hand) == h0 + 1)
g.players[0].hand = [C("Strike a Good Match"), C("Above the Crowd")]   # cost 2, 5
gt = [i for i in g.items[0] if i.card.name == "Ancestral Guitar"][0]
acts = [x for x in g.legal_actions() if x[0] == "activate" and x[2] == gt.uid]
check("Guitar: offered when it enables a song", len(acts) == 1)
if acts: g.apply(acts[0])
check("Guitar: Tod can sing a cost-5 song", any(a[0] == "sing" and a[1] == "Above the Crowd"
                                              for a in g.legal_actions()))

# --- Detectives --------------------------------------------------------------
g = fresh(); ink(g, 0, 1)
hurt = put(g, "Prince Phillip - Vanquisher of Foes", 0); hurt.damage = 3
play(g, "Judy Hopps - Helpful Officer")
check("Judy HO: removes 2 damage", hurt.damage == 1)

g = fresh(); ink(g, 0, 4)
t0 = g.players[0].ink_total
play(g, "Judy Hopps - Day Camp Instructor")
check("Judy DCI: no ramp without another play", g.players[0].ink_total == t0)
play(g, "Judy Hopps - Day Camp Instructor")
check("Judy DCI: ramp after another character", g.players[0].ink_total == t0 + 1)

g = fresh()
nick = put(g, "Nick Wilde - Providing Backup", 0)
check("Nick PB: no Support alone", not abilities.has_support(g, nick))
put(g, "Higgins - Undercover Officer", 0)
check("Nick PB: Support with another Detective", abilities.has_support(g, nick))

g = fresh(); ink(g, 0, 3)
play(g, "Priscilla - Efficient Clerk")
pr = [c for c in g.my_chars(0) if c.card.base_name == "Priscilla"][0]
check("Priscilla: enters exerted", pr.exerted)
pr.exerted = False; pr.turn_played = 1
h, t = len(g.players[0].hand), g.players[0].ink_total
g.apply(("quest", pr.uid))
check("Priscilla: one to hand, one to inkwell", len(g.players[0].hand) == h + 1
      and g.players[0].ink_total == t + 1)

g = fresh(); ink(g, 0, 8)
g.players[1].hand = [C("Strike a Good Match"), C("Tod - Clever Fox")]
play(g, "Elisa Maza - Hardworking Detective")
check("Elisa: nothing without another Detective", len(g.players[1].hand) == 2)
put(g, "Higgins - Undercover Officer", 0)
play(g, "Elisa Maza - Hardworking Detective")
check("Elisa: opponent discards a non-character", [c.name for c in g.players[1].hand] == ["Tod - Clever Fox"])

g = fresh(); ink(g, 0, 8)
big = put(g, "Prince Phillip - Vanquisher of Foes", 1)
play(g, "Judy Hopps - Always Vigilant")
check("Judy AV: no banish without another play", big.uid in g.chars)
play(g, "Judy Hopps - Always Vigilant")
check("Judy AV: banishes 5+ Str after another play", big.uid not in g.chars)

g = fresh(); ink(g, 0, 8)
put(g, "Nick Wilde - Toy Drive Officer", 0)
play(g, "Higgins - Undercover Officer")
h = len(g.players[0].hand)
g2 = g.clone()
g2.apply(("pass",))
check("Nick TDO: no draw after 1 play", len(g2.players[0].hand) == h)
play(g, "Judy Hopps - Helpful Officer")
h = len(g.players[0].hand)
g.apply(("pass",))
check("Nick TDO: draw after 2 plays", len(g.players[0].hand) == h + 1)

# --- Owen / Miguel / Or Rewrite History / Wildcat / Another Tale -------------
g = fresh(); ink(g, 0, 3)
cheap = put(g, "Angel - Siren Singer", 1)
play(g, "Owen Burnett - Xanatos's Assistant")
check("Owen: bounces cost<=2", cheap.uid not in g.chars and C("Angel - Siren Singer") in g.players[1].hand)
g = fresh(); ink(g, 0, 5)
g.players[0].discard = [C("Prince Phillip - Vanquisher of Foes")]
play(g, "Miguel Rivera - Accomplished Musician")
check("Miguel: returns character from discard", C("Prince Phillip - Vanquisher of Foes") in g.players[0].hand)
g = fresh(); ink(g, 0, 3)
g.players[0].discard = [C("Tod - Clever Fox")]
play(g, "Or Rewrite History!")
check("Or Rewrite History!: returns character", C("Tod - Clever Fox") in g.players[0].hand)
g = fresh(); ink(g, 0, 3)
it = put_item(g, "Rivera Family Photo", 1)
play(g, "Wildcat - Unconventional Mechanic")
check("Wildcat: banishes item", it not in g.items[1])
g = fresh(); ink(g, 0, 2)
play(g, "Another Tale to Spin")
check("Another Tale: draw + drop each", len(g.players[0].hand) == 1
      and g.players[0].ink_drops == 1 and g.players[1].ink_drops == 1)

# --- Minnie Mouse - Urban Visionary / Cinderella - Unintentional Icon --------
g = fresh(); ink(g, 0, 8)
g.players[0].ink_cards = [C("Prince Phillip - Vanquisher of Foes")] + [C("Tod - Clever Fox")] * 7
mn = put(g, "Minnie Mouse - Urban Visionary", 0, exerted=True)
g.players[0].hand = [C("Tod - Clever Fox")]
g.apply(("pass",))
check("Minnie UV: returns a card from inkwell", g.players[0].ink_total == 7
      and C("Prince Phillip - Vanquisher of Foes") in g.players[0].hand)
g = fresh(); ink(g, 0, 3)
put(g, "Cinderella - Unintentional Icon", 0)
t, d = g.players[0].ink_total, len(g.players[0].deck)
g.apply(("pass",))
check("Cinderella UI: one of top 2 into inkwell", g.players[0].ink_total == t + 1
      and len(g.players[0].deck) == d - 1)

# --- "you may" abilities are search decisions --------------------------------
def is_decline(a):
    return bool(isinstance(a[-1], tuple) and a[-1] and a[-1][0] == "decline")

g = fresh(); ink(g, 0, 3)
g.players[0].hand = [C("Peter Pan's Shadow - Elusive Prankster")]
check("may: no decline variant without a target",
      not any(is_decline(a) for a in g.legal_actions()))
foe = put(g, "Tod - Clever Fox", 1)
plays = [a for a in g.legal_actions() if a[0] == "play"]
check("may: accept + decline offered", len(plays) == 2 and sum(map(is_decline, plays)) == 1)
g.apply([a for a in plays if is_decline(a)][0])
check("may: declined exert does nothing", not foe.exerted
      and any(c.card.base_name == "Peter Pan's Shadow" for c in g.my_chars(0)))
check("may: declines cleared after apply", g.declines == frozenset())

g = fresh(); ink(g, 0, 8)
g.players[0].hand = [C("Judy Hopps - Always Vigilant")]
put(g, "Prince Phillip - Vanquisher of Foes", 1)
check("may: condition gates the variant (no other play yet)",
      not any(is_decline(a) for a in g.legal_actions()))

g = fresh()
pr = put(g, "Priscilla - Efficient Clerk", 0)
qs = [a for a in g.legal_actions() if a[0] == "quest" and a[1] == pr.uid]
check("may: quest accept + decline", len(qs) == 2)
h, t = len(g.players[0].hand), g.players[0].ink_total
g.apply([a for a in qs if is_decline(a)][0])
check("may: declined quest trigger skipped", len(g.players[0].hand) == h
      and g.players[0].ink_total == t and pr.exerted)

g = fresh(); ink(g, 0, 8)
g.players[0].ink_cards = [C("Prince Phillip - Vanquisher of Foes")] * 8
mn = put(g, "Minnie Mouse - Urban Visionary", 0)
check("may: no end-of-turn variant while condition fails (ready Minnie)",
      [a for a in g.legal_actions() if a[0] == "pass"] == [("pass",)])
mn.exerted = True
passes = [a for a in g.legal_actions() if a[0] == "pass"]
check("may: end-of-turn accept + decline", len(passes) == 2)
g.apply([a for a in passes if is_decline(a)][0])
check("may: declined end-of-turn trigger skipped", g.players[0].ink_total == 8)

g = fresh(); ink(g, 0, 3)
g.players[0].hand = [C("Peter Pan's Shadow - Elusive Prankster")]
put(g, "Tod - Clever Fox", 1)
import random as _r
from lorcana.policies import greedy_policy
check("greedy never declines", all(not is_decline(greedy_policy(g, _r.Random(i), epsilon=0))
                                    for i in range(20)))
from lorcana.mcts import search
try:
    search(g, iterations=30, rng=_r.Random(0))
    ok = True
except Exception as e:  # noqa: BLE001
    ok = False; print(e)
check("mcts searches decline variants without error", ok)

# --- full-game smoke: every meta deck vs every meta deck, greedy + random ----
import itertools, random
from lorcana.cli import run_game, make_policy
decks = [parse_decklist(p, db)[0] for p in sorted(glob.glob("meta_decks/*.txt"))]
pa, pb = make_policy("greedy", 0, seed=1), make_policy("random", 0, seed=2)
crashes = []
for i, (da, dbk) in enumerate(itertools.product(decks, decks)):
    try:
        g = run_game(da, dbk, pa, pb, seed=i)
    except Exception as e:  # noqa: BLE001
        crashes.append(f"{i}: {type(e).__name__}: {e}")
check("meta gauntlet smoke: no crashes", not crashes, crashes[:3])

print(f"PASS {PASS}  FAIL {len(FAIL)}")
for f in FAIL:
    print("  FAIL:", f)
