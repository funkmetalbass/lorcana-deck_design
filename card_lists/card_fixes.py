"""Filter / editor stage for raw Lorcast card JSON.

Takes one set's raw card list (exactly as returned by
https://api.lorcast.com/v0/sets/<code>/cards) and returns a cleaned list in
the SAME schema, plus a log of every change. Three layers run in order:

  1. Generic normalizers   -- rules that apply to every card
                              (curly quotes, non-breaking spaces, cost
                              separators, braced ink numbers, ...)
  2. Explicit corrections  -- card-specific fixes from card_corrections.json
                              (misspellings, wrong ink, bad text, ...)
  3. Consistency + dedupe  -- ink/inks agreement, one entry per card
                              (alt-art printings dropped), validation warnings

To fix a new data problem, add an entry to card_corrections.json rather than
editing this file. See that file's "_doc" block for the format.
"""
import json
import re

INKS = {"Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"}
BASE_RARITIES = {"Common", "Uncommon", "Rare", "Super_rare", "Legendary"}
CARD_TYPES = {"Character", "Action", "Item", "Location"}
KNOWN_SYMBOLS = {"{I}", "{S}", "{L}", "{W}", "{E}", "{IW}"}

TEXT_FIELDS = ("name", "version", "text")

_CHAR_MAP = str.maketrans({
    "’": "'", "‘": "'",      # curly single quotes
    "“": '"', "”": '"',      # curly double quotes
    " ": " ",                      # non-breaking space
})


def card_key(card):
    """Engine key: 'Name - Version' or just 'Name'."""
    name, version = card.get("name") or "", card.get("version")
    return f"{name} - {version}" if version else name


def _where(card):
    return f"[set {card.get('set', {}).get('code', '?')} #{card.get('collector_number', '?')}] {card_key(card)}"


# --------------------------------------------------------------------------
# 1. Generic normalizers
# --------------------------------------------------------------------------
def _normalize_string(s, field):
    out = s.translate(_CHAR_MAP)
    out = out.replace("\r\n", "\n").replace("\r", "\n")
    if field == "text":
        # Cost separator: Lorcast mixes ' - ', ' – ' and ' — '. Printed cards
        # (and tools/parse_abilities.py) use the em dash.
        out = re.sub(r"(?<=\S) [-–] (?=\S)", " — ", out)
        # '{2} {I}' -> '2 {I}' : a braced number is never a real symbol.
        out = re.sub(r"\{(\d+)\}(?=\s*\{I\})", r"\1", out)
        out = re.sub(r"[ \t]+\n", "\n", out)          # trailing spaces on lines
        out = re.sub(r"[ \t]{2,}", " ", out)
    else:
        out = re.sub(r"\s+", " ", out)
    return out.strip()


def normalize_card(card, log):
    for field in TEXT_FIELDS:
        val = card.get(field)
        if isinstance(val, str):
            new = _normalize_string(val, field)
            if new != val:
                log.append(f"{_where(card)}: normalized {field}")
                card[field] = new
    cls = card.get("classifications")
    if isinstance(cls, list):
        card["classifications"] = [_normalize_string(c, "name") for c in cls if c]
    return card


