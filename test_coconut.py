"""Format Coconut: deck legality, multiplayer engine rules, and the Tinker
Bell Coconut.

Run:  python3 test_coconut.py
"""
import traceback

from lorcana.cards import CardDB, parse_decklist, _parse_lines
from lorcana.engine import Game, CharInPlay, LocInPlay
from lorcana import coconut

db = CardDB("card_lists/master_list-infinity.json")
C = lambda n: db.get(n)
FILLER = [C("Tod - Clever Fox")] * 30
TINK = coconut.find_coconut("tinker_bell")
PASS, FAIL = 0, []


def check(name, cond, info=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} {info}")


def fresh(n=4, active=0, coconuts=None, lore_to_win=25):
    g = Game(*([FILLER] * n), seed=1, coconuts=coconuts, lore_to_win=lore_to_win)
    g.turn = 10
    g.active = active
    for p in range(n):
        g.players[p].deck = list(FILLER[:20])
        g.players[p].hand = []
    return g


def put(g, name, owner, exerted=False, turn=1):
    ch = CharInPlay(g.next_uid(), C(name), owner, turn, exerted)
    g.chars[ch.uid] = ch
    return ch


def ink(g, p, n):
    g.players[p].ink_total = n
    g.players[p].ink_well = n


def play(g, name, p=0):
    g.players[p].hand.append(C(name))
    acts = [a for a in g.legal_actions() if a[0] == "play" and a[1] == name]
    assert acts, f"{name} not playable"
    g.apply(acts[0])


def deck_from(lines):
    cards, errs, _ = _parse_lines(lines, db)
    assert not errs, errs
    return cards


# ---------------------------------------------------------------- legality
def t_legality():
    p = "coconut_decks/deck-C_tink_pingers.txt"
    cards, _, _ = parse_decklist(p, db)
    check("header read", coconut.read_coconut_header(p) == "Tinker Bell - Giant Fairy")
    errs = coconut.validate_coconut_deck(cards, coconut.read_coconut_header(p))
    check("deck C: 4 inks flagged", len(errs) == 1 and "4 inks" in errs[0], errs)
    check("deck C: names Fast Friends as the extra ink",
          errs and "Peter Pan & Tinker Bell - Fast Friends" in errs[0]
          and "Lady Kluck" not in errs[0], errs)
    # swap Fast Friends for a Steel card -> legal
    fixed = [c for c in cards if c.name != "Peter Pan & Tinker Bell - Fast Friends"] \
        + [C("Kronk - Junior Chipmunk")]
    check("deck C fixed is legal", coconut.validate_coconut_deck(fixed, TINK) == [],
          coconut.validate_coconut_deck(fixed, TINK))
    check("two copies of a non-Coconut card",
          any("2 copies of 'Smash'" in e for e in
              coconut.validate_coconut_deck(fixed + [C("Smash")], TINK)))
    five = fixed + [C("Tinker Bell - Giant Fairy")]
    check("5 copies of the Coconut card",
          any("5 copies" in e and "(limit 4)" in e
              for e in coconut.validate_coconut_deck(five, TINK)))
    check("fewer than 60", any("59 cards" in e for e in
                               coconut.validate_coconut_deck(fixed[:-1], TINK)))
    banned = fixed[:-1] + [C("Bend to My Will")]
    check("banned card", any("banned" in e for e in
                             coconut.validate_coconut_deck(banned, TINK)))
    no_steel = [C("Tod - Clever Fox")] * 60
    check("must include the Coconut's ink",
          any("no Steel cards" in e for e in coconut.validate_coconut_deck(no_steel, TINK)))
    nick = coconut.find_coconut("Nick Wilde - Wily Fox")
    check("Nick Wilde allows 4 Pawpsicle",
          coconut.validate_coconut_deck([C("Pawpsicle")] * 4, nick) ==
          ["deck has 4 cards; Coconut needs at least 60"])
    check("unknown Coconut", coconut.validate_coconut_deck(fixed, "Nobody") ==
          ["unknown Coconut 'Nobody'"])
    check("all 18 Coconuts load", len(coconut.all_coconuts()) == 18)
    check("every Coconut card exists", all(C(c["name"]) for c in coconut.all_coconuts()))
    check("header line ignored by the deck parser",
          len(deck_from(["Coconut: Tinker Bell - Giant Fairy", "1 Smash"])) == 1)


