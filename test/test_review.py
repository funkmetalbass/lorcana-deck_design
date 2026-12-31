"""Game-log review (lorcana/review/, tools/review_game.py).
Run: python3 test/test_review.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, test/decks/ are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import random
from collections import Counter

from lorcana.review import logparse, tracker, synthlog, advisor
from lorcana.review.position import DeckModel, build_world

db, C, FILLER = cards("infinity")
M = "test/decks/meta/"
DECKS = [M + "set14meta_amber-steel_aggro.txt",
         M + "set14meta_amethyst-ruby_midrange.txt",
         M + "set14meta_emerald-steel_evasive.txt",
         M + "set14meta_amber-amethyst_merida.txt"]


def deck(path):
    return parse_decklist(path, db)[0]


def ctype(name):
    c = db.get(name)
    return c.card_type if c else None


# --- parser ------------------------------------------------------------------
E = logparse.parse_line
check("turn header", E("--- Turn 3 ---") == ("turn", 3))
check("play", E("Player 1 played Tod - Clever Fox (cost 2)")
      == ("play", "Player 1", "Tod - Clever Fox", 2))
check("quest", E("Player 2 quested with Tod - Clever Fox (+1 [LORE], 3 -> 4)")
      == ("quest", "Player 2", "Tod - Clever Fox", 4))
check("shift", E("Player 1 shifted A - X onto A - Y (Shift 4)")
      == ("shift", "Player 1", "A - X", "A - Y", 4))
check("sing two singers", E("Player 1 sang Song with A - X and B - Y")
      == ("sing", "Player 1", "Song", ["A - X", "B - Y"]))
ch = E("Player 1 challenged D - Z with A - X | A - X dealt 3 dmg to D - Z "
       "(3/4 [WILLPOWER] left), took 1 dmg (1/5 [WILLPOWER])")
check("challenge", ch == ("challenge", "Player 1", "A - X", "D - Z", 3, 1), ch)
check("hidden draw", E("Player 2 drew ??? unknown-3") == ("draw_hidden", "Player 2", 1))
check("drew n named", E("Player 1 drew 2 cards: A - X, B - Y")
      == ("draw", "Player 1", ["A - X", "B - Y"]))
check("unknown line kept", E("Player 1 did a weird thing")[0] == "other")

# partial logs are normalized first
evs, partial = logparse.parse(["Turn 1 · 3m", "Your turn begins · 3m",
                               "You played Tod - Clever Fox (cost 2) · 2m",
                               "Opponent drew a card · 1m"])
check("partial detected", partial)
check("partial play", any(e[0] == ("play", "Player 1", "Tod - Clever Fox", 2)
                          for e in evs), evs)

# --- tracker: the opening hand is named from later plays -----------------------
lines = ["--- Turn 1 ---", "Player 1's turn begins",
         "Player 1 added Tod - Clever Fox to ink", "Player 1 ended their turn",
         "--- Turn 2 ---", "Player 2's turn begins", "Player 2 ended their turn",
         "--- Turn 3 ---", "Player 1's turn begins",
         "Player 1 drew Tod - Clever Fox",
         "Player 1 played Tod - Clever Fox (cost 1)",
         "Player 1 quested with Tod - Clever Fox (+1 [LORE], 0 -> 1)",
         "Player 1 ended their turn",
         "--- Turn 4 ---", "Player 2's turn begins",
         "Player 2 played Tod - Clever Fox (cost 1)",
         "Player 1 discarded Tod - Clever Fox from hand",
         "Player 2 ended their turn"]
t = tracker.track(logparse.parse(lines)[0], "Player 1", ctype)
t1 = t.my_turns[0]
check("two turns of mine", [m.turn for m in t.my_turns] == [1, 3])
check("turn-1 hand: 7, the inked Tod named",
      len(t1.start.me.hand) == 7 and t1.start.me.hand_names().count("Tod - Clever Fox") >= 1)
check("turn-1 hand learns the turn-4 discard",
      t1.start.me.hand_names().count("Tod - Clever Fox") == 2, t1.start.me.hand_names())
t3 = t.my_turns[1]
check("turn-3 start: drawn Tod + the later-discarded one",
      t3.start.me.hand_names().count("Tod - Clever Fox") == 2, t3.start.me.hand_names())
check("turn-3 end: Tod exerted, lore 1",
      t3.end.me.lore == 1 and [c.exerted for c in t3.end.me.chars] == [True])
check("turn-3 end: 1 ink spent", t3.end.me.spent == 1)

# --- round trip: engine game -> log -> tracker matches the engine's state ----
tot, bad = Counter(), Counter()
for gi in range(4):
    A, B = deck(DECKS[gi % 4]), deck(DECKS[(gi + 1) % 4])
    log, truths = synthlog.play_logged(A, B, seed=gi)
    evs, _ = logparse.parse(log)
    for seat, me in ((0, "Player 1"), (1, "Player 2")):
        tr_ = tracker.track(evs, me, ctype)
        for mt in tr_.my_turns:
            if mt.start is None or mt.turn not in truths:
                continue
            tru, s = truths[mt.turn], mt.start
            for k, ok in (
                    ("lore", s.me.lore == tru[seat]["lore"]),
                    ("ink", len(s.me.ink) == tru[seat]["ink"]),
                    ("hand size", len(s.me.hand) == len(tru[seat]["hand"])),
                    ("hand names", not (Counter(n for n in s.me.hand_names() if n)
                                        - Counter(tru[seat]["hand"]))),
                    ("opp hand size", len(s.opp.hand) == len(tru[1 - seat]["hand"])),
                    ("board", sorted(c.name for c in s.me.chars)
                     == sorted(n for n, _, _ in tru[seat]["chars"]))):
                tot[k] += 1
                bad[k] += not ok
for k in tot:
    rate = 1 - bad[k] / tot[k]
    # what's left is the writer's gaps (zone moves it has no line for) and
    # same-named characters on both boards
    check(f"round trip {k} >= 90% ({100 * rate:.0f}%)", rate >= 0.90)

# --- a real client log (test/logs/) ------------------------------------------
REAL = "test/logs/review/game006_vs_emerald_sapphire_mickey_minnie.txt"
name_ok = lambda n: db.get(n) is not None  # noqa: E731
E2 = lambda ln: logparse.parse([ln], name_ok=name_ok)[0][0][0]  # noqa: E731
check("comma card name in a hand",
      "Malicious, Mean, and Scary" in E2("Player 1's starting hand: Ariel - Determined "
                                          "Mermaid, Malicious, Mean, and Scary, Dinky - Has the Brains")[2])
mul = E2("Player 1 mulliganed 2 cards: Winifred - Exasperated Elephant, Ariel - Determined "
         "Mermaid. Drew: Maudie - Exasperated Nursemaid, Dinky - Has the Brains")
check("mulligan with names and redraw",
      mul == ("mulligan", "Player 1", ["Winifred - Exasperated Elephant",
                                       "Ariel - Determined Mermaid"],
              ["Maudie - Exasperated Nursemaid", "Dinky - Has the Brains"]), mul)
chal = E2("Player 1 challenged Mickey Mouse - Detective with Maudie - Exasperated Nursemaid "
          "| 2 [STRENGTH] dealt 2 dmg to Mickey Mouse - Detective (4/3 [WILLPOWER] - "
          "banished!), took 0 dmg (1-1 Resist) (0/5 [WILLPOWER])")
check("challenge with a Resist note",
      chal == ("challenge", "Player 1", "Maudie - Exasperated Nursemaid",
               "Mickey Mouse - Detective", 4, 0), chal)
check("boost", E2("Player 2 boosted Pete - Ghost of Christmas Future (2 cards under)")
      == ("boost", "Player 2", "Pete - Ghost of Christmas Future", 2))
check("returned to hand", E2("Goofy - Emerald Champion returned to Player 1's hand")
      == ("returned", "Goofy - Emerald Champion", "Player 1"))
check("face-down ink", E2("A card was put into Player 2's inkwell") == ("ink_hidden", "Player 2"))
check("ability text is not unparsed",
      E2("Dinky - Has the Brains's GET HIM! deals 1 damage")[0] == "effect")

with open(REAL) as f:
    rev, _ = logparse.parse(f.read(), name_ok=name_ok)
check("real log: two challenge lines become one",
      sum(1 for e, _, _ in rev if e[0] == "challenge") == 1)
rt = tracker.track(rev, "Player 1", ctype, lambda n: db.get(n).text if db.get(n) else "")
check("real log: no warnings, nothing unparsed", not rt.warnings and not rt.unparsed,
      (rt.warnings, rt.unparsed))
check("real log: 8 turns of yours, the last one won",
      len(rt.my_turns) == 8 and rt.my_turns[-1].won and rt.my_turns[-1].end.me.lore == 20)
by = {m.turn: m for m in rt.my_turns}
st = by[2].start.me.hand_names()
check("real log: turn-2 hand is the kept 5 + mulligan 2 + draw",
      len(st) == 8 and None not in st and "Dinky - Has the Brains" in st, st)
check("real log: Goofy bounced back to hand by turn 14",
      by[14].start.me.hand_names().count("Goofy - Emerald Champion") == 2
      and all(c.name != "Goofy - Emerald Champion" for c in by[14].start.me.chars))
petes = sorted(len(c.under) for c in by[12].start.opp.chars
               if c.name.startswith("Pete"))
check("real log: boosts put 1 and 2 cards under the two Petes", petes == [1, 2], petes)
dmg = sorted(c.damage for c in by[10].end.opp.chars)
check("real log: the song's damage hit each opposing character once",
      dmg == [1, 1, 2], dmg)
check("real log: Mushu went from discard to ink, not to hand",
      "Mushu - Stealthy Dragon" in by[14].start.opp.ink
      and "Mushu - Stealthy Dragon" not in by[14].start.opp.discard)
w = build_world(by[14].end, db, DeckModel(None, {"Dinky - Has the Brains": 4,
                                                  "Maudie - Exasperated Nursemaid": 4}),
                DeckModel(None, {"Pete - Ghost of Christmas Future": 4}), seed=1)
check("real log: a world without decklists pads both decks out",
      len(w.players[0].deck) > 30 and len(w.players[1].deck) > 30
      and len(w.players[1].hand) == len(by[14].end.opp.hand))
check("real log: the face-down cards under the Petes are filled in",
      sorted(len(c.under) for c in w.my_chars(1) if c.card.name.startswith("Pete")) == [1, 2])

# --- a real in-progress log -----------------------------------------------------
LIVE = "test/logs/review/live_powerline_vs_amber_amethyst_merida.txt"
with open(LIVE) as f:
    lev, lpartial = logparse.parse(f.read(), name_ok=name_ok)
check("live log: read as in-progress", lpartial)
lt = tracker.track(lev, "Player 1", ctype, lambda n: db.get(n).text if db.get(n) else "")
check("live log: no warnings, nothing unparsed", not lt.warnings and not lt.unparsed,
      (lt.warnings, lt.unparsed))
last = lt.my_turns[-1]
check("live log: last turn is turn 4, nothing done yet",
      last.turn == 4 and last.start is not None and last.now is None)
h = last.start.me.hand_names()
check("live log: hand of 7 all named, after mulligan and draws",
      len(h) == 7 and None not in h and "Powerline - World's Greatest Rock Star" in h, h)
check("live log: ink drops tracked for both players",
      last.start.me.drops == 1 and last.start.opp.drops == 1)
check("live log: opponent hand 4 after their mulligan of 4",
      len(last.start.opp.hand) == 4)
lw = build_world(last.start, db, deck(M + "set14meta_amber-amethyst_merida.txt"),
                 deck(M + "set14meta_amber-amethyst_merida.txt"), seed=1)
check("live log: the world has the ink drop", lw.players[0].ink_drops == 1
      and lw.players[0].ink_ready == 2)

# --- position and advisor ------------------------------------------------------
A, B = deck(DECKS[0]), deck(DECKS[1])
log, truths = synthlog.play_logged(A, B, seed=3)
tr_ = tracker.track(logparse.parse(log)[0], "Player 1", ctype)
mt = next(m for m in tr_.my_turns if m.turn >= 5 and m.end is not None)
opp = DeckModel(B)
g = build_world(mt.start, db, A, opp, seed=1)
check("world: my turn, seat 0 active", g.active == 0 and g.turn == mt.turn)
check("world: 60 cards each side",
      sum(len(z) for z in (g.players[0].hand, g.players[0].deck, g.players[0].discard,
                           g.players[0].ink_cards))
      + sum(1 + len(c.under) for c in g.my_chars(0)) + len(g.items[0])
      + len(g.my_locs(0)) == 60)
check("world: opponent hand size", len(g.players[1].hand) == len(mt.start.opp.hand))
check("world: legal actions exist", len(g.legal_actions()) >= 1)

res = advisor.review_turn(mt, db, A, opp, worlds_k=2, iterations=60, seed=1)
check("advisor: a line that ends with a pass",
      res["recommended"] and res["recommended"][-1]["action"] == ("pass",),
      [s["text"] for s in res["recommended"]])
check("advisor: values in [0, 1]",
      0 <= res["best_value"] <= 1 and 0 <= res["your_value"] <= 1)
res2 = advisor.review_turn(mt, db, A, opp, worlds_k=2, iterations=60, seed=1,
                           search_kw={"rollout_cap": 2, "evaluator": "learned"})
check("advisor with short rollouts + learned evaluator",
      res2["recommended"] and res2["recommended"][-1]["action"] == ("pass",)
      and 0 <= res2["best_value"] <= 1 and 0 <= res2["your_value"] <= 1)
# effects and targets of a step: Hades names its target
from lorcana.review.tracker import Slot
hs = lt.my_turns[-1].start
hs.me.hand.append(Slot("Hades - Looking for a Deal", 4))
hs.me.ink += ["Peg - Late-Night Vocalist"] * 3
hw = build_world(hs, db, deck(M + "set14meta_amber-amethyst_merida.txt"),
                 deck(M + "set14meta_amber-amethyst_merida.txt"), seed=2)
ha = next(a for a in hw.legal_actions() if a[0] == "play" and a[1].startswith("Hades"))
hb = advisor._capture(hw)
hw.log = []
hw.apply(ha)
heff = advisor.action_effects(hb, hw, ha, hw.log)
check("Hades: the chosen opposing character is named",
      any("WHAT D'YA SAY?" in e and "Mickey Mouse" in e for e in heff), heff)
check("Hades: flagged as chosen by the card's rule", advisor.picked_by_rule(ha, heff))
cw = build_world(hs, db, deck(M + "set14meta_amber-amethyst_merida.txt"),
                 deck(M + "set14meta_amber-amethyst_merida.txt"), seed=2)
ca = next(a for a in cw.legal_actions() if a[0] == "challenge")
cb = advisor._capture(cw)
cw.apply(ca)
ceff = advisor.action_effects(cb, cw, ca, [])
check("challenge: damage to the defender shown",
      any("damage to the opponent's" in e for e in ceff), ceff)
check("end turn: no effects listed", advisor.action_effects(cb, cw, ("pass",), []) == [])
miss = advisor._cards_in_line_not_played(
    [{"action": ("ink", "X - Y")}], ["Player 1 quested with A - B (+1 [LORE], 0 -> 1)"])
check("a missed ink is flagged", miss and miss[0].startswith("no ink this turn"), miss)

done()