# --------------------------------------------------------------------------
# 2. Explicit corrections (card_corrections.json)
# --------------------------------------------------------------------------
def load_corrections(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    corrections = data.get("corrections", [])
    for i, c in enumerate(corrections):
        c["_id"] = i
        if "match" not in c or not c["match"]:
            raise ValueError(f"correction #{i} has no 'match' block")
    return corrections


def _matches(card, match):
    for k, want in match.items():
        if k == "set":
            have = str(card.get("set", {}).get("code"))
            want = str(want)
        elif k == "key":
            have = card_key(card)
        else:
            have = card.get(k)
            if k == "collector_number":
                have, want = str(have), str(want)
        if have != want:
            return False
    return True


def apply_corrections(cards, corrections, log, used):
    """Apply every matching correction. Returns the surviving cards."""
    kept = []
    for card in cards:
        drop = False
        for c in corrections:
            if not _matches(card, c["match"]):
                continue
            used.add(c["_id"])
            note = f" ({c['note']})" if c.get("note") else ""
            where = _where(card)
            if c.get("drop"):
                log.append(f"{where}: DROPPED{note}")
                drop = True
                break
            for field, pairs in (c.get("replace") or {}).items():
                old = card.get(field) or ""
                new = old
                for find, repl in pairs:
                    if find not in new:
                        log.append(f"WARNING {where}: replace text {find!r} not found in {field}{note}")
                    new = new.replace(find, repl)
                if new != old:
                    card[field] = new
                    log.append(f"{where}: {field} edited{note}")
            for field, value in (c.get("set") or {}).items():
                if card.get(field) != value:
                    log.append(f"{where}: {field} {card.get(field)!r} -> {value!r}{note}")
                    card[field] = value
        if not drop:
            kept.append(card)
    return kept


# --------------------------------------------------------------------------
# 3. Consistency, dedupe, validation
# --------------------------------------------------------------------------
def fix_inks(card, log):
    ink, inks = card.get("ink"), card.get("inks")
    if not inks and ink:
        card["inks"] = [ink]
        log.append(f"{_where(card)}: inks filled from ink ({ink})")
    elif inks and len(inks) == 1 and ink != inks[0]:
        log.append(f"{_where(card)}: ink {ink!r} -> {inks[0]!r} (match inks)")
        card["ink"] = inks[0]
    elif inks and len(inks) > 1 and ink is not None and ink not in inks:
        log.append(f"WARNING {_where(card)}: ink {ink!r} not in inks {inks}")


def _collector_sort(card):
    num = str(card.get("collector_number", ""))
    digits = re.match(r"\d+", num)
    return (not num.isdigit(), int(digits.group()) if digits else 10**6, num)


def dedupe(cards, log):
    """One entry per card name (case-insensitive) within a set.

    Base-rarity printings beat alt-art (Enchanted/Epic/Iconic); among equals
    the lowest plain collector number wins. An alt-art card with no base
    printing is kept, so nothing playable is lost.
    """
    groups = {}
    for card in cards:
        groups.setdefault(card_key(card).lower(), []).append(card)
    kept = []
    for printings in groups.values():
        printings.sort(key=lambda c: (c.get("rarity") not in BASE_RARITIES, _collector_sort(c)))
        best = printings[0]
        kept.append(best)
        for other in printings[1:]:
            if other.get("rarity") in BASE_RARITIES and other.get("text") != best.get("text"):
                log.append(f"WARNING {_where(other)}: duplicate printing has different text than #{best.get('collector_number')}; kept #{best.get('collector_number')}")
            if card_key(other) != card_key(best):
                log.append(f"WARNING {_where(other)}: spelled differently from #{best.get('collector_number')} ({card_key(best)!r})")
    kept.sort(key=_collector_sort)
    return kept


def validate(card, log):
    w = _where(card)
    inks = card.get("inks") or ([card["ink"]] if card.get("ink") else [])
    if not inks:
        log.append(f"WARNING {w}: no ink")
    for i in inks:
        if i not in INKS:
            log.append(f"WARNING {w}: unknown ink {i!r}")
    types = card.get("type") or []
    if not types or types[0] not in CARD_TYPES:
        log.append(f"WARNING {w}: unexpected type {types}")
    if card.get("cost") is None:
        log.append(f"WARNING {w}: no cost")
    if types and types[0] == "Character" and (card.get("strength") is None or card.get("willpower") is None):
        log.append(f"WARNING {w}: character missing strength/willpower")
    text = card.get("text") or ""
    for sym in set(re.findall(r"\{[^}]*\}", text)):
        if sym not in KNOWN_SYMBOLS:
            log.append(f"WARNING {w}: unknown symbol {sym} in text")
    if text.count("(") != text.count(")"):
        log.append(f"WARNING {w}: unbalanced parentheses in text")


# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------
def fix_set(cards, corrections, used):
    """Clean one set. Returns (cards, log_lines)."""
    log = []
    cards = [normalize_card(dict(c), log) for c in cards]
    cards = apply_corrections(cards, corrections, log, used)
    for c in cards:
        fix_inks(c, log)
    cards = dedupe(cards, log)
    for c in cards:
        validate(c, log)
    return cards, log


def unused_corrections(corrections, used):
    return [c for c in corrections if c["_id"] not in used]
