#!/usr/bin/env python3
"""Save your Duels.ink bot games as you play them.

    python3 tools/live_recorder.py                    # leave this running while you play
    python3 tools/live_recorder.py check GAME.jsonl   # tracker vs. screen, whole recording
    python3 tools/live_recorder.py log GAME.jsonl     # just the game log, to stdout

It receives what the browser extension (extension/duels-recorder) reads off
the page and keeps two files per game in recordings/:

    <game>.jsonl      every settled frame: the board and the log
    <game>.log        the game log so far, without moves you took back

The .log works with the reviewer:

    python3 tools/review_game.py recordings/<game>.log --deck my_decks/deck.txt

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
sys.path.insert(0, ROOT)

from lorcana.cards import CardDB  # noqa: E402
from lorcana.live import check, recording  # noqa: E402

DEFAULT_CARDS = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
PORT = 8765                     # also in the extension's manifest and background.js
MAX_BODY = 4 * 1024 * 1024
GAME_ID = re.compile(r"[0-9a-fA-F-]{8,64}")
EXTENSION = re.compile(r"(chrome|moz)-extension://[\w-]+")


class Recorder:
    def __init__(self, folder, cards, say=print):
        self.folder, self.cards, self.say = folder, cards, say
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
        return {"ok": True, "turn": tracker.turn, "differences": diffs}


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
            if self.path != "/frame":
                return self.answer(404, {"error": "no such page"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= MAX_BODY:
                    return self.answer(413, {"error": "bad size"})
                message = json.loads(self.rfile.read(size))
                frame = message["frame"]
                if not GAME_ID.fullmatch(message["game"]) or not isinstance(frame, dict):
                    raise ValueError("bad frame")
            except (ValueError, KeyError, TypeError):
                return self.answer(400, {"error": "not a frame"})
            if frame.get("bot_game") is not True:
                return self.answer(200, {"ok": False, "error": "bot games only"})
            try:
                self.answer(200, recorder.add(message))
            except Exception as e:      # keep recording; the frame is saved first
                recorder.say(f"    could not check this frame: {type(e).__name__}: {e}")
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

    server = HTTPServer(("127.0.0.1", PORT),
                        handler(Recorder(args.dir, cards, lambda s: print(s, flush=True))))
    print(f"Waiting for the extension. Games are saved in {args.dir}. Ctrl+C to stop.",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
