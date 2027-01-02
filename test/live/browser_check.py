#!/usr/bin/env python3
"""End-to-end check of the recorder: the real extension in Chromium, on
mock_page.html served as duels.ink, talking to the real helper.

    python3 test/live/browser_check.py [--save]

Needs Playwright and its Chromium (pip install playwright; playwright install
chromium), which is why run_tests.py doesn't run it. --save rewrites
mock_game.jsonl, the recording test/test_live.py checks.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), HERE]

import game  # noqa: E402
import live_recorder  # noqa: E402
from lorcana.cards import CardDB  # noqa: E402
from lorcana.live import check, recording  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

EXT = os.path.join(ROOT, "extension", "duels-recorder")
BOT, HUMAN = "01a2cd3a-9929-767f-b3be-68bb2d4659a5", "01a2cd3a-0000-0000-0000-000000000000"


def main():
    page_html = open(os.path.join(HERE, "mock_page.html"), encoding="utf-8").read()
    out = tempfile.mkdtemp()
    cards = check.Cards(CardDB(live_recorder.DEFAULT_CARDS))
    start = lambda: HTTPServer(("127.0.0.1", live_recorder.PORT),
                               live_recorder.handler(live_recorder.Recorder(out, cards)))
    problems = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            tempfile.mkdtemp(), channel="chromium", headless=True,
            viewport={"width": 1464, "height": 823},
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
        ctx.route("https://duels.ink/**", lambda r: r.fulfill(
            body=page_html, content_type="text/html; charset=utf-8"))
        page = ctx.new_page()
        page.on("console", lambda m: print("  page:", m.text) if "recorder" in m.text else None)

        # a game against a person: nothing may be recorded
        page.goto(f"https://duels.ink/game/{HUMAN}")
        for s in game.STATES[1:3]:
            page.evaluate("s => render(s)", {**s, "opponent": "Somebody"})
            time.sleep(1.5)

        # the first two moments happen before the helper is started
        page.goto(f"https://duels.ink/game/{BOT}")
        server = None
        for i, s in enumerate(game.STATES):
            if i == 2:
                server = start()
                threading.Thread(target=server.serve_forever, daemon=True).start()
            page.evaluate("s => render(s)", s)
            time.sleep(2)
        ctx.close()
        server.shutdown()

    if os.listdir(out) and sorted(os.listdir(out)) != [f"{BOT}.jsonl", f"{BOT}.log"]:
        problems.append(f"unexpected files: {os.listdir(out)}")
    path = os.path.join(out, f"{BOT}.jsonl")
    if not os.path.exists(path):
        sys.exit("FAIL: nothing was recorded")
    frames = recording.load(path)
    if len(frames) != len(game.STATES):
        problems.append(f"{len(frames)} frames for {len(game.STATES)} moments")
    for turn, line, *found in check.check_recording(frames, cards):
        diffs = sum(found, [])
        print(f"turn {turn}: {line}: {diffs or 'matches'}")
        problems += diffs
    if "--save" in sys.argv:
        shutil.copy(path, os.path.join(HERE, "mock_game.jsonl"))
    print("FAIL " + "; ".join(problems) if problems else "PASS")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
