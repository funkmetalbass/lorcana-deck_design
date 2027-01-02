#!/usr/bin/env python3
"""Save your Duels.ink bot games as you play them, and give advice on request.

    python3 tools/live_recorder.py                    # leave this running while you play
    python3 tools/live_recorder.py --deck my_decks/deck.txt
    python3 tools/live_recorder.py check GAME.jsonl   # tracker vs. screen, whole recording
    python3 tools/live_recorder.py log GAME.jsonl     # just the game log, to stdout

It receives what the browser extension (extension/duels-recorder) reads off
the page and keeps two files per game in recordings/:

    <game>.jsonl      every settled frame: the board and the log
    <game>.log        the game log so far, without moves you took back

The .log works with the reviewer:

    python3 tools/review_game.py recordings/<game>.log --deck my_decks/deck.txt

The "Advise me" button on the game page asks the engine for its line from the
position on screen (lorcana/live/advice.py). Your deck is --deck, or the file
in my_decks/ (then meta_decks/, opponent_decks/) that fits the cards you have
shown; the opponent's is the best fit too, or else the cards they showed.

After each move it also rebuilds the position from the log and prints where
that differs from the screen. It listens on this computer only (127.0.0.1)
and accepts frames only from a browser extension.
"""
import argparse
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]

from lorcana.cards import CardDB  # noqa: E402
from lorcana.live import advice, check, recording  # noqa: E402
from lorcana.review import logparse  # noqa: E402
import review_game  # noqa: E402

DEFAULT_CARDS = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
PORT = 8765                     # also in the extension's manifest and background.js
ENOUGH_SEEN = 6                 # opponent's cards before naming their deck
MAX_BODY = 4 * 1024 * 1024
GAME_ID = re.compile(r"[0-9a-fA-F-]{8,64}")
EXTENSION = re.compile(r"(chrome|moz)-extension://[\w-]+")


