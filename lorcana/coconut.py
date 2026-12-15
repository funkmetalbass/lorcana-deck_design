"""Format Coconut: Coconut card data, decklist header, and deck legality.

A Coconut deck file is an ordinary decklist with a Coconut header, either
one line:

    Coconut: Tinker Bell - Giant Fairy
    4 Tinker Bell - Giant Fairy
    1 ...

or a block (the my_decks/ format):

    COCONUT:
    Tinker Bell - Giant Fairy

    COCONUT ABILITIES:
    (You can have up to 4 copies of Tinker Bell - Giant Fairy in your deck.) ...

    DECK:
    4 Tinker Bell - Giant Fairy

The Coconut itself is not a card in the deck. It is a digital-only card that
gives its player a static effect for the whole game (see engine.Game's
``coconuts`` argument and the hooks in this module).
"""
import json, os, re

_DATA = os.path.join(os.path.dirname(__file__), "coconuts.json")
_HEADER = re.compile(r"^\s*coconut\s*:\s*(.+?)\s*$", re.I)
_BLOCK = re.compile(r"^\s*coconut\s*:?\s*$", re.I)
_ABIL = re.compile(r"^\s*coconut abilities\s*:?\s*$", re.I)
_DECK = re.compile(r"^\s*deck\s*:?\s*$", re.I)
_COPIES = re.compile(r"you can have (?:up to )?(\d+) copies of (.+?) in your deck", re.I)
_cache = None


def _load():
    global _cache
    if _cache is None:
        with open(_DATA) as f:
            _cache = json.load(f)
    return _cache


def rules():
    """Format-level settings (lore_to_win, min_deck_size, max_inks, banned...)."""
    return _load()["_meta"]


def all_coconuts():
    return list(_load()["coconuts"])


def _norm(name):
    """Compare names ignoring case, hyphens and spacing
    ('Maui - Half Shark' == 'Maui - Half-Shark')."""
    return " ".join(re.sub(r"[-\u2013\u2014]", " ", name or "").lower().split())


def coconut_inks(coco):
    """A Coconut's inks (a dual-ink Coconut has two)."""
    return list(coco.get("inks") or [coco["ink"]])


def find_coconut(name_or_id):
    """Look a Coconut up by id ('tinker_bell') or card name (case, hyphens
    and spacing don't matter)."""
    key = _norm(name_or_id)
    for c in _load()["coconuts"]:
        if c["id"] == (name_or_id or "").strip().lower() or _norm(c["name"]) == key:
            return c
    return None


def is_header_line(line):
    return bool(_HEADER.match(line))


def read_coconut_block(path):
    """(name, ability_text) from a deck file's Coconut header (either format),
    or (None, None)."""
    from . import sample_decks
    if sample_decks.is_sample(path):
        return None, None
    name, text, mode = None, [], None
    with open(path) as f:
        for line in f:
            s = line.strip()
            m = _HEADER.match(s)
            if _ABIL.match(s):
                mode = "text"
            elif _BLOCK.match(s):
                mode = "name"
            elif _DECK.match(s):
                break
            elif m and mode is None:
                return m.group(1), None
            elif not s:
                continue
            elif mode == "name" and name is None:
                name = s
            elif mode == "text":
                text.append(s)
            elif mode is None and s[:1].isdigit():
                break           # card lines started: no header
    return name, (" ".join(text) or None)


def read_coconut_header(path):
    """Return the Coconut named by a deck file's header, or None."""
    return read_coconut_block(path)[0]


def coconut_for_deck(path, db):
    """The Coconut for a deck file: the coconuts.json entry when known.
    Otherwise one built from the deck file's own header (name, copy limit
    from '(You can have up to N copies of X in your deck.)', inks from the
    card data), with no effect. Returns (coconut or None, note or None)."""
    name, text = read_coconut_block(path)
    if not name:
        return None, None
    known = find_coconut(name)
    if known is not None:
        return known, None
    card = db.get(name) or next((c for c in db.cards.values()
                                 if _norm(c.name) == _norm(name)), None)
    if card is None:
        return None, f"unknown Coconut '{name}' (no card by that name)"
    limits = {card.name: 4}
    m = _COPIES.search(text or "")
    if m:
        limits = {card.name: int(m.group(1))}
    inks = sorted(card.ink_types)
    coco = {"id": re.sub(r"[^a-z0-9]+", "_", card.name.lower()).strip("_"),
            "name": card.name, "ink": inks[0], "inks": inks,
            "copy_limits": limits, "hook": None, "text_status": "deck_file",
            "text": text or ""}
    return coco, (f"{card.name} isn't in lorcana/coconuts.json; using the deck "
                  f"file's text (no effect implemented)")


