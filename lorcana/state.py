"""Game state: the objects in play, the players' zones, and the board
containers that count their own changes.

Nothing here imports the rest of lorcana, so every other module (the rules in
abilities / schema / hand, and the engine) can import from it.
"""


class _BoardVersion:
    """One counter for the whole board: every change to chars, locs or items
    (or a card swapped in place, Game.set_card) adds 1 to .n. Caches of the
    board (my_chars and friends, schema.static_holders) key on it."""
    __slots__ = ("n",)

    def __init__(self):
        self.n = 0


class _BoardDict(dict):
    """dict that counts mutations so my_chars()/my_locs() can cache safely.

    chars/locs are mutated from engine.py, abilities.py and schema.py.
    Centralising invalidation here means a future call site cannot silently
    stale the cache the way an explicit bump at each known mutation would.
    Every mutation bumps the game's shared _BoardVersion.
    """
    __slots__ = ("_v",)

    def __init__(self, it=(), v=None):
        super().__init__(it)
        self._v = v if v is not None else _BoardVersion()

    def __setitem__(self, k, v):
        self._v.n += 1
        super().__setitem__(k, v)

    def __delitem__(self, k):
        self._v.n += 1
        super().__delitem__(k)

    def pop(self, *a):
        self._v.n += 1
        return super().pop(*a)

    def popitem(self):
        self._v.n += 1
        return super().popitem()

    def clear(self):
        self._v.n += 1
        super().clear()

    def update(self, *a, **k):
        self._v.n += 1
        super().update(*a, **k)

    def setdefault(self, *a):
        self._v.n += 1
        return super().setdefault(*a)


class _ItemsDict(dict):
    """player -> that player's items, counting every change.

    Like _BoardDict for chars/locs: any change to what items are in play
    (a list mutated, or a player's list replaced) bumps the game's shared
    _BoardVersion, so caches of the board can key on one number.
    """
    __slots__ = ("_v",)

    def __init__(self, it=(), v=None):
        super().__init__(it)
        self._v = v if v is not None else _BoardVersion()
        for q, v in list(super().items()):
            super().__setitem__(q, _ItemList(v, self))

    def __setitem__(self, q, v):
        self._v.n += 1
        if not (isinstance(v, _ItemList) and v._owner is self):
            v = _ItemList(v, self)
        super().__setitem__(q, v)

    def __delitem__(self, q):
        self._v.n += 1
        super().__delitem__(q)

    def pop(self, *a):
        self._v.n += 1
        return super().pop(*a)

    def clear(self):
        self._v.n += 1
        super().clear()

    def update(self, *a, **k):
        for q, v in dict(*a, **k).items():
            self[q] = v

    def setdefault(self, q, v=None):
        if q not in self:
            self[q] = [] if v is None else v
        return super().__getitem__(q)


class _ItemList(list):
    """One player's items; every change bumps the owning _ItemsDict's board
    version."""
    __slots__ = ("_owner",)

    def __init__(self, it=(), owner=None):
        super().__init__(it)
        self._owner = owner

    def _bump(self):
        if self._owner is not None:
            self._owner._v.n += 1

    def append(self, x):
        self._bump()
        super().append(x)

    def extend(self, it):
        self._bump()
        super().extend(it)

    def insert(self, i, x):
        self._bump()
        super().insert(i, x)

    def remove(self, x):
        self._bump()
        super().remove(x)

    def pop(self, *a):
        self._bump()
        return super().pop(*a)

    def clear(self):
        self._bump()
        super().clear()

    def sort(self, *a, **k):
        self._bump()
        super().sort(*a, **k)

    def reverse(self):
        self._bump()
        super().reverse()

    def __setitem__(self, i, v):
        self._bump()
        super().__setitem__(i, v)

    def __delitem__(self, i):
        self._bump()
        super().__delitem__(i)

    def __iadd__(self, it):
        self._bump()
        return super().__iadd__(it)

    def __imul__(self, n):
        self._bump()
        return super().__imul__(n)


class CharInPlay:
    __slots__ = ("uid", "card", "owner", "damage", "exerted", "turn_played",
                 "location", "under", "boosted")

    def __init__(self, uid, card, owner, turn_played, exerted=False):
        self.uid = uid
        self.card = card
        self.owner = owner
        self.damage = 0
        self.exerted = exerted
        self.turn_played = turn_played   # global turn counter when played (for drying ink)
        self.location = None             # uid of LocationInPlay or None
        self.under = []                  # cards shifted on top of (go to same zone on leave)
        self.boosted = []                # Boost: facedown cards put under this character

    def clone(self):
        c = CharInPlay(self.uid, self.card, self.owner, self.turn_played, self.exerted)
        c.damage = self.damage
        c.location = self.location
        c.under = list(self.under)
        c.boosted = list(self.boosted)
        return c


