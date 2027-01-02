"""Live recordings (lorcana/live/, tools/live_recorder.py).
Run: python3 test/test_live.py

mock_game.jsonl was recorded by the real extension from test/live/mock_page.html
(test/live/browser_check.py --save, which needs a browser)."""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_sys.path.insert(0, _os.path.join(_ROOT, "tools"))
_os.chdir(_ROOT)
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import copy
import http.client
import json
import tempfile
import threading
from http.server import HTTPServer

import live_recorder
from lorcana.live import check as live, recording
from lorcana.review import logparse

db, C, FILLER = cards("infinity")
K = live.Cards(db)
FR = recording.load("test/live/mock_game.jsonl")
BEAST, SH = "Beast - Snowfield Troublemaker", "Sleepy Hollow - The Bridge"

# -- reading a frame ----------------------------------------------------
check("five frames", len(FR) == 5, len(FR))
hand = recording.opening_hand(FR, K.board)
check("opening hand from the mulligan screen",
      hand and len(hand) == 7 and hand.count("Dash Parr - Super Fast") == 2, hand)
b = K.board(FR[2])
check("lore, ink and decks", (b.me.lore, b.me.ink_ready, b.me.ink_total, b.me.deck,
                              b.opp.lore, b.opp.ink_total, b.opp.deck)
      == (1, 0, 3, 51, 1, 2, 51), b)
check("exerted character; the location beside it isn't exerted",
      {p.name: (p.exerted, p.at) for p in b.me.play} == {BEAST: (True, None), SH: (False, None)},
      b.me.play)
check("drying opponent", [p.drying for p in b.opp.play] == [False, True], b.opp.play)
check("open card preview isn't counted", len(b.me.play) == 2, b.me.play)
check("opponent's hand is only a count", b.opp.hand_size == 5 and not b.opp.hand)
b = K.board(FR[4])
mine = {p.name: p for p in b.me.play}
check("damage is the location's, not its visitor's",
      (mine[SH].damage, mine[BEAST].damage) == (3, 0), b.me.play)
check("character at a location", mine[BEAST].at == SH, b.me.play)
check("no unknown cards", not b.unknown, b.unknown)

# -- the log ------------------------------------------------------------
check("the taken-back quest is marked", recording.taken_back(FR[3])
      == [f"You quested with {BEAST} (+1 Lore, 0 -> 1)"], recording.taken_back(FR[3]))
check("and left out of the log", not any("quested with Beast" in ln
                                         for ln in recording.log_lines(FR[4])))
ev, partial = logparse.parse(recording.log_lines(FR[4], hand), name_ok=K.known)
kinds = [e[0] for e, _, _ in ev]
check("read as an in-progress log", partial)
check("nothing unplaced but the ability's target",
      [t for e, _, t in ev if e[0] == "other"]
      == ["Player 1 kept Player 1's hand", f"Player 2 chose {BEAST} (STEALING IN)"]
      or all("chose" in t or "kept" in t for e, _, t in ev if e[0] == "other"),
      [t for e, _, t in ev if e[0] == "other"])
check("returned to your hand", ("returned", BEAST, "Player 1") in [e for e, _, _ in ev])
check("challenge on a location, once, with its damage",
      [e for e, _, _ in ev if e[0] == "challenge"]
      == [("challenge", "Player 2", "Randall Boggs - Envious Coworker", SH, 3, 0)],
      [e for e, _, _ in ev if e[0] == "challenge"])

# -- tracker against the screen -----------------------------------------
rows = live.check_recording(FR, K)
check("four positions compared", len(rows) == 4, rows)
check("all match", not any(r[2] for r in rows), rows)


def spoiled(change):
    fr = copy.deepcopy(FR[4])
    change(fr)
    return live.check_frame(fr, K, hand)[2]


def card(fr, name):
    return next(c for c in fr["cards"] if c["name"] == name and c["y"] < 700)


def turn_sideways(fr):
    c = card(fr, "Vixey - Expert Fisher")
    c["w"], c["h"] = c["h"], c["w"]