# ---------------------------------------------------------------- engine
def t_turn_order():
    g = Game(*([FILLER] * 4), seed=3, lore_to_win=25)
    g.start()
    check("seat 0 skips its first draw", len(g.players[0].hand) == 7)
    g.end_turn()
    check("seat 1 drew on its first turn", len(g.players[1].hand) == 8)
    seen = [0, g.active]
    for _ in range(4):
        g.end_turn()
        seen.append(g.active)
    check("turns pass left", seen == [0, 1, 2, 3, 0, 1], seen)


def t_lore_target():
    g = fresh()
    g.gain_lore(1, 24)
    check("24 lore doesn't win at 25", g.winner is None)
    g.gain_lore(1, 1)
    check("25 lore wins", g.winner == 1)
    g2 = Game(FILLER, FILLER, seed=1)
    check("2-player default is still 20", g2.lore_to_win == 20)


def t_elimination():
    g = fresh(active=1)
    a = put(g, "Tod - Clever Fox", 1)
    b = put(g, "Tod - Clever Fox", 2)
    g.players[1].deck = []
    g.draw(1, 1, forced=True)
    check("drawing from an empty deck doesn't lose by itself", g.alive[1] and g.winner is None)
    g.effects.append({"kind": "no_challenge", "target": b.uid, "until": 1})
    g.end_turn()
    check("empty deck at end of turn -> leaves", not g.alive[1] and g.eliminated == [1])
    check("their characters leave", a.uid not in g.chars and b.uid in g.chars)
    check("their hand/discard are gone", g.players[1].hand == [] and g.players[1].discard == [])
    check("play passes to seat 2", g.active == 2)
    g.end_turn(); g.end_turn()          # 2 -> 3 -> 0
    check("seat 3 -> seat 0", g.active == 0)
    g.end_turn()                         # 0 -> (skip 1) -> 2
    check("eliminated seat is skipped", g.active == 2)
    check("'until seat 1's next turn' effect ended when play passed seat 1",
          not any(e.get("until") == 1 for e in g.effects))
    g.players[3].deck = []; g.active = 3
    g.end_turn()
    g.players[0].deck = []; g.active = 0
    g.end_turn()
    check("last player remaining wins", g.winner == 2, g.winner)


def t_location_cleanup():
    g = fresh()
    loc = LocInPlay(g.next_uid(), C("Maui's Place of Exile - Hidden Island"), 1)
    g.locs[loc.uid] = loc
    ch = put(g, "Tod - Clever Fox", 0)
    ch.location = loc.uid
    g.eliminate(1, "test")
    check("a departed player's location leaves", loc.uid not in g.locs)
    check("characters there are no longer at it", ch.location is None)


def t_opponents():
    g = fresh()
    mine = put(g, "Tod - Clever Fox", 0)
    theirs = [put(g, "Tod - Clever Fox", q, exerted=True) for q in (1, 2, 3)]
    check("opponents in turn order", g.opponents(1) == [2, 3, 0])
    check("opp_chars covers every opponent",
          {c.uid for c in g.opp_chars(0)} == {c.uid for c in theirs})
    tg = {a[3] for a in g.legal_actions() if a[0] == "challenge"}
    check("can challenge any opponent's exerted character",
          tg == {c.uid for c in theirs}, tg)
    bg = put(g, "Goofy - Musketeer", 2, exerted=True)
    tg = {a[3] for a in g.legal_actions() if a[0] == "challenge"}
    check("Bodyguard applies per opposing player",
          tg == {theirs[0].uid, bg.uid, theirs[2].uid}, tg)
    g.players[2].lore = 9; g.players[3].lore = 9
    check("target_opponent is the leader (tie -> next in turn order)",
          g.target_opponent(0) == 2)
    check("max_opp", g.max_opp(0, "lore") == 9)


def t_each_opponent():
    g = fresh()
    for q in (1, 2, 3):
        g.players[q].lore = 5
    ink(g, 0, 6)
    play(g, "A Pirate's Life")
    check("'each opponent loses 2 lore' hits all three",
          [g.players[q].lore for q in (1, 2, 3)] == [3, 3, 3],
          [g.players[q].lore for q in range(4)])
    check("...and you gain 2", g.players[0].lore == 2)


def t_two_player_unchanged():
    g = Game(FILLER, FILLER, seed=1)
    check("2-player opp_chars is the opponent's list object",
          g.opp_chars(0) is g.my_chars(1))
    check("2-player target_opponent", g.target_opponent(0) == 1 and g.opponents(1) == [0])


# ---------------------------------------------------------------- Tinker Bell
def tink_game():
    return fresh(coconuts=[TINK, None, None, None])