class ItemInPlay:
    __slots__ = ("uid", "card", "owner", "exerted", "turn_played", "under")

    def __init__(self, uid, card, owner, turn_played):
        self.uid = uid
        self.card = card
        self.owner = owner
        self.exerted = False
        self.turn_played = turn_played
        self.under = []               # faceup character cards (The Black Cauldron)

    def clone(self):
        i = ItemInPlay(self.uid, self.card, self.owner, self.turn_played)
        i.exerted = self.exerted
        i.under = list(self.under)
        return i


class LocInPlay:
    __slots__ = ("uid", "card", "owner", "damage", "under", "had_exerted_here")

    def __init__(self, uid, card, owner):
        self.uid = uid
        self.card = card
        self.owner = owner
        self.damage = 0
        self.under = []               # Boost: facedown cards under this location
        self.had_exerted_here = False  # set when banished (The Frozen Vine)

    def clone(self):
        l = LocInPlay(self.uid, self.card, self.owner)
        l.damage = self.damage
        l.under = list(self.under)
        l.had_exerted_here = self.had_exerted_here
        return l


class DiscardPile(list):
    """A player's discard. Records when any card LEAVES it, for "if a card
    left a player's discard this turn" (Anna - Soothing Sister). Every way
    code takes a card out of the list goes through one of these methods."""
    __slots__ = ("owner_state",)

    def __init__(self, cards=(), owner_state=None):
        super().__init__(cards)
        self.owner_state = owner_state

    def _left(self):
        if self.owner_state is not None:
            self.owner_state.discard_left = True

    def remove(self, x):
        super().remove(x); self._left()

    def pop(self, *a):
        v = super().pop(*a); self._left(); return v

    def clear(self):
        if self:
            self._left()
        super().clear()

    def __delitem__(self, k):
        super().__delitem__(k); self._left()


class PlayerState:
    """Per-player zones and resources.

    Ink comes from two places (Hyperia City, CR 1.13 / 4.3.2.4):
      ink_well   -- ready (unexerted) cards in the inkwell; refreshed each turn
      ink_drops  -- one-use counters that persist across turns until removed
    ``ink_ready`` is the total available to pay with (well + drops), so every
    existing ``ink_ready >= cost`` check and ``ink_ready -= cost`` payment
    keeps working. Spending takes ready inkwell cards first and only removes
    drops for the shortfall: unspent inkwell ink is lost at end of turn while
    drops carry over, so this order is never worse.
    """
    __slots__ = ("deck", "hand", "_discard", "discard_left", "ink_total",
                 "ink_well", "ink_drops", "ink_cards", "lore")

    def __init__(self):
        self.deck = []        # list of Card, top of deck = end
        self.hand = []
        self.discard_left = False   # a card left this discard this turn
        self.discard = []
        self.ink_total = 0    # cards in inkwell (ready + exerted)
        self.ink_well = 0     # ready cards in inkwell
        self.ink_drops = 0    # ink drop counters
        self.ink_cards = []   # identities of inked cards (facedown; approximation: tracked)
        self.lore = 0

    @property
    def discard(self):
        return self._discard

    @discard.setter
    def discard(self, cards):
        self._discard = DiscardPile(cards, self)

    @property
    def ink_ready(self):
        return self.ink_well + self.ink_drops

    @ink_ready.setter
    def ink_ready(self, value):
        delta = value - (self.ink_well + self.ink_drops)
        if delta >= 0:
            self.ink_well += delta
            return
        spend = -delta
        from_well = min(self.ink_well, spend)
        self.ink_well -= from_well
        self.ink_drops -= spend - from_well
        if self.ink_drops < 0:          # defensive: never go negative
            self.ink_drops = 0

    def clone(self):
        p = PlayerState()
        p.deck = list(self.deck); p.hand = list(self.hand); p.discard = list(self.discard)
        p.ink_total = self.ink_total; p.ink_well = self.ink_well
        p.ink_drops = self.ink_drops
        p.ink_cards = list(self.ink_cards); p.lore = self.lore
        p.discard_left = self.discard_left
        return p