check("a difference in lore is reported",
      any("lore" in d for d in spoiled(lambda f: f["lore"][0].update(n=7))))
check("in exerted", any("Vixey" in d for d in spoiled(turn_sideways)))
check("in damage", any("5 damage" in d for d in
                       spoiled(lambda f: card(f, SH).update(badges=["-5"]))))
check("a missing card", any("only in the tracker" in d for d in
                            spoiled(lambda f: f["cards"].remove(card(f, BEAST)))))
redo = copy.deepcopy(FR[3])
for e in redo["log"]:
    e.pop("undone", None)
check("an undo the log hid would be noticed", live.check_frame(redo, K, hand)[2])

# -- a real 22-turn game against Bot (Hard), Jan 1 ------------------------
REAL = recording.load("test/live/real_game_jan1.jsonl.gz")
rows = live.check_recording(REAL, K)
check("real game: every position matches the screen", len(rows) == 62
      and not any(r[2] for r in rows), [r for r in rows if r[2]])
check("with only a few waiting for the animations", sum(bool(r[3]) for r in rows) <= 7,
      [r for r in rows if r[3]])
holding = K.board(REAL[17]).me
check("a card picked up is still in hand", len(holding.hand) == 5 and "Windstorm" in holding.hand,
      holding.hand)


def without(text):
    """The real game with every log line containing `text` lost."""
    fr = copy.deepcopy(REAL)
    for f in fr:
        f["log"] = [e for e in f["log"] or [] if text not in e["s"]]
    return [d for r in live.check_recording(fr, K) for d in r[2]]


check("a lost line is a lasting difference, not put down to lag",
      any("opponent: ink" in d for d in without("activated BREAKING RECORDS"))
      and any("Dumbo" in d for d in without("activated BREAKING RECORDS")))
check("so is a missed draw", any("opponent: hand" in d for d in without("MAKING HISTORY")))

# -- a second one: going second, location lore, songs, boosts, an undo -----
GAME2 = recording.load("test/live/real_game_jan1b.jsonl.gz")
rows = live.check_recording(GAME2, K)
check("second game: every position matches", len(rows) == 38 and not any(r[2] for r in rows),
      [r for r in rows if r[2]])
last = live.track(recording.log_lines([f for f in GAME2 if f["log"]][-1]), K)
check("Get to Safety! plays from the discard, not the hand",
      not last.warnings and len(last.side("Player 1").discard) == K.board(GAME2[-1]).me.discard,
      last.warnings)
check("its undone Khan Stadium is dropped",
      recording.taken_back([f for f in GAME2 if f["log"]][-1])
      == ["You played Khan Stadium - State of the Art (cost 1)"])

from lorcana.review.tracker import activation_cost  # noqa: E402

for name, ability, want in [
        ("Luisa Madrigal - Confident Climber", "I CAN TAKE IT", (1, False, False)),
        ("Dumbo - Ninth Wonder of the Universe", "BREAKING RECORDS", (1, True, False)),
        ("Dumbo - Ninth Wonder of the Universe", "MAKING HISTORY", (1, True, False)),
        ("Junior Woodchuck Guidebook", "THE BOOK KNOWS EVERYTHING", (1, True, True)),
        ("Hamm - Piggy Bank", "LOOSE CHANGE", (0, True, False)),
        ("Angel - Experiment 624", "GOOD AIM", (0, False, False)),
        ("Angel - Experiment 624", "NO SUCH ABILITY", None)]:
    got = activation_cost(K.text(name), ability)
    check(f"cost of {ability}", got == want, got)
granted = ["Player 2's turn begins", "S - T's MAKING HISTORY (Granted) draws a card",
           "S - T's MAKING HISTORY (Granted) gains 1 [LORE] (1 -> 2)"]
check("a granted draw is added",
      logparse.name_granted_draws(granted) == [granted[0], granted[1], "Player 2 drew a card", granted[2]])
check("but not when the log has it", logparse.name_granted_draws(
    granted + ["Player 2 drew a card"]) == granted + ["Player 2 drew a card"])

# -- advice --------------------------------------------------------------
import time  # noqa: E402

