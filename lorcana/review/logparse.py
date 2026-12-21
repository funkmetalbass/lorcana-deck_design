"""Log text -> a list of events.

Understands the finished-game grammar that lorcana_boardstate.py reads
("--- Turn 3 ---", "Player 1 played X (cost 2)", "... (+1 [LORE], 0 -> 1)")
and the in-progress grammar ("Turn 3", "You played X (cost 2) · 3m"), which
is first converted with lorcana_boardstate_partial.normalize.

Each event is a tuple whose first field is its kind:

    ("turn", n)                       turn header
    ("begin", P)                      P's turn begins
    ("draw", P, [names])              named draw(s)
    ("draw_hidden", P, n)             n cards drawn face down
    ("ink", P, name)
    ("play", P, name, cost)
    ("shift", P, top, base, cost)
    ("sing", P, song, [singers])
    ("quest", P, name, lore_after)
    ("challenge", P, attacker, defender, defender_damage, attacker_damage)
    ("discard", P, name)              discarded from hand
    ("banished", name)
    ("damage", name, n)               damage from an effect
    ("tohand", P)                     revealed and put into hand (no name)
    ("lore", P, lore_after)           any other "a -> b" lore change
    ("mulligan", P, [names] | n)
    ("boost", P)
    ("won", P, lore)
    ("pass", P)                       "ended ... turn"
    ("other", P | None, line)         a line this parser can't place

P is the label used by the log ("Player 1" / "Player 2"). Every event also
carries its source line number and text: parse() returns (event, lineno,
text) triples.
"""
import os
import re
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PLAYER = r"(Player \d+)"

RE_TURN = re.compile(r"^--- Turn (\d+) ---")
RE_BEGIN = re.compile(rf"^{PLAYER}'s turn begins")
RE_PASS = re.compile(rf"^{PLAYER} ended ")
RE_INK = re.compile(rf"^{PLAYER} added (.+?) to ink(?:well)?\b")
RE_PLAY = re.compile(rf"^{PLAYER} played (.+?) \(cost (\d+)\)")
RE_SHIFT = re.compile(rf"^{PLAYER} shifted (.+?) onto (.+?) \(Shift(?: (\d+))?")
RE_SING = re.compile(rf"^{PLAYER} sang (.+?) with (.+)$")
RE_QUEST = re.compile(rf"^{PLAYER} quested with (.+?) \(\+\d+ \[LORE\], \d+ -> (\d+)\)")
RE_WON = re.compile(rf"^{PLAYER} won with (\d+) \[LORE\]")
RE_BANISHED = re.compile(r"^(.+?) was banished\b")
RE_DEALT = re.compile(r"dealt (\d+) damage to (.+?)\.?$")
RE_DMG_CTR = re.compile(r"^(\d+) damage counters? (?:was |were )?put on (.+?)\.?$")
RE_DISCARD = re.compile(rf"^{PLAYER} discarded (.+?) from (?:their |your )?hand")
RE_DREWN = re.compile(rf"^{PLAYER} drew (\d+) cards?(?::\s*(.*))?$")
RE_DREW1 = re.compile(rf"^{PLAYER} drew (.+)$")
RE_TOHAND = re.compile(rf"^{PLAYER} revealed .+? put into (?:their |your )?hand")
RE_BOOST = re.compile(rf"^{PLAYER} boosted ")
RE_MULL = re.compile(rf"^{PLAYER} mulliganed (.+)$")
RE_CHAL_HEAD = re.compile(rf"^{PLAYER} challenged (.+?) with (.+?)\s*$")
RE_CHAL_SUM = re.compile(
    r"dealt \d+ dmg to (.+?) \((\d+)/\d+ \[WILLPOWER\].*?\), took \d+ dmg \((\d+)/\d+")
RE_LORE_ANY = re.compile(rf"^{PLAYER} .*?\[LORE\].*?(\d+) -> (\d+)")
RE_LEAD_PLAYER = re.compile(rf"^{PLAYER}\b")

# "Opponent drew a card" becomes this in lorcana_boardstate_partial.normalize
_HIDDEN_DRAW = "??? unknown-"


def _split_names(s):
    """'A, B and C' -> ['A', 'B', 'C'] (card names never contain ' and ')."""
    s = re.sub(r"\s*\(.*\)\s*$", "", s.strip())
    parts = re.split(r",\s*|\s+and\s+", s)
    return [p.strip() for p in parts if p.strip()]


