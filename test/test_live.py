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