from lorcana.live import advice  # noqa: E402
from lorcana.review.position import DeckModel, build_world  # noqa: E402

RAYA_, ZOO, GTS = ("Raya - Determined Explorer", "Zootopia - Police Headquarters",
                   "Get to Safety!")
FAT, KHAN = "Fat Cat's Club - Seedy Headquarters", "Khan Stadium - State of the Art"
hand2 = recording.opening_hand(GAME2, K.board)


def at_line(frames, text):
    """The first settled frame whose log ends with a line holding `text`."""
    return next(f for f in recording.settled(frames) if text in f["log"][-1]["s"])


def refused(fr):
    try:
        advice.position(fr, K, hand2)
    except advice.NoAdvice as e:
        return str(e)


check("no advice during the mulligan", "Mulligan" in (refused(GAME2[0]) or ""))
check("nor on the bot's turn", "own turn" in (refused(at_line(GAME2, "Opponent drew")) or ""))
check("nor after the game", "over" in (refused(GAME2[-1]) or ""))

snap, lines = advice.position(at_line(GAME2, "You drew The Headless"), K, hand2)
check("start of a turn", snap.when == "start" and snap.turn == 6)
snap, lines = advice.position(at_line(GAME2, "NEW INFORMATION Discarded"), K, hand2)
mine = DeckModel([c.name for c in parse_decklist("test/logs/game027.deck.txt", db)[0]])
g = build_world(snap, db, mine, mine, 1)
check("middle of a turn: Raya is at Zootopia, whose draw is used up",
      snap.when == "mid" and any(f[0] == "zoo" for f in g.turn_flags if isinstance(f, tuple)),
      g.turn_flags)
say = {advice.note(g, a)["say"] for a in g.legal_actions()}
check("moves in words", {"End your turn", f"Ink {KHAN}", f"Quest with {RAYA_} (+2 lore)"} <= say, say)

before = advice.my_moves(lines, K)
later = advice.my_moves(recording.log_lines(at_line(GAME2, "You quested with Raya"), hand2), K)
check("what you did, in order; the location Get to Safety! played isn't yours",
      later[len(before):] == [("play", GTS), ("ink", BEAST), ("play", KHAN), ("quest", RAYA_)],
      later[len(before):])
steps = lambda *keys: [{"key": list(k)} for k in keys]
plan = steps(("play", GTS), ("quest", RAYA_), ("ink", BEAST), ("play", KHAN), ("pass",))
check("steps are ticked off in any order",
      advice.follow(plan, before, later) == ([True, True, True, True, False], None))
check("another move makes it old",
      "something else" in advice.follow(steps(("play", GTS), ("pass",)), before, later)[1])
check("so does a card drawn on the way",
      "drew" in advice.follow(plan, before, before + [("draw", "X - Y")])[1])
check("unless only ending the turn is left",
      advice.follow(steps(("play", GTS), ("pass",)), [], [("play", GTS), ("draw", "X")])
      == ([True, False], None))
check("and taking a move back", "back" in advice.follow(plan, later, before)[1])

R = live_recorder.Recorder(tempfile.mkdtemp(), K, say=lambda s: None)
d = R.decks(recording.log_lines(REAL[2]))
check("no opponent card seen: three whole decks, not an empty one",
      len(d["opps"]) == 3 and all(len(o) >= 60 for o in d["opps"]), d["say"])
d = R.decks(lines)
check("your deck is recognised", d["mine"] and len(d["mine"]) == 60, d["say"])

# -- tablet layout: no log; positions from a real screenshot (1210 x 587) --
RAYA = "Raya - Determined Explorer"
HAND = [RAYA, "Diablo - Watchful Raven", "Zootopia - Police Headquarters",
        "Khan Stadium - State of the Art", SH, "Flash - Efficient Clerk"]