def validate_coconut_deck(cards, coconut):
    """Check a parsed deck (list of Card, duplicates included) against the
    Format Coconut beta rules. Returns a list of error strings (empty = legal).

    Rules: at least 60 cards; at most 3 inks, one of which is the Coconut's
    (a dual-ink card counts toward both of its inks); 1 copy of each card by
    full name, except the Coconut's own copy limits (its named card, and
    Pawpsicle for Nick Wilde); no banned cards. Card pool: all sets.
    """
    meta = rules()
    errors = []
    if isinstance(coconut, str):
        name = coconut
        coconut = find_coconut(coconut)
        if coconut is None:
            return [f"unknown Coconut '{name}'"]
    if coconut is None:
        return ["deck has no 'Coconut:' line"]
    n = len(cards)
    if n < meta["min_deck_size"]:
        errors.append(f"deck has {n} cards; Coconut needs at least {meta['min_deck_size']}")
    inks = set().union(*(c.ink_types for c in cards)) if cards else set()
    cinks = coconut_inks(coconut)
    if not inks & set(cinks):
        errors.append(f"deck has no {' or '.join(cinks)} cards; it must include the "
                      f"Coconut's ink ({'/'.join(cinks)})")
    # a dual-ink Coconut's inks both count toward the limit
    allowed_inks = inks | set(cinks)
    if len(allowed_inks) > meta["max_inks"]:
        # Name the dual-ink cards that are the only source of some ink.
        single = set().union(*(c.ink_types for c in cards if len(c.ink_types) == 1)) \
            | set(cinks)
        culprits = sorted(c.name for c in {c.name: c for c in cards}.values()
                          if len(c.ink_types) > 1 and c.ink_types - single)
        msg = (f"deck uses {len(allowed_inks)} inks {sorted(allowed_inks)}; "
               f"the limit is {meta['max_inks']}")
        if culprits:
            msg += f" (dual-ink cards count both inks: {', '.join(culprits)})"
        errors.append(msg)
    counts = {}
    for c in cards:
        counts[c.name] = counts.get(c.name, 0) + 1
    limits = coconut.get("copy_limits", {})
    limits = {_norm(k): v for k, v in limits.items()}
    for name, k in sorted(counts.items()):
        lim = limits.get(_norm(name), meta["default_copy_limit"])
        if k > lim:
            errors.append(f"{k} copies of '{name}' (limit {lim})")
    for name in meta["banned"]:
        if name in counts:
            errors.append(f"'{name}' is banned in Coconut")
    return errors


# ---------------------------------------------------------------------------
# Effect hooks. The engine calls these; each returns quickly when the player
# has no Coconut with that hook.

def has_hook(game, p, hook):
    cs = getattr(game, "coconuts", None)
    return bool(cs) and cs[p] is not None and cs[p].get("hook") == hook


def after_damage(game, ch, dealt, source_player, source_kind):
    """Called by Game.deal_damage after `dealt` (> 0) damage lands on `ch`.

    Tinker Bell - Giant Fairy: "Whenever one of your other abilities or
    actions deals damage to an opposing character, deal 1 damage to that
    character." The bonus is its own damage instance (Resist applies again)
    and comes from the Coconut, so it never retriggers itself. Challenge
    damage is not from an ability or action.
    """
    if source_player is None or source_kind not in ("ability", "action"):
        return
    if ch.owner == source_player:
        return
    if not has_hook(game, source_player, "tinker_bell"):
        return
    if game.chars.get(ch.uid) is not ch:   # already banished
        return
    game.count("coconut:tinker_bell", source_player)
    game.emit(f"Coconut (Tinker Bell): +1 damage to {ch.card.name}")
    game.deal_damage(ch, 1, source_player=source_player, source_kind="coconut")
