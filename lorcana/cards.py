"""Card database loading and deck parsing."""
import json, os, re

from .keywords import parse_printed_keywords, residual_prose

# Cards missing from the master JSON get invented stats here. Currently empty:
# every card in both decks resolves against the master JSON. If a future
# decklist references a card the JSON lacks, add a stats dict here (see the
# Card fields in the class below) with "_PLACEHOLDER": True to flag it loudly.
PLACEHOLDER_CARDS = {}


class Card:
    __slots__ = ("name", "base_name", "version", "cost", "inkable", "ink_type",
                 "ink_types",
                 "card_type", "classifications", "strength", "willpower", "lore",
                 "move_cost", "text", "placeholder",
                 "keywords", "residual", "schema_abilities", "_is_song",
                 "_is_spell")

    def __init__(self, name, raw):
        self.name = name
        parts = name.split(" - ", 1)
        self.base_name = parts[0]
        self.version = parts[1] if len(parts) > 1 else ""
        self.cost = int(raw["Cost Ink"])
        self.inkable = raw.get("InkwellIcononCard", "No") == "Yes"
        _raw_ink = raw.get("InkType", "") or ""
        # A card may list multiple inks separated by ';' (e.g. "Amber;Ruby").
        # Store them as a set for correct membership/legality tests, and keep
        # the raw string for display and backward compatibility.
        self.ink_types = frozenset(i.strip() for i in _raw_ink.split(";") if i.strip())
        self.ink_type = _raw_ink
        self.card_type = raw["CardType"]              # Character / Action / Item / Location
        cls = raw.get("Classification", "") or ""
        self.classifications = set(c.strip() for c in cls.split(";") if c.strip())
        self.strength = int(raw["Strength"]) if raw.get("Strength") not in (None, "",) else None
        self.willpower = int(raw["Willpower"]) if raw.get("Willpower") not in (None, "",) else None
        self.lore = int(raw["Lore Value"]) if raw.get("Lore Value") not in (None, "",) else 0
        self.move_cost = int(raw["Move Cost"]) if raw.get("Move Cost") not in (None, "",) else None
        self.text = re.sub(r"<[^>]+>", "", raw.get("Description", "") or "")
        self.placeholder = raw.get("_PLACEHOLDER", False)
        # Precomputed: legal_actions() tests is_song for every card in hand at
        # every node of the search, and it never changes after load.
        # Reminder text is the usual marker, but some songs are printed
        # without it (I2I has only "Sing Together 9"). The Song
        # classification is authoritative.
        self._is_song = (self.card_type == "Action"
                         and ("sing this song" in self.text.lower()
                              or "Song" in self.classifications))
        # Spells (Set 15): a character whose cost is high enough can exert to
        # cast one for free. Singer doesn't count: spells aren't songs.
        self._is_spell = (self.card_type == "Action"
                          and "Spell" in self.classifications)
        # Phase 1: printed keywords parsed once at load
        desc = raw.get("Description", "") or ""
        self.keywords = parse_printed_keywords(desc)
        self.residual = residual_prose(desc)
        # Phase 2: schema abilities attached by abilities_data loader (or None)
        self.schema_abilities = None

    # -- keyword accessors ------------------------------------------------
    def kw(self, name):
        """True/False for boolean keywords; int or None for scaling ones."""
        return self.keywords.get(name)

    @property
    def shift_ink(self):        # Shift N -> N, else None
        v = self.keywords.get("Shift")
        return v if isinstance(v, int) else None

    @property
    def singer_value(self):     # value this character counts as when singing
        v = self.keywords.get("Singer")
        return max(self.cost, v) if isinstance(v, int) else self.cost

    @property
    def sing_together_cost(self):  # Sing Together N -> N, else None
        v = self.keywords.get("Sing Together")
        return v if isinstance(v, int) else None

    @property
    def is_character(self): return self.card_type == "Character"
    @property
    def is_action(self): return self.card_type == "Action"
    @property
    def is_location(self): return self.card_type == "Location"
    @property
    def is_item(self): return self.card_type == "Item"
    @property
    def is_song(self): return self._is_song
    @property
    def is_spell(self): return self._is_spell
    @property
    def is_toy(self): return "Toy" in self.classifications

    def __repr__(self):
        return f"<{self.name}>"


class CardDB:
    def __init__(self, json_path):
        with open(json_path) as f:
            raw = json.load(f)
        raw.update(PLACEHOLDER_CARDS)
        self.cards = {}
        self._lower = {}
        # Names that differ only by case are the SAME card as far as decklists
        # are concerned, but ability code keys off the exact string. Letting a
        # later duplicate overwrite _lower silently rebinds the card to a name
        # no ability matches, and the card reads as unimplemented. Keep the
        # first spelling and record the collision so it can be reported.
        self.name_collisions = {}
        for name, data in raw.items():
            try:
                c = Card(name, data)
            except (KeyError, ValueError):
                continue  # skip malformed entries
            self.cards[name] = c
            key = name.lower()
            if key in self._lower:
                self.name_collisions.setdefault(self._lower[key], []).append(name)
                continue
            self._lower[key] = name

    def get(self, name):
        key = self._lower.get(name.strip().lower())
        return self.cards[key] if key else None


def parse_decklist(path, db):
    """Returns (list_of_Card_with_duplicates, errors, warnings).

    ``path`` may also name a built-in deck: ``sample:A`` / ``sample:B``
    (see lorcana/sample_decks.py)."""
    from . import sample_decks
    if sample_decks.is_sample(path):
        lines = sample_decks.sample_text(path).splitlines()
    else:
        with open(path) as f:
            lines = f.read().splitlines()
    return _parse_lines(lines, db)


_BLOCK_HEAD = re.compile(r"^(coconut|coconut abilities)\s*:?\s*$", re.I)
_DECK_HEAD = re.compile(r"^deck\s*:?\s*$", re.I)


def _parse_lines(lines, db):
    """Card lines are '<qty> <name>'. Format Coconut headers are skipped (read
    by coconut.read_coconut_block): either one line 'Coconut: <name>', or a
    block -- a 'COCONUT' line, the name, an optional 'COCONUT ABILITIES'
    block of text -- ending at a 'DECK' line."""
    cards, errors, warnings = [], [], []
    in_block = False
    for ln, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if _BLOCK_HEAD.match(line):
            in_block = True
            continue
        if _DECK_HEAD.match(line):
            in_block = False
            continue
        if in_block:
            continue
        if line.lower().startswith("coconut:"):
            continue   # one-line Format Coconut header
        try:
            qty_s, name = line.split(" ", 1)
            qty = int(qty_s)
        except ValueError:
            errors.append(f"line {ln}: cannot parse '{line}'")
            continue
        card = db.get(name)
        if card is None:
            errors.append(f"line {ln}: card not found in DB: '{name}'")
            continue
        if card.placeholder:
            warnings.append(f"'{card.name}' uses PLACEHOLDER stats -- results unreliable until real data supplied")
        if qty > 4:
            warnings.append(f"line {ln}: {qty} copies of '{name}' exceeds the 4-copy limit")
        cards.extend([card] * qty)
    total = len(cards)
    if total != 60:
        warnings.append(f"deck has {total} cards (expected 60)")
    inks = set().union(*(c.ink_types for c in cards)) if cards else set()
    if len(inks) > 2:
        warnings.append(f"deck has {len(inks)} ink colors: {sorted(inks)}")
    return cards, errors, warnings