class Recorder:
    def __init__(self, folder, cards, say=print, adviser=None, deck=None):
        self.folder, self.cards, self.say = folder, cards, say
        self.adviser, self.deck = adviser, deck
        self.lines = {}         # game -> its latest log lines
        self.frames = {}        # game -> frames kept for the opening hand
        self.last = {}          # game -> (log, differences) last reported
        self.before = {}        # game -> (log, its differences, the move before's)
        os.makedirs(folder, exist_ok=True)

    def path(self, game, ext):
        return os.path.join(self.folder, f"{game}.{ext}")

    def _open(self, game, frame):
        if game not in self.frames:
            old = self.path(game, "jsonl")     # the helper was restarted mid-game
            self.frames[game] = recording.load(old) if os.path.exists(old) else []
            self.say(f"game {game}: recording"
                     + (f" against {frame['opponent']}" if frame.get("opponent") else ""))
        seen = self.frames[game]
        if len(seen) < 400:
            seen.append(frame)

    def add(self, message):
        """Store one frame; returns what the extension shows."""
        game, frame = message["game"], message["frame"]
        self._open(game, frame)
        with open(self.path(game, "jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
        hand = recording.opening_hand(self.frames[game], self.cards.board)
        lines = recording.log_lines(frame, hand)
        if not lines:
            return {"ok": True}
        self.lines[game] = lines
        with open(self.path(game, "log"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        r = check.check_frame(frame, self.cards, hand)
        if r is None:
            return {"ok": True}
        tracker, _, found = r
        # said only when it outlasts a move: the screen lags behind the log
        old_lines, old, earlier = self.before.get(game, (None, [], []))
        if old_lines != lines:
            earlier = old
        self.before[game] = (lines, found, earlier)
        diffs = check.lasting(earlier, found)
        if self.last.get(game) != (lines, diffs):
            self.last[game] = (lines, diffs)
            self.say(f"turn {tracker.turn}: {lines[-1]}")
            for d in diffs:
                self.say(f"    differs - {d}")
        return {"ok": True, "turn": tracker.turn, "differences": diffs,
                "advice": self.advice(game)}

    # -- advice ---------------------------------------------------------
    def decks(self, lines):
        """Both sides' cards, as advice.Adviser.ask wants them."""
        db = self.cards.db
        events, _ = logparse.parse(lines, name_ok=self.cards.known)
        mine, theirs = (review_game.seen_cards(events, p) for p in ("Player 1", "Player 2"))
        short = lambda path: re.sub(
            r"^set\d+meta_", "", os.path.splitext(os.path.basename(path))[0]).replace("_", " ")
        names = lambda cards: [c.name for c in cards]
        if self.deck:
            my, yours = names(review_game.load_deck(self.deck, db)), short(self.deck)
        else:
            path, cards, fit = review_game.pick_deck(mine, db, review_game.MY_DECK_DIRS)
            known = bool(path) and fit >= 0.9
            my = names(cards) if known else None
            yours = short(path) if known else \
                "not found in my_decks, so only the cards you have shown (use --deck)"
        n = sum(theirs.values())
        best = review_game.rank_decks(theirs, db, review_game.OPP_DECK_DIRS)
        best = best[:3] if n else best[::max(1, len(best) // 3)][:3]   # none seen: a spread
        if n >= ENOUGH_SEEN and best and best[0][3] >= review_game.MATCH:
            opps, them = [names(best[0][2])], \
                f"{short(best[0][1])} ({100 * best[0][3]:.0f}% of the {n} cards seen)"
        elif n >= 2 * ENOUGH_SEEN or not best:
            opps, them = [], f"no known deck, so the {n} cards seen"
        else:                       # too early to say: a mix of the likeliest
            opps = [names(b[2]) for b in best]
            them = "too early to tell; trying " + ", ".join(short(b[1]) for b in best)
        return {"mine": my, "opps": opps, "my_seen": dict(mine), "opp_seen": dict(theirs),
                "say": {"yours": yours, "theirs": them}}

    def ask(self, message):
        """Start the engine on the frame in `message`."""
        game, frame = message["game"], message["frame"]
        if self.adviser is None:
            return {"ok": False, "advice": {"status": "no", "why": "Advice is switched off."}}
        self._open(game, frame)
        hand = recording.opening_hand(self.frames[game], self.cards.board)
        try:
            self.adviser.ask(game, frame, hand, self.decks)
        except advice.NoAdvice as e:
            return {"ok": True, "advice": {"status": "no", "why": str(e)}}
        self.lines[game] = recording.log_lines(frame, hand)
        self.say(f"    advice asked for turn {self.adviser.now['turn']}")
        return {"ok": True, "advice": self.advice(game)}

    def advice(self, game):
        if self.adviser is None or game not in self.lines:
            return None
        return self.adviser.state(game, self.lines[game])


def handler(recorder):
    class Handler(BaseHTTPRequestHandler):
        def answer(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            # Any web page can send requests to this port; only the extension may.
            if not EXTENSION.fullmatch(self.headers.get("Origin", "")):
                return self.answer(403, {"error": "extension only"})
            if self.path not in ("/frame", "/ask", "/advice"):
                return self.answer(404, {"error": "no such page"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= MAX_BODY:
                    return self.answer(413, {"error": "bad size"})
                message = json.loads(self.rfile.read(size))
                if self.path == "/advice":
                    return self.answer(200, {"ok": True,
                                             "advice": recorder.advice(str(message["game"]))})
                frame = message["frame"]
                if not GAME_ID.fullmatch(message["game"]) or not isinstance(frame, dict):
                    raise ValueError("bad frame")
            except (ValueError, KeyError, TypeError):
                return self.answer(400, {"error": "not a frame"})
            if frame.get("bot_game") is not True:
                return self.answer(200, {"ok": False, "error": "bot games only"})
            try:
                do = recorder.ask if self.path == "/ask" else recorder.add
                self.answer(200, do(message))
            except Exception as e:      # keep recording; the frame is saved first
                recorder.say(f"    could not use this frame: {type(e).__name__}: {e}")
                self.answer(200, {"ok": True, "error": str(e)})

        def log_message(self, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", choices=("serve", "check", "log"), default="serve")
    ap.add_argument("recording", nargs="?", help="a .jsonl file (check, log)")
    ap.add_argument("--dir", default=os.path.join(ROOT, "recordings"))
    ap.add_argument("--cards", default=DEFAULT_CARDS)
    ap.add_argument("--deck", help="your decklist, for advice (default: the best fit)")
    ap.add_argument("--iters", type=int, default=2400,
                    help="search effort per decision, for advice (default 2400)")
    args = ap.parse_args()
    if args.command != "serve" and not args.recording:
        ap.error(f"{args.command} needs a recording")
    cards = check.Cards(CardDB(args.cards))

    if args.command == "log":
        frames = recording.load(args.recording)
        logs = [f for f in frames if f.get("log")]
        if not logs:
            sys.exit("this recording has no game log (tablet layout?)")
        print("\n".join(recording.log_lines(
            logs[-1], recording.opening_hand(frames, cards.board))))
        return
    if args.command == "check":
        rows = check.check_recording(recording.load(args.recording), cards)
        bad = [r for r in rows if r[2]]
        for turn, line, diffs, _ in bad:
            print(f"turn {turn}, after \"{line}\"")
            for d in diffs:
                print(f"    {d}")
        lag = sum(1 for r in rows if r[3] and not r[2])
        print(f"{len(rows) - len(bad)} of {len(rows)} positions match the screen"
              + (f" ({lag} after the animations caught up)" if lag else ""))
        return

    if args.deck:
        review_game.load_deck(args.deck, cards.db)      # stop now if it has errors
    try:
        server = HTTPServer(("127.0.0.1", PORT), BaseHTTPRequestHandler)
    except OSError as e:
        sys.exit(f"port {PORT} is taken (is this already running?): {e}")
    adviser = advice.Adviser(cards, args.cards, iters=args.iters)
    server.RequestHandlerClass = handler(Recorder(
        args.dir, cards, lambda s: print(s, flush=True), adviser, args.deck))
    print(f"Waiting for the extension. Games are saved in {args.dir}. Ctrl+C to stop.",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        adviser.close()


if __name__ == "__main__":
    main()