box = lambda x, y, w, h, **kw: dict(x=x, y=y, w=w, h=h, **kw)
tab = {"view": {"w": 1210, "h": 587}, "log": None, "mulligan": False,
       "lore": [box(20, 50, 40, 14, n=0), box(20, 568, 40, 14, n=0)],
       "texts": [box(175, 50, 30, 16, s="0/1"), box(175, 534, 30, 16, s="1/1"),
                 box(1155, 38, 35, 20, s="52"), box(1155, 522, 35, 20, s="52"),
                 box(660, 70, 52, 16, s="6 cards")],
       "cards": [box(419 + 89 * i, -84, 88, 124, name="Card back", badges=[]) for i in range(6)]
       + [box(608, 106, 73, 103, name="Higgins - Undercover Officer", badges=["Drying"]),
          box(608, 296, 73, 103, name=RAYA, badges=[])]
       + [box(419 + 89 * i, 482, 88, 124, name=n, badges=[]) for i, n in enumerate(HAND)]}
b = K.board(tab)
check("tablet: hands", b.me.hand == HAND and b.opp.hand_size == 6, b)
check("tablet: boards", [p.name for p in b.me.play] == [RAYA] and len(b.opp.play) == 1, b)
check("tablet: ink and decks", (b.me.ink_ready, b.me.ink_total, b.opp.ink_ready,
                                b.opp.ink_total, b.me.deck, b.opp.deck)
      == (1, 1, 0, 1, 52, 52), b)

# -- a real (short) search, in its own processes ------------------------
# A new process would run this script again from the top; without a file name
# for it, it starts clean.
del __file__
A = advice.Adviser(K, live_recorder.DEFAULT_CARDS, iters=60)
R.adviser = A
fr = at_line(GAME2, "You drew The Headless")
for f in GAME2[:3]:
    R.add({"game": "gamegame", "frame": f})
a = R.ask({"game": "gamegame", "frame": fr})["advice"]
check("thinking at once", a["status"] == "thinking" and a["turn"] == 6, a)
a = R.ask({"game": "gamegame", "frame": fr})["advice"]     # asked twice
for _ in range(600):
    if a["status"] != "thinking":
        break
    time.sleep(0.1)
    a = R.advice("gamegame")
check("a plan that ends the turn", a["status"] == "ready"
      and a["steps"][-1]["say"] == "End your turn" and 0 <= a["value"] <= 1, a)
R.lines["gamegame"] = recording.log_lines(at_line(GAME2, "You drew Flash"), hand2)
check("old by the next turn", R.advice("gamegame")["status"] == "old")
check("another game has none", R.advice("othergame") is None)
A.close()

# -- the helper ---------------------------------------------------------
GAME = "01a2cd3a-9929-767f-b3be-68bb2d4659a5"
folder = tempfile.mkdtemp()
srv = HTTPServer(("127.0.0.1", 0), live_recorder.handler(
    live_recorder.Recorder(folder, K, say=lambda s: None)))
threading.Thread(target=srv.serve_forever, daemon=True).start()


def send(message, origin="chrome-extension://abcdefgh"):
    h = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=20)
    h.request("POST", "/frame", json.dumps(message), {"Origin": origin} if origin else {})
    r = h.getresponse()
    return r.status, json.loads(r.read())


check("a web page can't send frames", send({"game": GAME, "frame": FR[1]},
                                           "https://example.com")[0] == 403)
check("nor can a request without an origin", send({"game": GAME, "frame": FR[1]}, None)[0] == 403)
check("a path as the game id is refused", send({"game": "../../evil-0000", "frame": FR[1]})[0] == 400)
check("a game against a person is refused",
      send({"game": GAME, "frame": {**FR[1], "bot_game": False}})[1]["ok"] is False)
check("nothing written so far", not _os.listdir(folder), _os.listdir(folder))
replies = [send({"game": GAME, "t": i, "frame": f}) for i, f in enumerate(FR)]
check("a whole game: accepted, no differences",
      all(s == 200 and r["ok"] and not r.get("differences") for s, r in replies), replies)
text = open(_os.path.join(folder, GAME + ".log"), encoding="utf-8").read()
check("log file: opening hand first, no undone quest",
      text.startswith("Your starting hand: Dash Parr") and "quested with Beast" not in text)
check("recording reloads", recording.load(_os.path.join(folder, GAME + ".jsonl")) == FR)
srv.shutdown()

done()
