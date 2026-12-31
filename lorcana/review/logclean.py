"""Make a client log say only what really happened, before it is tracked.

The client writes some things twice or not at all:
  - a challenge's banishes, before and again after its "dealt ... took" line;
  - "WAY OF THE HERO (Granted) draws a card" with no line naming the draw;
  - a song played for free off the deck (MASH-UP), which never was in hand;
  - moves that were taken back. The log keeps the undone lines and simply
    carries on with what was played instead, with no marker (a cancelled
    choice does say "cancelled X").

strip_undos() finds the taken-back moves by contradiction: more ink spent than
there was, lore that jumps back, a character that quests twice. An undo takes
back the latest actions, so it is one unbroken run of a turn's actions, and
it never includes a named draw (the client only allows it when nothing was
revealed). The run whose removal settles the most contradictions is dropped;
nothing is dropped unless it settles at least one.
"""
import re

from . import logparse, tracker

RE_ACTION = re.compile(
    r"^Player (\d+) (?:added .+ to ink|played |shifted |sang |quested with |"
    r"challenged [^|]+\||moved .+ to |boosted |activated )")
RE_TURN = re.compile(r"^--- Turn (\d+) ---")


def tidy(lines):
    """Drop doubled banishes and free plays, add unnamed draws, and apply
    explicit "cancelled" lines."""
    lines = [ln.rstrip("\n") for ln in lines]
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^(Player \d+) cancelled (.+?)(?: — .*)?$", ln)
        if m:
            start = f"{m.group(1)} played {m.group(2)}"
            for j in range(len(out) - 1, -1, -1):
                if out[j].startswith(start):
                    del out[j:]
                    break
                if RE_TURN.match(out[j]):
                    break
            i += 1
            continue
        if re.match(r"^Player \d+ challenged [^|]*$", ln):
            j = i + 1
            while j < len(lines) and j - i < 12 and not lines[j].startswith(ln + " |") \
                    and not RE_TURN.match(lines[j]):
                j += 1
            if j < len(lines) and lines[j].startswith(ln + " |"):
                out += [b for b in lines[i + 1:j] if not re.match(r"^.+ was banished\b", b)]
                i = j
                continue
        out.append(ln)
        i += 1
    lines, out = out, []
    who = None
    for i, ln in enumerate(lines):
        m = re.match(r"^(Player \d+)'s turn begins", ln)
        who = m.group(1) if m else who
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        prev = lines[i - 1] if i else ""
        if re.match(r"^Player \d+ played .+ \(cost \d+ → 0\)\s*$", ln) \
                and "(MASH-UP)" in prev + nxt:
            continue
        out.append(ln)
        if re.search(r"\(Granted\) draws a card", ln) \
                and not re.match(r"^Player \d+ drew ", nxt) and who:
            out.append(f"{who} drew a card")
    return out


def _problems(lines, label, kw):
    ev, _ = logparse.parse(lines, name_ok=kw["name_ok"])
    t = tracker.track(ev, label, kw["card_type"], kw["card_text"])
    return t.problems


def _turns(lines):
    """[(turn number, active player's number, first line, end line)]."""
    marks = [i for i, ln in enumerate(lines) if RE_TURN.match(ln)] + [len(lines)]
    out = []
    for a, b in zip(marks, marks[1:]):
        who = next((m.group(1) for ln in lines[a:b]
                    for m in [re.match(r"^Player (\d+)'s turn begins", ln)] if m), None)
        out.append((int(RE_TURN.match(lines[a]).group(1)), who, a, b))
    return out


def _runs(lines, who, a, b):
    """Every (start, end) run of whole actions of player `who` in lines a..b."""
    starts = [i for i in range(a, b)
              if (m := RE_ACTION.match(lines[i])) and m.group(1) == who]
    stop = next((i for i in range(a, b) if re.match(rf"^Player {who} ended ", lines[i])), b)
    for x, i in enumerate(starts):
        for n, j in enumerate(starts[x + 1:] + [stop], 1):
            if j <= i:
                continue
            if any(re.match(r"^Player \d+ drew ", ln) for ln in lines[i:j]):
                break
            yield i, j, n


def strip_undos(lines, me, max_undos=20, **kw):
    """(lines without taken-back moves of player `me`, [(turn, [lines dropped])])."""
    who = me.split()[-1]
    dropped = []
    for _ in range(max_undos):
        base = _problems(lines, me, kw)
        if not base:
            break
        first = base[0][0]
        best = None
        for turn, active, a, b in _turns(lines):
            if active != who or turn > first:
                continue
            for i, j, n in _runs(lines, who, a, b):
                left = len(_problems(lines[:i] + lines[j:], me, kw))
                key = (left, first - turn, n, i)
                if left < len(base) and (best is None or key < best[0]):
                    best = (key, turn, i, j)
        if best is None:
            break
        _, turn, i, j = best
        dropped.append((turn, lines[i:j]))
        lines = lines[:i] + lines[j:]
    return lines, dropped


def clean(text, me, db):
    """(cleaned text, undone moves) for one finished log."""
    kw = dict(name_ok=lambda n: db.get(n) is not None,
              card_type=lambda n: db.get(n).card_type if db.get(n) else None,
              card_text=lambda n: db.get(n).text if db.get(n) else "")
    old = tracker.MOVE_COST[0]
    tracker.MOVE_COST[0] = lambda n: (db.get(n).move_cost or 0) if db.get(n) else 0
    try:
        lines, dropped = strip_undos(tidy(text.splitlines()), me, **kw)
    finally:
        tracker.MOVE_COST[0] = old
    return "\n".join(lines) + "\n", dropped