def t_tink_rock_the_boat():
    g = tink_game()
    ink(g, 0, 6)
    vs = [put(g, "Goofy - Musketeer", q) for q in (1, 2, 3)]   # 6 Willpower
    own = put(g, "Goofy - Musketeer", 0)
    play(g, "Tinker Bell - Giant Fairy")
    check("ROCK THE BOAT + Coconut: 2 damage to each opposing character",
          [c.damage for c in vs] == [2, 2, 2], [c.damage for c in vs])
    check("own character untouched", own.damage == 0)
    g2 = fresh()
    ink(g2, 0, 6)
    ws = [put(g2, "Goofy - Musketeer", q) for q in (1, 2, 3)]
    play(g2, "Tinker Bell - Giant Fairy")
    check("without the Coconut: 1 each", [c.damage for c in ws] == [1, 1, 1])


def t_tink_action_and_resist():
    g = tink_game(); ink(g, 0, 6)
    t = put(g, "Goofy - Musketeer", 2)
    play(g, "Fire the Cannons!")
    check("action: 2 + 1", t.damage == 3, t.damage)
    g = tink_game(); ink(g, 0, 6)
    r = put(g, "Kronk - Junior Chipmunk", 3)        # Resist +1, 5 Willpower
    play(g, "Fire the Cannons!")
    check("Resist +1: 2-1 = 1, then bonus 1-1 = 0", r.damage == 1, r.damage)
    g = tink_game(); ink(g, 0, 6)
    r = put(g, "Kronk - Junior Chipmunk", 3)
    r.damage = 0
    g.deal_damage(r, 1, source_player=0, source_kind="ability")
    check("damage reduced to 0 by Resist doesn't trigger", r.damage == 0, r.damage)


def t_tink_lethal():
    g = tink_game(); ink(g, 0, 6)
    t = put(g, "Tod - Clever Fox", 1)
    play(g, "Fire the Cannons!")
    check("lethal hit banishes; no bonus on a banished character",
          t.uid not in g.chars)


def t_tink_not_challenge():
    g = tink_game()
    atk = put(g, "Goofy - Musketeer", 0, turn=1)
    dfd = put(g, "Goofy - Musketeer", 1, exerted=True)
    acts = [a for a in g.legal_actions() if a[0] == "challenge" and a[3] == dfd.uid]
    g.apply(acts[0])
    check("challenge damage doesn't trigger", dfd.damage == g.eff_strength(atk), dfd.damage)


def t_tink_put_not_dealt():
    g = tink_game(); ink(g, 0, 6)
    t = put(g, "Goofy - Musketeer", 1)
    play(g, "Malicious, Mean, and Scary")
    check("'put damage' is not 'deal damage'", t.damage == 1, t.damage)


def t_tink_whose_damage():
    # the opponent holds Tink: my damage to their characters doesn't trigger
    g = fresh(coconuts=[None, TINK, None, None]); ink(g, 0, 6)
    t = put(g, "Goofy - Musketeer", 2)
    play(g, "Fire the Cannons!")
    check("only the Coconut's owner's damage counts", t.damage == 2, t.damage)
    # Dinky GET HIM!: each opponent damages one of their own characters
    g = tink_game(); ink(g, 0, 6)
    vs = [put(g, "Goofy - Musketeer", q) for q in (1, 2, 3)]
    play(g, "Dinky - Has the Brains")
    check("opponents damaging their own characters doesn't trigger",
          [c.damage for c in vs] == [1, 1, 1], [c.damage for c in vs])


def t_tink_merida():
    g = tink_game(); ink(g, 0, 6)
    put(g, "Merida - Formidable Archer", 0)
    t = put(g, "Goofy - Musketeer", 3)                # 6 Willpower
    m = [c for c in g.my_chars(0)][0]
    # Cannons 2, STEADY AIM 2 on the same character, Tink +1 on each: 6
    play(g, "Fire the Cannons!")
    check("STEADY AIM + Tink: 2+1+2+1 = 6 -> banished", t.uid not in g.chars, t.damage)
    check("STEADY AIM no longer damages Merida", m.damage == 0, m.damage)


def t_coconut_hook_is_off_in_2p():
    g = Game(FILLER, FILLER, seed=1)
    g.turn = 10
    t = put(g, "Goofy - Musketeer", 1)
    g.deal_damage(t, 1)
    check("no Coconuts -> no hook", t.damage == 1)


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("t_")]
for t in TESTS:
    try:
        t()
    except Exception:
        FAIL.append(f"{t.__name__} raised:\n{traceback.format_exc()}")
for f in FAIL:
    print("FAIL:", f)
print(f"PASS {PASS}  FAIL {len(FAIL)}")
