"""Feed a recording's log to the reviewer's tracker and compare the position
it arrives at with the board that was on screen."""
import re
from collections import Counter

from ..review import logparse, tracker
from . import board as boards, recording


class Cards:
    """The lookups the parser and tracker need, from a CardDB."""

    def __init__(self, db):
        self.db = db

    def type(self, name):
        c = self.db.get(name)
        return c.card_type if c else None

    def text(self, name):
        c = self.db.get(name)
        return c.text if c else ""

    def move_cost(self, name):
        c = self.db.get(name)
        return (c.move_cost or 0) if c else 0

    def known(self, name):
        return self.db.get(name) is not None

    def board(self, frame):
        return boards.read(frame, self.type)


def track(lines, cards):
    """The tracker after `lines` of an in-progress log. You are Player 1."""
    events, _ = logparse.parse(lines, name_ok=cards.known)
    t = tracker.Tracker("Player 1", cards.type, cards.text)
    t.move_cost = cards.move_cost
    for ev, lineno, text in events:
        t.feed(ev, lineno, text)
    return t


def _names(counter):
    return ", ".join(f"{n} x{k}" if k > 1 else n for n, k in sorted(counter.items()))


def _compare_lists(who, what, tracked, shown, out):
    a, b = Counter(tracked), Counter(shown)
    if a - b:
        out.append(f"{who}: {what} only in the tracker: {_names(a - b)}")
    if b - a:
        out.append(f"{who}: {what} only on screen: {_names(b - a)}")


def _describe(name, exerted, damage, at):
    return (name + (" (exerted)" if exerted else "")
            + (f" [{damage} damage]" if damage else "") + (f" at {at}" if at else ""))


def differences(t, b):
    """What the tracker `t` and the Board `b` disagree about, as sentences."""
    out = []
    for who, s, v in (("you", t.side("Player 1"), b.me),
                      ("opponent", t.side("Player 2"), b.opp)):
        if v.lore is not None and s.lore != v.lore:
            out.append(f"{who}: lore {s.lore} in the tracker, {v.lore} on screen")
        ready = max(0, len(s.ink) - s.spent)
        if (ready, len(s.ink)) != (v.ink_ready, v.ink_total):
            out.append(f"{who}: ink {ready}/{len(s.ink)} in the tracker, "
                       f"{v.ink_ready}/{v.ink_total} on screen")
        if v.discard is not None and len(s.discard) != v.discard:
            out.append(f"{who}: discard of {len(s.discard)} in the tracker, "
                       f"{v.discard} on screen")
        if len(s.hand) != v.hand_size:
            out.append(f"{who}: hand of {len(s.hand)} in the tracker, "
                       f"{v.hand_size} on screen")
        elif who == "you":
            known = [n for n in s.hand_names() if n]
            missing = Counter(known) - Counter(v.hand)
            if missing:
                out.append(f"you: in the tracked hand but not on screen: {_names(missing)}")
        where = {loc.cid: loc.name for loc in s.locs}
        tracked = [(c.name, c.exerted, c.damage, where.get(c.at)) for c in s.permanents()]
        shown = [(p.name, p.exerted, p.damage, p.at) for p in v.play]
        names = Counter(p[0] for p in tracked), Counter(p[0] for p in shown)
        if names[0] != names[1]:
            _compare_lists(who, "in play", names[0].elements(), names[1].elements(), out)
        else:
            _compare_lists(who, "state", [_describe(*p) for p in tracked],
                           [_describe(*p) for p in shown], out)
    return out


def check_frame(frame, cards, hand=None):
    """(tracker, board, differences) for one frame that has a log and a table,
    else None."""
    b = cards.board(frame)
    lines = recording.log_lines(frame, hand)
    if b is None or not lines or frame.get("mulligan"):
        return None
    t = track(lines, cards)
    return t, b, differences(t, b)


def subject(difference):
    """What a difference is about: ("opponent", "ink"), without the numbers."""
    who, what = difference.split(": ", 1)
    return who, re.match(r"in play|in the tracked hand|\w+", what).group(0)


def lasting(before, now):
    """The differences in `now` about something that already differed in
    `before`. The log runs ahead of the animations on the bot's turn, so a
    difference seen once and gone at the next move is only the screen lagging."""
    old = {subject(d) for d in before}
    return [d for d in now if subject(d) in old]


def check_recording(frames, cards):
    """[(turn, last log line, differences, lagging)] over the settled frames.
    `lagging` are differences that were gone one move later."""
    hand = recording.opening_hand(frames, cards.board)
    rows = []
    for fr in recording.settled(frames):
        r = check_frame(fr, cards, hand)
        if r:
            rows.append((r[0].turn, recording.log_lines(fr)[-1], r[2]))
    out = []
    for i, (turn, line, diffs) in enumerate(rows):
        near = [r[2] for r in rows[max(0, i - 1):i] + rows[i + 1:i + 2]]
        # the last position has nothing after it to clear it up
        real = diffs if i == len(rows) - 1 else \
            [d for d in diffs if any(lasting(n, [d]) for n in near)]
        out.append((turn, line, real, [d for d in diffs if d not in real]))
    return out
