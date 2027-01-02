"""A recording (one JSON object per line, one per frame) -> a game log.

The live page gives two things a copied log doesn't:
  - moves that were taken back are struck through, so they are dropped here
    exactly (lorcana/review/logclean.py has to infer them)
  - your opening hand, read off the mulligan screen
"""
import gzip
import json
import re


def load(path):
    out = []
    with (gzip.open if str(path).endswith(".gz") else open)(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line)["frame"])
    return out


def opening_hand(frames, read_board):
    """Your seven cards before the mulligan, or None if they weren't seen."""
    for fr in frames:
        if fr.get("mulligan"):
            b = read_board(fr)
            if b and len(b.me.hand) == 7 and not b.unknown:
                return b.me.hand
        elif fr.get("log"):
            return None
    return None


def log_lines(frame, hand=None):
    """The in-progress log of `frame` without taken-back moves."""
    lines = [e["s"] for e in frame.get("log") or [] if not e.get("undone")]
    if lines and hand and not any(re.match(r"^Your (starting|opening) hand:", ln)
                                  for ln in lines):
        lines.insert(0, "Your starting hand: " + ", ".join(hand))
    return lines


def taken_back(frame):
    return [e["s"] for e in frame.get("log") or [] if e.get("undone")]


def settled(frames):
    """The last frame at each length of the log: the board has caught up with
    the log by then. Frames without a log are left out."""
    out = []
    for fr in frames:
        if not fr.get("log"):
            continue
        key = [(e["s"], bool(e.get("undone"))) for e in fr["log"]]
        if out and out[-1][0] == key:
            out[-1] = (key, fr)
        else:
            out.append((key, fr))
    return [fr for _, fr in out]