def is_partial(lines):
    """In-progress logs have 'Turn N' headers and You/Opponent subjects."""
    for ln in lines[:200]:
        t = ln.strip()
        if re.match(r"^--- Turn \d+ ---", t) or t.startswith("Player 1"):
            return False
        if re.match(r"^Turn \d+\b", t) or t.startswith(("You ", "Your ", "Opponent")):
            return True
    return False


def normalize_partial(lines):
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    import lorcana_boardstate_partial as partial
    return partial.normalize(lines)


def parse_line(ln):
    """One finished-grammar line -> an event tuple, or None for blank lines."""
    ln = ln.strip()
    if not ln:
        return None
    m = RE_TURN.match(ln)
    if m:
        return ("turn", int(m.group(1)))
    m = RE_BEGIN.match(ln)
    if m:
        return ("begin", m.group(1))
    m = RE_PASS.match(ln)
    if m:
        return ("pass", m.group(1))
    m = RE_MULL.match(ln)
    if m:
        body = m.group(2).strip()
        mc = re.match(r"^(\d+) cards?\b", body)
        return ("mulligan", m.group(1), int(mc.group(1)) if mc else _split_names(body))
    m = RE_INK.match(ln)
    if m:
        return ("ink", m.group(1), m.group(2).strip())
    m = RE_SHIFT.match(ln)
    if m:
        return ("shift", m.group(1), m.group(2).strip(), m.group(3).strip(),
                int(m.group(4)) if m.group(4) else None)
    m = RE_PLAY.match(ln)
    if m:
        return ("play", m.group(1), m.group(2).strip(), int(m.group(3)))
    m = RE_SING.match(ln)
    if m:
        return ("sing", m.group(1), m.group(2).strip(), _split_names(m.group(3)))
    m = RE_QUEST.match(ln)
    if m:
        return ("quest", m.group(1), m.group(2).strip(), int(m.group(3)))
    m = RE_WON.match(ln)
    if m:
        return ("won", m.group(1), int(m.group(2)))
    head = ln.split("|")[0].strip()
    m = RE_CHAL_HEAD.match(head)
    if m:
        s = RE_CHAL_SUM.search(ln)
        if s:
            return ("challenge", m.group(1), m.group(3).strip(), s.group(1).strip(),
                    int(s.group(2)), int(s.group(3)))
        return ("challenge", m.group(1), m.group(3).strip(), m.group(2).strip(),
                None, None)
    m = RE_DISCARD.match(ln)
    if m:
        return ("discard", m.group(1), m.group(2).strip())
    m = RE_DREWN.match(ln)
    if m:
        n = int(m.group(2))
        names = _split_names(m.group(3)) if m.group(3) else []
        if len(names) == n:
            return ("draw", m.group(1), names)
        return ("draw_hidden", m.group(1), n)
    m = RE_DREW1.match(ln)
    if m:
        name = m.group(2).strip()
        if name.startswith(_HIDDEN_DRAW) or name in ("a card", "1 card"):
            return ("draw_hidden", m.group(1), 1)
        return ("draw", m.group(1), [name])
    m = RE_TOHAND.match(ln)
    if m:
        return ("tohand", m.group(1))
    m = RE_BOOST.match(ln)
    if m:
        return ("boost", m.group(1))
    m = RE_BANISHED.match(ln)
    if m:
        return ("banished", m.group(1).strip())
    m = RE_DMG_CTR.match(ln)
    if m:
        return ("damage", m.group(2).strip(), int(m.group(1)))
    m = RE_DEALT.search(ln)
    if m and "[WILLPOWER]" not in ln:
        return ("damage", m.group(2).strip(), int(m.group(1)))
    m = RE_LORE_ANY.match(ln)
    if m:
        return ("lore", m.group(1), int(m.group(3)))
    m = RE_LEAD_PLAYER.match(ln)
    return ("other", m.group(1) if m else None, ln)


def parse(text_or_lines):
    """Log text (or its lines) -> (events, partial?). events are
    (event, lineno, line) triples; lineno counts lines of the normalized log."""
    lines = (text_or_lines.splitlines() if isinstance(text_or_lines, str)
             else list(text_or_lines))
    partial = is_partial(lines)
    if partial:
        lines = normalize_partial(lines)
    out = []
    for i, ln in enumerate(lines, 1):
        ev = parse_line(ln)
        if ev is not None:
            out.append((ev, i, ln.strip()))
    return out, partial
