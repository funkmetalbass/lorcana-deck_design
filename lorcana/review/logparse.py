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
    ("hand", P, [names])              "P's starting hand: ..." (exact)
    ("mulligan", P, [names] | n, [drawn names] | None)
    ("ink_hidden", P)                 a card put into P's inkwell face down
    ("tohand", P, source)             "P put a card into hand(SOURCE)"
    ("returned", name, P)             a permanent returned to P's hand
    ("boost", P, name, n_under)
    ("drops", P, total)               ink drop counters P now has
    ("effect", line)                  ability text and step lines: nothing
                                      to track, the lines after them carry it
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
RE_PLAY = re.compile(rf"^{PLAYER} played (.+?) \(cost (?:\d+ → )?(\d+)[,)]")
RE_SHIFT = re.compile(rf"^{PLAYER} shifted (.+?) onto (.+?) \(Shift(?: (\d+))?")
RE_SING = re.compile(rf"^{PLAYER} sang (.+?) with (.+)$")
RE_QUEST = re.compile(rf"^{PLAYER} quested with (.+?) \(\+\d+ \[LORE\], \d+ -> (\d+)\)")
RE_WON = re.compile(rf"^{PLAYER} won with (\d+) \[LORE\]")
RE_BANISHED = re.compile(r"^(.+?) was banished\b")
RE_DEALT = re.compile(r"dealt (\d+) damage to (.+?)\.?$")
RE_DMG_CTR = re.compile(r"^(\d+) damage counters? (?:was |were )?put on (.+?)\.?$")
RE_DISCARD = re.compile(rf"^{PLAYER} discarded (.+?)(?: from (?:their |your )?hand.*)?$")
RE_TODECK = re.compile(rf"^(.+?) was returned to {PLAYER}'s deck")
RE_FROM_DISCARD = re.compile(r"^.+?'s [A-Z].*? Returned (.+?) from discard to hand")
RE_MOVED_DMG = re.compile(r"^Moved (\d+) damage counters? from (.+?) to (.+?)\.?$")
RE_REVEAL_HAND = re.compile(rf"^{PLAYER} revealed (.+?)\([^)]*\) - put into hand")
RE_MOVE = re.compile(rf"^{PLAYER} moved (.+?) to (.+?)$")
RE_DROPS_PAID = re.compile(rf"^{PLAYER} removed \d+ ink drops? to pay \d+ ink \((\d+) left\)")
RE_GAINS = re.compile(r"(?:gains \d+|grants Player \d \+\d+) \[LORE\] \((\d+) -> (\d+)\)")
RE_DREWN = re.compile(rf"^{PLAYER} drew (\d+) cards?(?::\s*(.*))?$")
RE_DREW1 = re.compile(rf"^{PLAYER} drew (.+)$")
RE_TOHAND = re.compile(rf"^{PLAYER} revealed .+? put into (?:their |your )?hand")
RE_PUT_HAND = re.compile(rf"^{PLAYER} put a card into (?:their |your )?hand\s*(?:\((.*)\))?")
RE_INK_HIDDEN = re.compile(rf"^A card was put into {PLAYER}'s inkwell")
RE_RETURNED = re.compile(rf"^(.+?) (?:was )?returned to {PLAYER}'s hand")
RE_BOOST = re.compile(rf"^{PLAYER} boosted (.+?)(?: \((\d+) cards? under\))?\s*$")
RE_START_HAND = re.compile(rf"^{PLAYER}'s (?:starting|opening) hand: (.*)$")
RE_MULL = re.compile(rf"^{PLAYER} mulliganed (.+)$")
RE_MULL_FULL = re.compile(rf"^{PLAYER} mulliganed (\d+) cards?(?::\s*(.*?))?(?:\.\s*Drew:\s*(.*))?$")
RE_DROPS = re.compile(rf"^{PLAYER} got (\d+) ink drops? from .+? \((\d+) total\)")
RE_ACTIVATED = re.compile(rf"^{PLAYER} activated (.+?) on (.+?)\s*$")
# lines that describe a step or an ability; the lines after them say what
# actually happened
RE_EFFECT = re.compile(
    r"^(?:Ready step|Set step|Draw step|Game started|Game over)"
    r"|^.+?'s [A-Z0-9][A-Z0-9 ,.'&-]*[A-Z0-9!?](?: |$)")   # "X's ABILITY ..."
