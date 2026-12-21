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
from lorcana.review.position import OpponentModel, build_world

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

# --- position and advisor ------------------------------------------------------
A, B = deck(DECKS[0]), deck(DECKS[1])
log, truths = synthlog.play_logged(A, B, seed=3)
tr_ = tracker.track(logparse.parse(log)[0], "Player 1", ctype)
mt = next(m for m in tr_.my_turns if m.turn >= 5 and m.end is not None)
opp = OpponentModel(B)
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

done()