RE_CHAL_HEAD = re.compile(rf"^{PLAYER} challenged (.+?) with (.+?)\s*$")
RE_CHAL_SUM = re.compile(
    r"dealt \d+ dmg to (.+?) \((\d+)/\d+ \[WILLPOWER\][^)]*\), took \d+ dmg"
    r"(?: \([^)]*\))*? \((\d+)/\d+ \[WILLPOWER\]")
RE_LORE_ANY = re.compile(rf"^{PLAYER} .*?\[LORE\].*?(\d+) -> (\d+)")
RE_LEAD_PLAYER = re.compile(rf"^{PLAYER}\b")

# "Opponent drew a card" becomes this in lorcana_boardstate_partial.normalize
_HIDDEN_DRAW = "??? unknown-"


_NAME_OK = [None]   # set by parse(): name -> bool, for names with commas


def _split_names(s, strip_paren=True):
    """'A, B and C' -> ['A', 'B', 'C']. Some card names contain commas
    ("Malicious, Mean, and Scary"): with a card list, pieces are joined back
    together until they make a known name."""
    s = s.strip().rstrip(".")
    if strip_paren:
        s = re.sub(r"\s*\(.*\)\s*$", "", s)
    parts = [p.strip() for p in re.split(r",\s*|\s+and\s+", s) if p.strip()]
    ok = _NAME_OK[0]
    if ok is None:
        return parts
    seps = re.findall(r",\s*|\s+and\s+", s)
    out, i = [], 0
    while i < len(parts):
        best = None
        acc = parts[i]
        for j in range(i, len(parts)):
            if j > i:
                acc = acc + seps[j - 1] + parts[j]
            if ok(acc):
                best = (j, acc)
        if best is None:
            out.append(parts[i])
            i += 1
        else:
            out.append(best[1])
            i = best[0] + 1
    return out


def is_partial(lines):
    """In-progress logs have 'Turn N' headers and You/Opponent subjects."""
    for ln in lines[:200]:
        t = ln.strip()
        if re.match(r"^--- Turn \d+ ---", t) or t.startswith("Player 1"):
            return False
        if re.match(r"^Turn \d+\b", t) or t.startswith(("You ", "Your ", "Opponent")):
            return True
    return False


RE_GRANTED_DRAW = re.compile(r"^(.+'s .+ \(Granted\)) draws (a card|\d+ cards)")


def name_granted_draws(lines):
    """Add the missing draw after "X's ABILITY (Granted) draws a card": for an
    ability another card gave, the client logs no "drew" line. The draw may
    come after more lines of the same ability ("... gains 1 Lore")."""
    out, who = [], None
    for i, ln in enumerate(lines):
        m = re.match(rf"^{PLAYER}'s turn begins", ln)
        who = m.group(1) if m else who
        out.append(ln)
        m = RE_GRANTED_DRAW.match(ln)
        if not m or not who:
            continue
        j = i + 1
        while j < len(lines) and lines[j].startswith(m.group(1)):
            j += 1
        if j >= len(lines) or not re.match(rf"^{PLAYER} drew ", lines[j]):
            out.append(f"{who} drew {m.group(2)}")
    return out


def normalize_partial(lines):
    """In-progress log -> finished grammar. lorcana_boardstate_partial does
    most of it; the lines it leaves with "You"/"Opponent" (starting hand,
    mulligans, ink drops, ...) are renamed here: you are Player 1."""
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    import lorcana_boardstate_partial as partial
    out = []
    for ln in partial.normalize(lines):
        ln = re.sub(r"^Your ", "Player 1's ", ln)
        ln = re.sub(r"^You ", "Player 1 ", ln)
        ln = re.sub(r"^Opponent's ", "Player 2's ", ln)
        ln = re.sub(r"^Opponent ", "Player 2 ", ln)
        # "X returned to your hand", "A card was put into your inkwell"
        ln = re.sub(r"\b(returned to|put into) your (hand|deck|inkwell)\b",
                    r"\1 Player 1's \2", ln)
        ln = re.sub(r"\b(returned to|put into) (?:the )?[Oo]pponent's (hand|deck|inkwell)\b",
                    r"\1 Player 2's \2", ln)
        # lore from locations at the start of a turn
        ln = re.sub(r"\bgrants (You|Opponent) (?=\+)",
                    lambda m: f"grants Player {1 if m.group(1) == 'You' else 2} ", ln)
        # the live page names its icons: "(3/6 Willpower)", "3 Strength"
        ln = re.sub(r"(?<=\d )(Lore|Strength|Willpower)\b",
                    lambda m: f"[{m.group(1).upper()}]", ln)
        out.append(ln)
    return name_granted_draws(out)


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
    m = RE_START_HAND.match(ln)
    if m:
        return ("hand", m.group(1), _split_names(m.group(2), strip_paren=False))
    m = RE_MULL_FULL.match(ln)
    if m:
        n = int(m.group(2))
        back = _split_names(m.group(3), False) if m.group(3) else None
        drew = _split_names(m.group(4), False) if m.group(4) else None
        if back is not None and len(back) != n:
            back = None
        return ("mulligan", m.group(1), back if back is not None else n, drew)
    m = RE_MULL.match(ln)
    if m:
        return ("mulligan", m.group(1), _split_names(m.group(2)), None)
    m = RE_DROPS.match(ln)
    if m:
        return ("drops", m.group(1), int(m.group(3)))
    m = RE_INK_HIDDEN.match(ln)
    if m:
        return ("ink_hidden", m.group(1))
    m = RE_PUT_HAND.match(ln)
    if m:
        return ("tohand", m.group(1), (m.group(2) or "").strip())
    m = RE_RETURNED.match(ln)
    if m:
        return ("returned", m.group(1).strip(), m.group(2))
    m = RE_ACTIVATED.match(ln)
    if m:
        return ("activate", m.group(1), m.group(3).strip(), m.group(2).strip())
    m = RE_DROPS_PAID.match(ln)
    if m:
        return ("drops", m.group(1), int(m.group(2)))
    m = RE_TODECK.match(ln)
    if m:
        return ("todeck", m.group(1).strip(), m.group(2))
    m = RE_FROM_DISCARD.match(ln)
    if m:
        return ("from_discard", m.group(1).strip())
    m = RE_MOVED_DMG.match(ln)
    if m:
        return ("move_damage", m.group(2).strip(), m.group(3).strip(), int(m.group(1)))
    m = RE_REVEAL_HAND.match(ln)
    if m:
        return ("reveal_hand", m.group(1), m.group(2).strip())
    m = RE_GAINS.search(ln)
    if m:
        return ("lore_gain", int(m.group(1)), int(m.group(2)))
    if RE_EFFECT.match(ln):
        return ("effect", ln)
    m = RE_MOVE.match(ln)
    if m and m.group(2) != "a character to a location" and " - " in m.group(2):
        return ("move", m.group(1), m.group(2).strip(), m.group(3).strip())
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
        names = _split_names(m.group(3), False) if m.group(3) else []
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
        return ("tohand", m.group(1), "")
    m = RE_BOOST.match(ln)
    if m:
        return ("boost", m.group(1), m.group(2).strip(),
                int(m.group(3)) if m.group(3) else None)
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


def parse(text_or_lines, name_ok=None):
    """Log text (or its lines) -> (events, partial?). events are
    (event, lineno, line) triples; lineno counts lines of the normalized log.
    name_ok(name) -> bool lets card names that contain commas be read whole."""
    _NAME_OK[0] = name_ok
    lines = (text_or_lines.splitlines() if isinstance(text_or_lines, str)
             else list(text_or_lines))
    partial = is_partial(lines)
    if partial:
        lines = normalize_partial(lines)
    out = []
    try:
        for i, ln in enumerate(lines, 1):
            ev = parse_line(ln)
            if ev is not None:
                out.append((ev, i, ln.strip()))
    finally:
        _NAME_OK[0] = None
    # Some clients log a challenge twice: a bare "challenged X with Y" line,
    # then the same line with "| ... dealt ..." details. Keep one.
    kept = []
    for k, item in enumerate(out):
        ev = item[0]
        if ev[0] == "challenge" and ev[4] is None and k + 1 < len(out):
            nxt = out[k + 1][0]
            if nxt[0] == "challenge" and nxt[1:4] == ev[1:4]:
                continue
        kept.append(item)
    return kept, partial
