"""Lorcana rules engine.

Turn structure: Ready -> Set (locations gain lore, start-of-turn triggers) ->
Draw (first player skips on turn 1) -> Main (actions until pass) -> end-of-turn
triggers. Win at 20 lore; a player forced to draw from an empty deck loses.

Multiplayer (2+ players, e.g. Format Coconut): ``Game(d0, d1, d2, d3, ...)``.
Turns pass to the left (seat p -> p+1), skipping players who have left. With
3+ players the deck-out rule is CR 1.8.1.2 (a player who ENDS their turn with
an empty deck loses) and a player who loses leaves the game (CR 9.2.3): all
their cards and triggered effects go; generated effects with a stated duration
run out on schedule. The last player remaining wins. 2-player games keep the
original rules and code paths exactly (see ``Game.opp_chars`` etc.).
"""
import random

from .checkmode import ENABLED as _CHECK, CheckFailure
from .memo import frozen

LORE_TO_WIN = 20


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


class Game:
    def __init__(self, *decks, seed=None, log=None, coconuts=None,
                 lore_to_win=None):
        if len(decks) < 2:
            raise ValueError("a game needs at least 2 decks")
        self.rng = random.Random(seed)
        self.n = len(decks)
        self.players = [PlayerState() for _ in decks]
        for pl, d in zip(self.players, decks):
            pl.deck = list(d)
        # Which Sets 1-8 hooks can matter in this game (legacy.py gates its
        # hot-path hooks on it); shared by every clone of the game.
        self._lg_active = schema.active_keys(
            {c.name for d in decks for c in d})
        self.alive = [True] * self.n
        self.eliminated = []     # seats in the order they left the game
        # Format Coconut: one Coconut dict (see coconut.py) or None per seat
        self.coconuts = list(coconuts) if coconuts is not None else None
        self.lore_to_win = lore_to_win if lore_to_win is not None else LORE_TO_WIN
        self.active = 0
        self.turn = 0            # global half-turn counter, +1 each player turn
        self.winner = None       # 0, 1, or None
        self.uid_seq = 0
        self._board_v = _BoardVersion()   # bumped by any board change
        self.chars = _BoardDict(v=self._board_v)   # uid -> CharInPlay
        self.locs = _BoardDict(v=self._board_v)    # uid -> LocInPlay
        self._own_cache = None
        self._static_cache = None   # schema.static_holders(): permanents with statics
        self._memo = None           # per-decision memo while frozen (lorcana/memo.py)
        self.items = _ItemsDict(((q, []) for q in range(self.n)),
                                v=self._board_v)   # player -> ItemInPlay list
        # dicts: kind,target,amount,until(player) / 'eot'. Usually empty, so
        # hot scans are written `any(... for e in g.effects) if g.effects else
        # False`, which skips building a generator (speedup S3a).
        self.effects = []
        self.turn_flags = set()  # cleared at start of every turn
        self.cards_played = [0] * self.n   # cards played this turn, per player
        self.action_ctx = None       # (player, card) while an action resolves
        self.challenge_ctx = None    # (attacker_uid, defender_uid) mid-challenge
        self._in_challenge_damage = False
        self.use_counts = {}         # n-times-per-turn ability usage
        self._in_discard_trigger = False
        self.singers = []            # uids of characters singing right now
        self.attachments = {}        # item uid -> location uid
        self.banish_strength = {}    # char uid -> Strength it had in play
        self._in_chosen_trigger = False
        self._in_action_watcher = False
        self.turn_discards = {q: 0 for q in range(self.n)}   # cards -> discard this turn (Milo)
        self.discounts = []      # dicts: owner, amount, filt, static(bool)
        self.declines = frozenset()  # optional ("you may") ids declined by the action being applied
        self.action_choices = {}     # other trailing choices of that action (siphon)
        self.log = log           # list to append log lines, or None
        self._src_stack = []     # players whose schema abilities are resolving

    # ---------- infrastructure ----------
    def clone(self):
        g = Game.__new__(Game)
        g.rng = random.Random(self.rng.random())
        g.players = [p.clone() for p in self.players]
        g.n = self.n; g.alive = list(self.alive); g.eliminated = list(self.eliminated)
        g.coconuts = self.coconuts; g.lore_to_win = self.lore_to_win
        g.active = self.active; g.turn = self.turn; g.winner = self.winner
        g.uid_seq = self.uid_seq
        g._board_v = _BoardVersion()
        g.chars = _BoardDict(((u, c.clone()) for u, c in self.chars.items()),
                             v=g._board_v)
        g.locs = _BoardDict(((u, l.clone()) for u, l in self.locs.items()),
                            v=g._board_v)
        g._own_cache = None
        g._static_cache = None
        g._memo = None
        g.items = _ItemsDict(((q, [i.clone() for i in its])
                              for q, its in self.items.items()), v=g._board_v)
        g.effects = [dict(e) for e in self.effects]
        g.cards_played = list(self.cards_played)
        g.action_ctx = self.action_ctx
        g.challenge_ctx = self.challenge_ctx
        g._in_challenge_damage = self._in_challenge_damage
        g.use_counts = dict(self.use_counts)
        g._in_discard_trigger = self._in_discard_trigger
        g.singers = list(self.singers)
        g.attachments = dict(self.attachments)
        g.banish_strength = dict(self.banish_strength)
        g._in_chosen_trigger = self._in_chosen_trigger
        g._in_action_watcher = self._in_action_watcher
        g.turn_flags = set(self.turn_flags)
        g.turn_draws = getattr(self, "turn_draws", 0)
        g.turn_discards = dict(self.turn_discards)
        g.discounts = [dict(d) for d in self.discounts]
        g.declines = self.declines
        g.action_choices = dict(self.action_choices)
        g.log = None
        g._src_stack = []
        g._lg_active = self._lg_active
        return g

    def emit(self, msg):
        if self.log is not None:
            self.log.append(f"  {msg}")

    def count(self, label, p):
        """Ability-trigger telemetry. Only the top-level analysis game carries
        a .trig Counter (set by analyze.py); MCTS clones don't, so search
        rollouts never pollute the counts."""
        t = getattr(self, "trig", None)
        if t is not None:
            t[(p, label)] += 1

    def next_uid(self):
        self.uid_seq += 1
        return self.uid_seq

    def set_card(self, obj, card):
        """Swap the card of a character, location or item in play (Shift onto
        it, a Temporary Shift reverting). Always use this rather than
        assigning obj.card: it bumps the board version, so caches keyed on the
        board (the static-ability holders) see the change."""
        obj.card = card
        self._board_v.n += 1

    def _own(self):
        """Per-owner char/loc lists, rebuilt only when the board changes.

        These were millions of list rebuilds per game. Returned lists are
        SHARED and must not be mutated by callers; a board change builds fresh
        lists, so a reference taken before a banish still sees the pre-banish
        snapshot, matching the old copy-every-time semantics.
        """
        bv = self._board_v.n
        c = self._own_cache
        if c is not None and c[0] == bv:
            if _CHECK:
                self._check_own(c)
            return c
        cs = [[] for _ in range(self.n)]
        ls = [[] for _ in range(self.n)]
        for ch in self.chars.values():
            cs[ch.owner].append(ch)
        for lo in self.locs.values():
            ls[lo.owner].append(lo)
        c = (bv, cs, ls, {})
        self._own_cache = c
        return c

    def _check_own(self, c):
        """Check mode: the cached per-owner lists match the board."""
        if self.chars._v is not self._board_v or self.locs._v is not self._board_v \
                or self.items._v is not self._board_v:
            raise CheckFailure("chars/locs/items was replaced by a container "
                               "that doesn't share the game's board version")
        for q in range(self.n):
            if [x.uid for x in c[1][q]] != [x.uid for x in self.chars.values() if x.owner == q] \
                    or [x.uid for x in c[2][q]] != [x.uid for x in self.locs.values() if x.owner == q]:
                raise CheckFailure("my_chars/my_locs cache is stale: the board "
                                   "changed without a version bump")

    def my_chars(self, p):
        c = self._own_cache
        if c is None or c[0] != self._board_v.n or _CHECK:
            c = self._own()
        return c[1][p]

    def my_locs(self, p):
        c = self._own_cache
        if c is None or c[0] != self._board_v.n or _CHECK:
            c = self._own()
        return c[2][p]

    # ---------- multiplayer helpers ----------
    # With 2 players each of these returns exactly what the old "1 - p" code
    # did (often the very same list object), so 2-player games are unchanged.
    def opponents(self, p):
        """Living opponents of p, in turn order starting after p."""
        if self.n == 2:
            return [1 - p]
        n = self.n
        return [q for q in ((p + i) % n for i in range(1, n)) if self.alive[q]]

    def seat_order(self, p):
        """p, then each living opponent in turn order (replaces (p, 1 - p))."""
        return [p] + self.opponents(p)

    def opp_chars(self, p):
        """Every opposing character (all living opponents)."""
        c = self._own_cache
        if c is None or c[0] != self._board_v.n or _CHECK:
            c = self._own()
        if self.n == 2:
            return c[1][1 - p]
        cache = c[3]
        key = ("c", p)
        if key not in cache:
            cache[key] = [c for q in self.opponents(p) for c in self.my_chars(q)]
        return cache[key]

    def opp_locs(self, p):
        c = self._own_cache
        if c is None or c[0] != self._board_v.n or _CHECK:
            c = self._own()
        if self.n == 2:
            return c[2][1 - p]
        cache = c[3]
        key = ("l", p)
        if key not in cache:
            cache[key] = [l for q in self.opponents(p) for l in self.my_locs(q)]
        return cache[key]

    def opp_items(self, p):
        """Every opposing item. Read-only: a new list with 3+ players."""
        if self.n == 2:
            return self.items[1 - p]
        return [i for q in self.opponents(p) for i in self.items[q]]

    def all_items(self):
        return [i for q in range(self.n) for i in self.items[q]]

    def target_opponent(self, p):
        """The single opponent an effect aimed at "an opponent" / "chosen
        opponent" / "that player" hits.

        SIMPLIFICATION (multiplayer only): the engine doesn't yet expose the
        choice of opponent as a decision. It aims at the leader -- the
        opponent with the most lore, ties going to the next player in turn
        order. With 2 players this is simply the opponent.
        """
        if self.n == 2:
            return 1 - p
        opps = self.opponents(p)
        if not opps:
            return None
        return max(opps, key=lambda q: (self.players[q].lore, -opps.index(q)))

    def max_opp(self, p, attr):
        """Largest value of a PlayerState attribute among p's opponents
        (for "if an opponent has more lore/ink than you" checks)."""
        get = (lambda pl: len(pl.hand)) if attr == "hand_size" \
            else (lambda pl: getattr(pl, attr))
        if self.n == 2:
            return get(self.players[1 - p])
        return max((get(self.players[q]) for q in self.opponents(p)), default=0)

    def next_player(self, p):
        """Seat to the left of p that is still in the game. Effects lasting
        "until the start of q's next turn" end as play passes a seat q that
        has left the game (CR 9.2.3, Pete - Games Referee example)."""
        if self.n == 2:
            return 1 - p
        q = p
        for _ in range(self.n):
            q = (q + 1) % self.n
            if self.alive[q]:
                return q
            self.effects = [e for e in self.effects if e.get("until") != q]
        return p

    def eliminate(self, p, why=""):
        """Player p leaves the game (CR 9.2.3). With 2 players the other
        player simply wins (original behaviour)."""
        if not self.alive[p] or self.winner is not None:
            return
        if self.n == 2:
            self.winner = 1 - p
            return
        self.emit(f"Player {p} leaves the game ({why})")
        self.alive[p] = False
        self.eliminated.append(p)
        # every card p owns leaves; nothing goes to a discard pile
        for uid in [u for u, c in self.chars.items() if c.owner == p]:
            del self.chars[uid]
        for uid in [u for u, l in self.locs.items() if l.owner == p]:
            del self.locs[uid]
            for ch in self.chars.values():
                if ch.location == uid:
                    ch.location = None
        gone = {i.uid for i in self.items[p]}
        self.items[p] = []
        self.attachments = {k: v for k, v in self.attachments.items()
                            if k not in gone and v in self.locs}
        pl = self.players[p]
        pl.hand = []; pl.deck = []; pl.discard = []
        pl.ink_cards = []; pl.ink_total = pl.ink_well = pl.ink_drops = 0
        # effects that only made sense while p's cards were around; effects
        # with a stated duration ("until"/"eot") are left to expire
        self.effects = [e for e in self.effects
                        if not (e.get("owner") == p and "until" not in e)]
        self.discounts = [d for d in self.discounts if d.get("owner") != p]
        left = [q for q in range(self.n) if self.alive[q]]
        if len(left) == 1:
            self.winner = left[0]
            self.emit(f"Player {left[0]} is the last player remaining and wins")

    # ---------- derived stats (delegated to abilities) ----------
    # eff_willpower, eff_lore, eff_resist, has_evasive, can_challenge_evasive,
    # has_rush and has_bodyguard are the abilities functions themselves, bound
    # as methods at the bottom of this module.
    def eff_strength(self, ch):
        return max(0, abilities.strength(self, ch))

    def loc_lore(self, loc):
        return abilities.location_lore(self, loc)

    def eff_loc_willpower(self, loc):
        return abilities.location_willpower(self, loc)

    def is_dry(self, ch):
        return ch.turn_played < self.turn

    def _no_sing(self, ch):
        """Can't exert to sing songs (Mamá Imelda's Blessing)."""
        if (any(e["kind"] == "no_sing" and e["target"] == ch.uid
               for e in self.effects) if self.effects else False):
            return True
        # printed "This character can't exert to sing songs" (Dopey)
        return schema.static_self_keyword(self, ch, "cant_sing") \
            or schema.others_cant_sing(self, ch) \
            or schema.global_no_sing(self, ch)     # Gantu, Pete - Space Pirate

    def _no_solo_sing(self, ch):
        """Can't sing songs without Sing Together (Meilin Lee - Lead
        Vocalist BAND LOYALTY)."""
        return schema.static_self_keyword(self, ch, "no_solo_sing")

    # ---------- setup ----------
    def start(self, mulligan_fn=None):
        for i, p in enumerate(self.players):
            self.rng.shuffle(p.deck)
            for _ in range(7):
                p.hand.append(p.deck.pop())
        if mulligan_fn:
            for i, p in enumerate(self.players):
                to_bottom = mulligan_fn(self, i)
                for card in to_bottom:
                    p.hand.remove(card)
                    p.deck.insert(0, card)
                for _ in range(len(to_bottom)):
                    p.hand.append(p.deck.pop())
                self.rng.shuffle(p.deck)
        self.turn = 0
        self.begin_turn(first=True)

    # ---------- turn flow ----------
    def begin_turn(self, first=False):
        self.turn += 1
        p = self.active
        self.turn_flags = set()
        self.turn_draws = 0
        for _pl in self.players:
            _pl.discard_left = False
        self.use_counts = {}
        self.cards_played = [0] * self.n
        self.turn_discards = {q: 0 for q in range(self.n)}
        # Ready step
        # Readies inkwell cards only; ink drops are counters and persist.
        self.players[p].ink_well = self.players[p].ink_total
        # "At the start of your turn" triggers, after ink is available so an
        # effect with a cost can actually pay it.
        schema.dispatch_turn_start(self, p)
        # Marshmallow ICY BLAST: "can't ready more than 1 of their
        # characters" -- they ready their best one(s), the rest stay exerted
        _limit = [e for e in self.effects
                  if e["kind"] == "ready_limit" and e.get("victim") == p]
        _allowed = None
        if _limit:
            self.effects = [e for e in self.effects if e not in _limit]
            n = min(e["amount"] for e in _limit)
            ex = sorted([c for c in self.my_chars(p) if c.exerted],
                        key=lambda c: (self.eff_lore(c), self.eff_strength(c)),
                        reverse=True)
            _allowed = {c.uid for c in ex[:n]}
        _readied = []
        for ch in self.my_chars(p):
            if _allowed is not None and ch.exerted and ch.uid not in _allowed:
                continue
            if (any(e["kind"] == "no_ready" and e["target"] == ch.uid
                   for e in self.effects) if self.effects else False):
                self.effects = [e for e in self.effects
                                if not (e["kind"] == "no_ready" and e["target"] == ch.uid)]
                continue
            # Standing restrictions are re-evaluated each turn and are never
            # consumed (Demona - Betrayer of the Clan STONE BY DAY).
            if schema.static_no_ready(self, ch) \
                    or schema.blocked_ready(self, ch):
                continue
            if ch.exerted:
                _readied.append(ch)
            ch.exerted = False
        for it in self.items[p]:
            if schema.blocks_item_ready(self, it, p):
                continue
            it.exerted = False
        # expire "until start of [p]'s next turn" effects
        self.effects = [e for e in self.effects if e.get("until") != p]
        self.emit(f"-- Turn {self.turn}: Player {p} readies --")
        schema.dispatch_readied(self, _readied)   # Christopher Robin
        schema.start_of_turn_from_discard(self, p)  # Lilo - Escape Artist
        # Set step: start-of-turn triggers, then location lore
        abilities.start_of_turn(self, p)
        if self.winner is not None:
            return
        for loc in list(self.my_locs(p)):
            gained = self.loc_lore(loc)
            if gained:
                self.gain_lore(p, gained, f"{loc.card.name} (location)")
                if self.winner is not None:
                    return
        # Draw step
        if not first and not schema.skip_draw(self, p):   # Arthur - DS
            self.draw(p, 1, forced=True)

    def end_turn(self):
        p = self.active
        abilities.end_of_turn(self, p)
        # "At the end of your turn, banish them" (Mystical Inkcaster)
        for e in [e for e in self.effects if e["kind"] == "banish_at_eot"]:
            ch = self.chars.get(e["target"])
            if ch is not None and self.winner is None:
                self.banish_char(ch, cause="effect")
        # expire this-turn effects & non-static discounts
        self.effects = [e for e in self.effects if e.get("until") != "eot"]
        self.discounts = [d for d in self.discounts if d.get("static")]
        # CR 1.8.1.2 (multiplayer): ending your turn with an empty deck loses
        if self.n > 2 and self.winner is None and not self.players[p].deck \
                and self.alive[p]:
            self.emit(f"Player {p} ends their turn with an empty deck")
            self.eliminate(p, "empty deck")
        self.active = self.next_player(p)
        if self.winner is None:
            self.begin_turn()

    # ---------- primitives ----------
    def draw(self, p, n=1, forced=False):
        pl = self.players[p]
        for _ in range(n):
            if not pl.deck:
                if forced and self.n == 2:
                    self.winner = 1 - p
                    self.emit(f"Player {p} decks out!")
                return
            pl.hand.append(pl.deck.pop())
            schema.dispatch_draw(self, p)        # Jafar - Striking Illusionist
            if p == self.active:
                # Ink Amplifier: "if it's the second card they've drawn this
                # turn" -- counted per turn for the active player
                self.turn_draws = getattr(self, "turn_draws", 0) + 1
                if self.turn_draws == 2:
                    schema.dispatch_opponent_second_draw(self, p)
        if n:
            self.emit(f"P{p} draws {n}")

    def gain_lore(self, p, n, why=""):
        if n > 0 and schema.lore_gain_blocked(self, p):   # Peter Pan - NLP
            self.emit(f"P{p} can't gain lore ({why})")
            return
        self.players[p].lore += n
        self.emit(f"P{p} +{n} lore ({why}) -> {self.players[p].lore}")
        if self.players[p].lore >= self.lore_to_win \
                + schema.extra_lore_needed(self, p) and self.winner is None:
            self.winner = p

    def exert(self, ch):
        """Exert a character by an effect. "Whenever an opposing character
        becomes exerted" watchers of the active player fire when it was
        ready and belongs to the other player (Grimorum Arcanorum)."""
        if ch.exerted:
            return
        ch.exerted = True
        if ch.owner != self.active:
            schema.dispatch_opposing_exerted(self, self.active, ch)

    def card_inked(self, p):
        """A card was just put into player p's inkwell (by inking from hand
        or any effect). Fires "whenever a card is put into your inkwell"
        watchers (Scrooge McDuck - Miserly Ebenezer, Chief Tui)."""
        schema.note_inked(self, p)
        schema.dispatch_card_inked(self, p)

    def gain_ink_drop(self, p, n=1, why=""):
        """Player p gets n ink drops (Hyperia City). Each pays 1 ink once."""
        if n <= 0:
            return
        pl = self.players[p]
        # Baymax - Amped Up SUPERCHARGE: "If you would get an ink drop, you may
        # put the top card of your deck into your inkwell facedown and exerted
        # instead." Heuristic: always, while the deck can spare it -- a
        # permanent ink beats a one-shot one.
        if any(c.card.name == "Baymax - Amped Up" for c in self.my_chars(p)):
            while n > 0 and len(pl.deck) > 5:
                pl.ink_cards.append(pl.deck.pop())
                pl.ink_total += 1
                self.card_inked(p)
                n -= 1
                self.emit(f"P{p} inks the top card instead of an ink drop (SUPERCHARGE)")
            if n <= 0:
                return
        pl.ink_drops += n
        # "got an ink drop this turn" (Baloo - Delivery Pilot)
        self.turn_flags.add(("got_drop", p))
        self.emit(f"P{p} gets {n} ink drop(s)" + (f" ({why})" if why else "")
                  + f" [{pl.ink_drops} held]")

    def deal_damage(self, ch, amount, apply_resist=True, challenge=False,
                    source_player=None, source_kind=None):
        """Deal damage from an ability or action. (Challenge damage is
        applied in _challenge_damage and never comes through here.)

        source_player/source_kind say whose ability or action dealt it, for
        "whenever one of your abilities or actions deals damage" effects (the
        Tinker Bell Coconut). When not given: the player whose schema ability
        is resolving, else the player whose action is resolving, else the
        active player; kind "action" while an action resolves, else "ability".
        """
        if schema.takes_no_damage(self, ch):
            self.emit(f"{ch.card.base_name} can't be dealt damage")
            return
        if getattr(self, "_in_challenge_damage", False) \
                and schema.takes_no_challenge_damage(self, ch):
            self.emit(f"{ch.card.base_name} takes no damage from challenges")
            return
        if amount <= 0:
            return
        # replacement / prevention effects (Lilo EXTRA LAYERS, Hercules EVER
        # VIGILANT). challenge=True marks damage dealt during a challenge.
        amount = abilities.replace_damage(self, ch, amount, challenge)
        if amount <= 0:
            return
        if apply_resist:
            amount = max(0, amount - self.eff_resist(ch))
        if amount <= 0:
            return
        ch.damage += amount
        self.turn_flags.add(("char_damaged", ch.owner))   # Marie A LITTLE TREAT
        self.emit(f"{ch.card.base_name}(P{ch.owner}) takes {amount} dmg "
                  f"({ch.damage}/{self.eff_willpower(ch)})")
        # "Whenever one of your actions deals damage to an opposing character"
        # watchers. Guarded against re-entry so a watcher that itself deals
        # damage cannot retrigger itself.
        if self.action_ctx and not self._in_action_watcher \
                and source_kind in (None, "action"):
            ap, _acard = self.action_ctx
            if ch.owner != ap and ch.damage < self.eff_willpower(ch):
                self._in_action_watcher = True
                try:
                    schema.dispatch_action_damage(self, ap, ch)
                finally:
                    self._in_action_watcher = False
        if ch.uid in self.chars and ch.damage >= self.eff_willpower(ch):
            self.banish_char(ch)
        # after the banish check, so a chain of "whenever dealt damage"
        # triggers (two Hydras) always ends
        schema.dispatch_damaged(self, ch, amount)  # Beast - Relentless
        if self.coconuts is not None and source_kind != "coconut":
            if source_player is None:
                if self._src_stack:
                    source_player = self._src_stack[-1]
                elif self.action_ctx:
                    source_player = self.action_ctx[0]
                else:
                    source_player = self.active
            if source_kind is None:
                source_kind = "action" if self.action_ctx else "ability"
            coconut.after_damage(self, ch, amount, source_player, source_kind)

    def remove_damage(self, ch, n):
        """Remove up to n damage from a character; returns how much was
        removed and fires "whenever you remove damage" watchers (Mirabel
        Madrigal - Family Guardian, The Madrigal Family)."""
        n = min(n, ch.damage)
        if n <= 0:
            return 0
        if schema.damage_locked(self):        # Vision Slab TRAPPED!
            return 0
        ch.damage -= n
        self.turn_flags.add(("healed", ch.owner))   # "if you removed damage this turn"
        self.emit(f"{ch.card.base_name} heals {n}")
        schema.dispatch_damage_removed(self, ch, n)
        return n

    def move_damage(self, src, dst, n):
        """Move up to n damage counters from character src to dst. Moving
        damage off a character counts as removing damage from it, so the
        damage-removed watchers fire for src's owner; the counters arriving
        on dst are placed, not dealt (no Resist), then dst is checked for
        banishment. Returns how many moved."""
        n = min(n, src.damage)
        if n <= 0:
            return 0
        n = self.remove_damage(src, n)
        if n <= 0:
            return 0
        dst.damage += n
        self.emit(f"moves {n} damage {src.card.base_name} -> "
                  f"{dst.card.base_name}(P{dst.owner})")
        self.check_banish(dst)
        return n

    def banish_char(self, ch, cause="damage"):
        if ch.uid not in self.chars:
            return
        if abilities.replace_banish(self, ch):
            return
        # Capture the Strength it had *in play*, before removal empties its
        # buffs and before any on-banish effect runs (Wreck-it Ralph).
        self.banish_strength[ch.uid] = self.eff_strength(ch)
        del self.chars[ch.uid]
        self.players[ch.owner].discard.append(ch.card)
        self.players[ch.owner].discard.extend(ch.under)
        self.players[ch.owner].discard.extend(ch.boosted)
        self.turn_discards[ch.owner] = self.turn_discards.get(ch.owner, 0) +             1 + len(ch.under) + len(ch.boosted)
        self.emit(f"{ch.card.name} (P{ch.owner}) banished")
        abilities.on_banish(self, ch, cause)

    def banish_loc(self, loc):
        if loc.uid not in self.locs:
            return
        del self.locs[loc.uid]
        loc.had_exerted_here = any(ch.location == loc.uid and ch.exerted
                                   for ch in self.chars.values())
        for ch in self.chars.values():
            if ch.location == loc.uid:
                ch.location = None
        self.players[loc.owner].discard.append(loc.card)
        self.players[loc.owner].discard.extend(loc.under)
        schema.dispatch_location_banished(self, loc)
        self.emit(f"{loc.card.name} (P{loc.owner}) banished")

    def banish_item(self, item):
        """Banish an item in play, firing item-banish triggers (TAKE THAT!)."""
        p = item.owner
        if item in self.items[p]:
            self.items[p].remove(item)
        self.players[p].discard.append(item.card)
        self.players[p].discard.extend(item.under)
        self.emit(f"{item.card.name} (P{p}) banished")
        abilities.on_item_banished(self, item)

    def discard_card(self, p, card):
        """Send a card from hand to discard, tracking count (Milo) and firing
        discard triggers (Look What You've Done)."""
        self.players[p].discard.append(card)
        self.turn_discards[p] = self.turn_discards.get(p, 0) + 1
        # "if you discarded a card this turn" (Maximus) -- discards only,
        # unlike turn_discards, which also counts banished cards
        self.turn_flags.add(("discarded", p))
        abilities.on_discard(self, p, card)

    def damage_loc(self, loc, dmg):
        if dmg <= 0:
            return
        dmg = max(0, dmg - self.eff_loc_resist(loc))
        if dmg <= 0:
            return
        loc.damage += dmg
        self.emit(f"{loc.card.base_name} takes {dmg}")
        if loc.damage >= self.eff_loc_willpower(loc):
            self.banish_loc(loc)

    def eff_loc_resist(self, loc):
        return abilities.location_resist(self, loc)

    def check_banish(self, ch):
        if ch.uid in self.chars and ch.damage >= self.eff_willpower(ch):
            self.banish_char(ch)

    # ---------- cost computation ----------
    def play_cost(self, p, card):
        if schema.alt_cost_available(self, p, card) is not None:
            return 0
        cost = card.cost + schema.cost_increase(self, p, card)
        cost -= abilities.static_discount(self, p, card)
        for d in self.discounts:
            if d["owner"] == p and not d.get("static") and abilities.discount_applies(d, card):
                cost -= d["amount"]
        return max(0, cost)

    def shift_price(self, p, card, pd):
        """Shift cost for this play, after target-aware discounts: Belle -
        Always Reading (1 less to shift onto her) and "the next character
        you shift this turn" discounts (Mrs. Incredible - Created by the
        Vine)."""
        base_obj = self.chars.get(pd.get("shift")) if "shift" in pd else None
        if pd.get("cond_shift"):
            cost = schema.conditional_shift(self, p, card) or 0
        else:
            cost = abilities.shift_cost(card) or 0
        cost -= schema.shift_onto_discount(self, base_obj)
        cost -= sum(d["amount"] for d in self.discounts
                    if d["owner"] == p and d.get("filt") == "shift")
        cost -= schema.shift_discount(self, p, card)
        return max(0, cost)

    def consume_discounts(self, p, card):
        remaining = []
        for d in self.discounts:
            if d["owner"] == p and not d.get("static") and abilities.discount_applies(d, card):
                continue  # consumed
            remaining.append(d)
        self.discounts = remaining

    def pay_ink(self, p, n):
        assert self.players[p].ink_ready >= n
        before = self.players[p].ink_drops
        self.players[p].ink_ready -= n
        removed = before - self.players[p].ink_drops
        if removed > 0:
            self._drops_removed(p, removed)

    def remove_ink_drops(self, p, n):
        """Remove n ink drops as (part of) a payment."""
        pl = self.players[p]
        assert pl.ink_drops >= n
        pl.ink_drops -= n
        if n > 0:
            self._drops_removed(p, n)

    def _drops_removed(self, p, n):
        self.turn_flags.add(("drop_removed", p))
        schema.dispatch_drop_removed(self, p, n)

    # ---------- action generation ----------
    def legal_actions(self, may_variants=True):
        """Every legal action for the active player. Runs in a frozen
        (read-only) window so derived stats are computed once.

        may_variants=False leaves out the variants that decline a "you may"
        ability or refuse a Siphon payment (see _add_may_variants); the
        greedy policy never picks those outside its random branch."""
        with frozen(self):
            acts = self._legal_actions()
            return self._add_may_variants(acts) if may_variants else acts

    def _legal_actions(self):
        p = self.active
        pl = self.players[p]
        acts = [("pass",)]
        seen_names = set()
        # ink (once per turn)
        if "inked" not in self.turn_flags \
                or schema.can_ink_again(self, p):
            _any_inkable = schema.all_cards_inkable(self, p)
            for card in pl.hand:
                if (card.inkable or _any_inkable) \
                        and ("ink", card.name) not in seen_names:
                    acts.append(("ink", card.name))
                    seen_names.add(("ink", card.name))
            # Moana - Curious Explorer ANCESTRAL LEGACY: you may ink inkable
            # cards from your discard as well (still just one ink per turn).
            if abilities.can_ink_from_discard(self, p):
                disc_seen = set()
                for card in pl.discard:
                    if card.inkable and card.name not in disc_seen:
                        acts.append(("ink", card.name, "discard"))
                        disc_seen.add(card.name)
        # plays
        for card in pl.hand:
            if schema.blocks_opponent_play(self, p, card):
                continue
            # Remember Me: no characters sharing a name with one played from
            # the discard this way this turn.
            if card.is_character and ("remembered", p, card.base_name) \
                    in self.turn_flags:
                continue
            key = ("play", card.name)
            if key in seen_names:
                continue
            seen_names.add(key)
            if not schema.play_requirement_met(self, p, card):
                continue      # Clawhauser EVERYONE'S BUDDY
            cost = self.play_cost(p, card)
            for params in abilities.play_param_options(self, p, card):
                pd = dict(params)
                if pd.get("drop_shift"):
                    # Baymax - Amped Up: Shift by removing 2 ink drops
                    if pl.ink_drops >= 2:
                        acts.append(("play", card.name, params))
                    continue
                if pd.get("alt_shift") or pd.get("discard_shift"):
                    acts.append(("play", card.name, params))   # free
                    continue
                if "shift" in pd or "shift_item" in pd:
                    base = self.shift_price(p, card, pd)
                else:
                    base = cost
                if pl.ink_ready >= base:
                    acts.append(("play", card.name, params))
                    # "If you removed an ink drop to play this": when ready
                    # inkwell ink alone could pay, offer paying with a drop
                    # on purpose so search can weigh the upgrade.
                    if "shift" not in pd and base >= 1 and pl.ink_drops >= 1 \
                            and pl.ink_well >= base \
                            and schema.drop_bonus_card(card):
                        acts.append(("play", card.name,
                                     tuple(params) + (("use_drop", True),)))
        # Remember Me: "for the rest of this turn, you may play characters
        # from your discard" (they enter play exerted; no Shift from discard).
        if ("play_from_discard", p) in self.turn_flags \
                or _sch3_any_discard_play(self, p):
            disc_seen = set()
            for card in pl.discard:
                if not card.is_character or card.name in disc_seen:
                    continue
                disc_seen.add(card.name)
                if ("remembered", p, card.base_name) in self.turn_flags:
                    continue
                if schema.blocks_opponent_play(self, p, card):
                    continue
                # Price it as it will be paid: with the card already out of
                # the discard (an alternate cost that bottoms a discard card,
                # like Hand-in-the-Box, must not count the card itself).
                # The probe changes the state, so the memo is off meanwhile.
                _i = pl.discard.index(card)
                _was_left = pl.discard_left
                _memo, self._memo = self._memo, None
                pl.discard.pop(_i)
                try:
                    _cost = self.play_cost(p, card)
                finally:
                    pl.discard.insert(_i, card)
                    pl.discard_left = _was_left   # a probe, not a real move
                    self._memo = _memo
                if pl.ink_ready >= _cost:
                    acts.append(("play_discard", card.name))
        # sing / sing together (generic, Phase 1: Singer N counts as cost N;
        # Sing Together threshold comes from the printed keyword)
        for card in pl.hand:
            if not card.is_song:
                continue
            if schema.blocks_opponent_play(self, p, card):
                continue      # Toulouse: songs are actions
            singers = [c for c in self.my_chars(p)
                       if not c.exerted and self.is_dry(c)
                       and not self._no_sing(c) and not self._no_solo_sing(c)
                       and abilities.singer_value(self, c) >= card.cost]
            if singers and ("sing", card.name) not in seen_names:
                acts.append(("sing", card.name))
                seen_names.add(("sing", card.name))
            st_cost = card.sing_together_cost
            if st_cost is not None:
                pool = [c for c in self.my_chars(p) if not c.exerted
                        and self.is_dry(c) and not self._no_sing(c)]
                if sum(abilities.singer_value(self, c) for c in pool) >= st_cost \
                        and ("singt", card.name) not in seen_names:
                    acts.append(("sing_together", card.name))
                    seen_names.add(("singt", card.name))
        # quests. Reckless characters can't quest (generic, Phase 1). A character
        # questing at Sleepy Hollow MAY banish it for 2 lore + Evasive -> expose
        # both choices as separate actions.
        # Build the no_quest target set once instead of rescanning self.effects
        # once per character.
        no_quest = {e["target"] for e in self.effects if e["kind"] == "no_quest"}
        for ch in self.my_chars(p):
            if schema.blocks_quest_challenge(self, ch):
                continue
            if schema.blocks_quest_by_classification(self, ch):
                continue
            if not ch.exerted \
                    and (self.is_dry(ch) or schema.can_quest_wet(self, ch)) \
                    and not schema.blocks_quest_only(self, ch) \
                    and not abilities.has_reckless(self, ch) \
                    and ("no_quest", ch.uid) not in self.turn_flags \
                    and ch.uid not in no_quest \
                    and pl.ink_ready >= abilities.action_ink_surcharge(self, ch):
                loc = self.locs.get(ch.location)
                if loc and loc.card.name == "Sleepy Hollow - The Bridge":
                    acts.append(("quest", ch.uid, "sh_keep"))
                    acts.append(("quest", ch.uid, "sh_banish"))
                elif ch.card.name == "Rapunzel & Flynn Rider - Unlikely Pair":
                    # CLEVER SWAP: expose each distinct current hand card as a
                    # discard choice, plus "discard the card just drawn".
                    for nm in abilities.clever_swap_options(self, p):
                        acts.append(("quest", ch.uid, ("swap", nm)))
                else:
                    acts.append(("quest", ch.uid))
        # challenges

        reckless_must_challenge = False
        for ch in self.my_chars(p):
            if ch.exerted or (not self.is_dry(ch) and not self.has_rush(ch)):
                continue
            if abilities.cant_challenge(self, ch):
                continue
            if pl.ink_ready < abilities.action_ink_surcharge(self, ch):
                continue
            targets = self.challenge_targets(ch)
            if targets and abilities.has_reckless(self, ch):
                reckless_must_challenge = True
            for kind, uid in targets:
                acts.append(("challenge", ch.uid, kind, uid))
        # Reckless: must challenge each turn if able -> you may not end the turn
        # while a ready Reckless character has a legal challenge.
        if reckless_must_challenge:
            acts = [a for a in acts if a[0] != "pass"]
        # Adventurous (CR 8.16.3): you can't end your turn while an
        # Adventurous character is ready and able to quest.
        elif any(a[0] == "quest" and a[1] in self.chars
                 and abilities.has_adventurous(self, self.chars[a[1]])
                 for a in acts):
            acts = [a for a in acts if a[0] != "pass"]
        # Boost N: once during your turn, pay N ink to put the top card of your
        # deck facedown under this character/location. (generic, from printed text)
        for ch in self.my_chars(p):
            n = abilities.boost_cost(ch.card)
            if n is not None and pl.ink_ready >= n and pl.deck \
                    and ("boost", ch.uid) not in self.turn_flags:
                acts.append(("boost", "char", ch.uid))
        for loc in self.my_locs(p):
            n = abilities.boost_cost(loc.card)
            if n is not None and pl.ink_ready >= n and pl.deck \
                    and ("boost", loc.uid) not in self.turn_flags:
                acts.append(("boost", "loc", loc.uid))
        # activated abilities exposed as decisions (e.g. Aladdin's granted
        # ONLY THE BOLD "exert -- gain 1 lore" on Reckless characters)
        for a in abilities.activated_actions(self, p):
            acts.append(a)
        # moves (pay move cost); a character may not move to its current location.
        # Moving to Zootopia MAY trigger draw-then-discard (once/turn) -> expose
        # both choices when the trigger is still available and drawing is possible.
        for ch in self.my_chars(p):
            for loc in self.my_locs(p):
                _free = schema.location_free_move_for(self, loc, ch)
                _cost = 0 if _free else loc.card.move_cost
                if _cost:
                    _cost = max(0, _cost - schema.move_discount(self, ch)
                                - schema.location_move_discount(self, ch, loc))
                if ch.location != loc.uid and _cost is not None \
                        and pl.ink_ready >= _cost:
                    if loc.card.name == "Zootopia - Police Headquarters" \
                            and ("zoo", loc.uid) not in self.turn_flags \
                            and pl.deck:
                        acts.append(("move", ch.uid, loc.uid, "zoo_draw"))
                        acts.append(("move", ch.uid, loc.uid, "zoo_skip"))
                    else:
                        acts.append(("move", ch.uid, loc.uid))
        return acts

    def challenge_targets(self, attacker):
        if (any(e["kind"] == "no_challenge" and e["target"] == attacker.uid
               for e in self.effects) if self.effects else False):
            return []
        if schema.blocks_quest_challenge(self, attacker):
            return []
        p = attacker.owner
        # "Each turn, only one character can challenge" applies to both
        # players and is counted per turn.
        cap = schema.challenge_limit(self, p)
        if cap is not None:
            # turn_flags holds tuples of varying length, so match on shape
            used = {f[1] for f in self.turn_flags
                    if len(f) == 2 and f[0] == "challenger_uid"}
            if len(used) >= cap and attacker.uid not in used:
                return []
        char_targets = []
        for dc in self.opp_chars(p):
            if schema.cannot_be_challenged(self, dc):
                continue
            if schema.blocks_challenge(self, attacker, dc):
                continue
            if not dc.exerted and not abilities.can_challenge_ready(self, attacker, dc):
                continue
            if self.has_evasive(dc) and not self.can_challenge_evasive(attacker):
                continue
            char_targets.append(dc)
        forced = schema.must_be_chosen(self, p)
        if forced is not None and forced in char_targets:
            char_targets = [forced]
        # Bodyguard restriction (characters only). With several opponents it
        # applies per opposing player: to challenge one of that player's
        # characters you must pick one of their Bodyguards if able.
        if self.n == 2:
            bg = [c for c in char_targets if self.has_bodyguard(c)]
            if bg:
                char_targets = bg
        else:
            bg_owners = {c.owner for c in char_targets if self.has_bodyguard(c)}
            char_targets = [c for c in char_targets
                            if c.owner not in bg_owners or self.has_bodyguard(c)]
        out = [("char", c.uid) for c in char_targets]
        for loc in self.opp_locs(p):
            if (any(e["kind"] == "no_challenge" and e["target"] == loc.uid for e in self.effects) if self.effects else False):
                continue
            # A location may itself gain Evasive (Game Preserve - Protected
            # Land), which restricts who can challenge it.
            if schema.static_location_keyword(self, loc, "evasive") \
                    and not self.can_challenge_evasive(attacker):
                continue
            # Club Door COOL CATS ONLY: locations can't be challenged by
            # characters with cost 2 or less
            if schema.location_protected_from(self, loc, attacker):
                continue
            if schema.location_unchallengeable(self, loc):   # The Wall
                continue
            out.append(("loc", loc.uid))
        return out

    # ---------- action application ----------
    # Trailing choice elements an action may carry; Game.apply strips them.
    #   ("decline", ids)     -- optional "you may" abilities declined
    #   ("siphon", "refuse") -- don't pay for an opposing Source of the Vine
    CHOICE_KINDS = ("decline", "siphon")

    def apply(self, action):
        if _CHECK and self._memo is not None:
            raise CheckFailure("apply() called inside a frozen (read-only) "
                               "window; see lorcana/memo.py")
        choices = {}
        while len(action) > 1 and isinstance(action[-1], tuple) and action[-1] \
                and action[-1][0] in self.CHOICE_KINDS:
            choices[action[-1][0]] = action[-1][1]
            action = action[:-1]
        if not choices:
            return self._apply(action)
        self.declines = frozenset(choices.get("decline", ()))
        self.action_choices = choices
        try:
            return self._apply(action)
        finally:
            self.declines = frozenset()
            self.action_choices = {}

    def _add_may_variants(self, acts):
        """For every action that would trigger an optional ("you may")
        schema ability, add variants that decline it, so the choice is part
        of the action space and MCTS searches it rather than a heuristic
        deciding. The undecorated action accepts everything."""
        p = self.active
        pl = self.players[p]
        extra = []

        def subsets(ids):
            ids = sorted(set(ids))
            if len(ids) <= 3:
                out = []
                for mask in range(1, 1 << len(ids)):
                    out.append(tuple(i for k, i in enumerate(ids) if mask >> k & 1))
                return out
            return [(i,) for i in ids] + [tuple(ids)]

        for a in acts:
            ids = ()
            if a[0] == "play":
                card = next((c for c in pl.hand if c.name == a[1]), None)
                if card is not None:
                    ids = schema.optional_play_ids(self, p, card)
            elif a[0] == "play_discard":
                card = next((c for c in pl.discard if c.name == a[1]), None)
                if card is not None:
                    ids = schema.optional_play_ids(self, p, card)
            elif a[0] == "quest":
                ch = self.chars.get(a[1])
                if ch is not None:
                    ids = schema.optional_quest_ids(self, ch)
            elif a[0] == "pass":
                ids = schema.optional_turn_end_ids(self, p)
            for sub in (subsets(ids) if ids else ()):
                extra.append(tuple(a) + (("decline", sub),))
        acts.extend(extra)
        # Source of the Vine SIPHON: the questing player chooses whether to
        # pay 1 Ink. The plain quest pays (when affordable); the variant
        # refuses and gives the opponent the lore.
        if pl.ink_ready >= 1 and schema.opponent_has_siphon(self, p):
            acts.extend([tuple(a) + (("siphon", "refuse"),)
                         for a in acts if a[0] == "quest"])
        return acts

    def _apply(self, action):
        p = self.active
        pl = self.players[p]
        kind = action[0]

        if kind == "pass":
            self.end_turn()
            return

        if kind == "ink":
            from_discard = len(action) > 2 and action[2] == "discard"
            if from_discard:
                # Moana ANCESTRAL LEGACY: pull the inked card from the discard.
                card = next(c for c in pl.discard if c.name == action[1])
                pl.discard.remove(card)
            else:
                card = self._hand_card(p, action[1])
                pl.hand.remove(card)
            pl.ink_cards.append(card)
            pl.ink_total += 1
            self.card_inked(p)
            # Daisy Duck - Paranormal Investigator STRANGE HAPPENINGS: while
            # she is exerted, cards enter opponents' inkwells exerted
            if not schema.opponent_forces_exerted_ink(self, p):
                pl.ink_ready += 1
            schema.note_ink(self, p)
            self.turn_flags.add("inked")
            self.emit(f"P{p} inks {card.name}" + (" (from discard)" if from_discard else "")
                      + f" ({pl.ink_ready}/{pl.ink_total})")
            return

        if kind == "play":
            card = self._hand_card(p, action[1])
            params = dict(action[2]) if len(action) > 2 and action[2] else {}
            self._play_card(p, card, params)
            return

        if kind == "play_discard":
            card = next(c for c in pl.discard if c.name == action[1])
            pl.discard.remove(card)
            # Remember Me's same-name lock; The Horned King has none
            if ("play_from_discard", p) in self.turn_flags \
                    and not _sch3_any_discard_play(self, p):
                self.turn_flags.add(("remembered", p, card.base_name))
            self.emit(f"P{p} plays {card.name} from discard")
            self._play_card(p, card, {"exerted": True})
            return

        if kind == "sing":
            card = self._hand_card(p, action[1])
            singers = [c for c in self.my_chars(p)
                       if not c.exerted and self.is_dry(c)
                       and not self._no_sing(c) and not self._no_solo_sing(c)
                       and abilities.singer_value(self, c) >= card.cost]
            singer = max(singers, key=lambda c: (-self.eff_lore(c), c.card.cost))
            singer.exerted = True
            self.emit(f"{singer.card.base_name} sings {card.name}")
            # Play the song FIRST, then resolve sing triggers (MASH-UP,
            # KARAOKE QUEEN). Resolving on_sing first let a MASH-UP-chained
            # song (e.g. Strike A Good Match) discard the still-in-hand sung
            # card, which either crashed _play_card's hand.remove or, with a
            # tolerant remove, duplicated the card into the discard.
            # record who sang, as Sing Together does ("if a character sang
            # this song" -- People Gonna Come Here)
            self.singers = [singer.uid]
            try:
                self._play_card(p, card, {}, free=True, sung=True)
            finally:
                self.singers = []
            if singer.uid in self.chars:
                abilities.on_sing(self, p, singer, card)
                schema.dispatch_sing(self, p, singer, card)
            return

        if kind == "sing_together":
            card = self._hand_card(p, action[1])
            need = card.sing_together_cost or card.cost
            pool = sorted([c for c in self.my_chars(p) if not c.exerted
                           and self.is_dry(c) and not self._no_sing(c)],
                          key=lambda c: (self.eff_lore(c), -abilities.singer_value(self, c)))
            total, chosen = 0, []
            for c in pool:
                if total >= need:
                    break
                chosen.append(c); total += abilities.singer_value(self, c)
            for c in chosen:
                c.exerted = True
            self.emit(f"Sing Together: {[c.card.base_name for c in chosen]} sing {card.name}")
            # Expose who sang so the song's own effect can act on them (I2I
            # readies them). Cleared afterwards so it never leaks.
            self.singers = [c.uid for c in chosen]
            try:
                self._play_card(p, card, {}, free=True, sung=True)
            finally:
                self.singers = []
            for c in chosen:
                if c.uid in self.chars:
                    schema.dispatch_sing(self, p, c, card, together=True)
            return

        if kind == "quest":
            ch = self.chars[action[1]]
            surcharge = abilities.action_ink_surcharge(self, ch)
            if surcharge:
                if self.players[p].ink_ready < surcharge:
                    return
                self.pay_ink(p, surcharge)
                self.emit(f"{ch.card.base_name} pays {surcharge} ink to act (LOW BATTERIES)")
            choice = action[2] if len(action) > 2 else None
            ch.exerted = True
            self.turn_flags.add(("quested", p))      # Inkcaster Skates
            self.turn_flags.add(("quested_uid", ch.uid))   # Isabela - Golden Child
            self.gain_lore(p, self.eff_lore(ch), f"{ch.card.base_name} quests")
            if self.winner is None:
                abilities.on_quest(self, ch, sh_banish=(choice == "sh_banish"),
                                   choice=choice)
            return

        if kind == "challenge":
            atk = self.chars[action[1]]
            surcharge = abilities.action_ink_surcharge(self, atk)
            if surcharge:
                if self.players[p].ink_ready < surcharge:
                    return
                self.pay_ink(p, surcharge)
                self.emit(f"{atk.card.base_name} pays {surcharge} ink to act (LOW BATTERIES)")
            self.turn_flags.add(("challenged", p))
            # distinct tag: the existing one records the player, this records
            # which character challenged, for "only one character can
            # challenge each turn"
            self.turn_flags.add(("challenger_uid", atk.uid))
            self._challenge(atk, action[2], action[3])
            return

        if kind == "boost":
            what, uid = action[1], action[2]
            obj = self.chars[uid] if what == "char" else self.locs[uid]
            n = abilities.boost_cost(obj.card)
            self.pay_ink(p, n)
            card = pl.deck.pop()
            if what == "char":
                obj.boosted.append(card)
            else:
                obj.under.append(card)
            self.turn_flags.add(("boost", uid))
            self.emit(f"P{p} boosts {obj.card.base_name} "
                      f"({len(obj.boosted) if what=='char' else len(obj.under)} under)")
            abilities.on_boost(self, p, obj)
            return

        if kind == "activate":
            abilities.apply_activated(self, p, action)
            return

        if kind == "move":
            ch = self.chars[action[1]]
            loc = self.locs[action[2]]
            choice = action[3] if len(action) > 3 else None
            if not schema.location_free_move_for(self, loc, ch):
                _d = schema.move_discount(self, ch)
                if _d:
                    schema.note_move_discount_used(self, ch)
                _d += schema.location_move_discount(self, ch, loc)
                self.pay_ink(p, max(0, loc.card.move_cost - _d))
            self.last_move_from = ch.location
            ch.location = loc.uid
            self.emit(f"{ch.card.base_name} moves to {loc.card.base_name}")
            abilities.on_move(self, ch, loc, zoo_draw=(choice != "zoo_skip"))
            return

        raise ValueError(f"unknown action {action}")

    def _challenge(self, attacker, kind, uid):
        attacker.exerted = True
        _d = self.chars.get(uid) if kind == "char" else None
        # "whenever this character challenges a damaged character" watchers
        # run after the challenge and read this snapshot
        self.last_challenge = (attacker.uid, uid,
                               _d is not None and _d.damage > 0)
        if _d is not None:
            schema.pre_challenge(self, attacker, _d)   # Tiana - RO
        # "While being challenged" statics (Enchantress TRUE FORM) read this.
        self.challenge_ctx = (attacker.uid, uid)
        try:
            return self._challenge_inner(attacker, kind, uid)
        finally:
            self.challenge_ctx = None

    def _challenge_inner(self, attacker, kind, uid):
        self._in_challenge_damage = True
        try:
            return self._challenge_damage(attacker, kind, uid)
        finally:
            self._in_challenge_damage = False

    def _challenge_damage(self, attacker, kind, uid):
        # Dale SPIKE SUIT: your characters deal challenge damage with their
        # Willpower instead of their Strength (abilities.challenge_damage).
        atk = abilities.challenge_damage(self, attacker) \
            + abilities.challenger_bonus(self, attacker)
        if kind == "loc":
            loc = self.locs.get(uid)
            if loc is None:
                return
            atk += schema.loc_challenge_bonus(self, attacker)
            self.emit(f"{attacker.card.base_name} challenges {loc.card.base_name} for {atk}")
            dmg = max(0, atk - abilities.location_resist(self, loc))
            loc.damage += dmg
            if loc.damage >= self.eff_loc_willpower(loc):
                self.banish_loc(loc)
                schema.dispatch_location_challenged_banished(self, loc)
            return
        defender = self.chars.get(uid)
        if defender is None:
            return
        self.emit(f"{attacker.card.base_name}({atk}) challenges "
                  f"{defender.card.base_name}({abilities.challenge_damage(self, defender)})")
        # KID-TASTROPHE!: no damage is dealt in that challenge
        if abilities.kid_tastrophe(self, attacker, defender):
            self.emit(f"KID-TASTROPHE! banishes {defender.card.base_name}")
            self.banish_char(defender, cause="challenge")
            return
        # Scrooge ON THE MOVE: challenged -> return to hand, no damage dealt.
        if abilities.defender_returns_when_challenged(self, attacker, defender):
            return
        dmg_to_def = abilities.replace_damage(self, defender, atk, True)
        dmg_to_def = max(0, dmg_to_def - self.eff_resist(defender))
        dmg_to_atk = abilities.replace_damage(self, attacker,
                                              abilities.challenge_damage(self, defender), True)
        dmg_to_atk = max(0, dmg_to_atk - self.eff_resist(attacker))
        # Beast DYNAMIC MANEUVER / Rafiki ANCIENT SKILLS: the attacker takes
        # no damage from this challenge.
        if abilities.attacker_takes_no_challenge_damage(self, attacker, defender):
            dmg_to_atk = 0
        # Schema-driven immunity (Mulan - Standing Her Ground). Applied here
        # rather than in deal_damage: challenge damage is dealt to both sides
        # simultaneously and only then resolved into banishes, so routing it
        # through deal_damage would change the outcome of trades.
        if schema.takes_no_challenge_damage(self, defender) \
                or schema.takes_no_damage(self, defender):
            dmg_to_def = 0
        if schema.takes_no_challenge_damage(self, attacker) \
                or schema.takes_no_damage(self, attacker):
            dmg_to_atk = 0
        defender.damage += dmg_to_def
        attacker.damage += dmg_to_atk
        if dmg_to_def > 0:
            schema.dispatch_damaged(self, defender, dmg_to_def)
        if dmg_to_atk > 0:
            schema.dispatch_damaged(self, attacker, dmg_to_atk)
        if dmg_to_def > 0:
            schema.dispatch_challenge_damage_dealt(self, attacker, defender,
                                                  dmg_to_def)
        def_dies = defender.damage >= self.eff_willpower(defender)
        atk_dies = attacker.damage >= self.eff_willpower(attacker)
        # EVEN THE SCORE / PUNY PIRATE! fire on the challenge outcome itself,
        # including mutual trades (unlike after_challenge_banish, which only
        # fires for a clean one-sided banish).
        abilities.on_challenge_banish(self, attacker, defender, atk_dies, def_dies)
        if def_dies:
            self.banish_char(defender, cause="challenge")
        if atk_dies:
            self.banish_char(attacker, cause="challenge")
        # CHEAP SHOT (banisher must survive and be at Nomanisan)
        if def_dies and not atk_dies:
            abilities.after_challenge_banish(self, attacker)
        elif atk_dies and not def_dies:
            abilities.after_challenge_banish(self, defender)
        abilities.on_challenge(self, attacker, defender)

    def _hand_card(self, p, name):
        for c in self.players[p].hand:
            if c.name == name:
                return c
        raise ValueError(f"{name} not in hand of P{p}")

    def _play_card(self, p, card, params, free=False, sung=False):
        pl = self.players[p]
        paid = 0
        shift_uid = params.get("shift")
        drops_before = pl.ink_drops
        if params.get("drop_shift"):
            # Baymax - Amped Up: "Shift: Remove 2 ink drops"
            free = True
            self.remove_ink_drops(p, 2)
        if params.get("alt_shift"):
            # Maleficent & Diablo FOOLS!: bottom 5 character cards from discard
            free = True
            schema.pay_alt_shift(self, p, card)
        if params.get("discard_shift"):
            # "Shift: Discard a song card" and kin
            free = True
            schema.pay_discard_shift(self, p, card)
        if not free:
            if shift_uid is not None or params.get("shift_item") is not None:
                paid = self.shift_price(p, card, params)
                # spend "next character you shift" discounts
                self.discounts = [d for d in self.discounts
                                  if not (d["owner"] == p and d.get("filt") == "shift")]
            else:
                paid = self.play_cost(p, card)
                self.consume_discounts(p, card)
                abilities.consume_static(self, p, card)
            if params.get("use_drop") and paid >= 1 and pl.ink_drops >= 1:
                self.remove_ink_drops(p, 1)
                self.pay_ink(p, paid - 1)
            else:
                self.pay_ink(p, paid)
        # "if you removed an ink drop to play this" reads this
        params["_drop_used"] = pl.ink_drops < drops_before
        if card in pl.hand:
            pl.hand.remove(card)
        _alt = schema.alt_cost_available(self, p, card)
        if _alt is not None:
            schema.pay_alt_cost(self, p, card, _alt)
        self.cards_played[p] += 1
        if card.is_action:
            # count actions this turn (Belle - Exceptional Writer: "whenever
            # you play a third action"); recorded before the watchers run
            self.turn_flags.add(("played_action_n", p, self.cards_played[p]))
        # "whenever you pay N Ink or less to play a card" (Babyhead). A free
        # play counts as paying 0.
        schema.dispatch_cheap_play(self, p, card, 0 if free else paid)
        self.emit(f"P{p} plays {card.name}" + (" (shift)" if shift_uid else "") +
                  (f" paying {paid}" if not free else " (free)"))

        obj = None
        if card.is_character:
            shifted_from = None
            if params.get("shift_item") is not None:
                # Posey - Vampire Potato: Potato Shift onto an item. The item
                # goes under the new character, which enters play normally.
                it = next((i for i in self.items[p]
                           if i.uid == params["shift_item"]), None)
                if it is not None:
                    self.items[p].remove(it)
                obj = CharInPlay(self.next_uid(), card, p, self.turn, False)
                if it is not None:
                    obj.under.append(it.card)
                    obj.under.extend(it.under)
                self.chars[obj.uid] = obj
                params["shift"] = obj.uid          # it was played via Shift
            elif shift_uid is not None and shift_uid in self.chars:
                base = self.chars[shift_uid]
                shifted_from = base.card
                # Duo Shift: the second character is also absorbed
                other_uid = params.get("duo_other")
                if other_uid is not None and other_uid in self.chars:
                    other = self.chars.pop(other_uid)
                    base.under.append(other.card)
                    base.under.extend(other.under)
                    self.players[other.owner].discard.extend(other.boosted)
                    self.emit(f"Duo Shift absorbs {other.card.base_name}")
                base.under.append(base.card)
                self.set_card(base, card)  # same character: keeps damage/exert/dry/location
                obj = base
                if params.get("temporary"):
                    # Temporary Shift: revert to the previous form at end of turn
                    self.effects.append({"kind": "temp_shift", "target": base.uid,
                                         "amount": 0, "until": "eot"})
            else:
                # "This character enters play exerted" (Priscilla -
                # Efficient Clerk) as well as the optional Bodyguard choice.
                exerted = bool(params.get("exerted")) \
                    or schema.static_enters_exerted(card) \
                    or schema.forced_enter_exerted(self, p, card)
                staff = ("staff_next", p) in self.turn_flags
                if staff:
                    self.turn_flags.discard(("staff_next", p))
                    exerted = True
                obj = CharInPlay(self.next_uid(), card, p, self.turn, exerted)
                if staff:
                    # Powhatan's Staff STEP FORWARD
                    self.effects.append({"kind": "bodyguard", "target": obj.uid,
                                         "amount": 0, "until": p})
                # Characters that arrive already damaged (Zeus - Defiant God).
                obj.damage += schema.static_enters_damage(card) \
                    + schema.opposing_enters_damage(self, p, card)
                self.chars[obj.uid] = obj
        elif card.is_location:
            obj = LocInPlay(self.next_uid(), card, p)
            self.locs[obj.uid] = obj
        elif card.is_item:
            obj = ItemInPlay(self.next_uid(), card, p, self.turn)
            if schema.static_enters_exerted(card) \
                    or schema.forced_enter_exerted(self, p, card):
                obj.exerted = True
                self.emit(f"{card.name} enters play exerted")
            self.items[p].append(obj)
        # actions resolve then discard
        abilities.on_play(self, p, card, obj, params)
        if card.is_character and obj is not None and shifted_from is not None:
            # "When you shift a character on top of this character" (Grandma
            # Wu, Ming Lee - Overprotective Parent, Meilin Lee - Superficially
            # Obedient): the ability of the card that was shifted onto.
            schema.dispatch_shifted_onto(self, p, shifted_from, obj)
        if card.is_action:
            pl.discard.append(card)
            schema.after_action(self, p, card)   # We Could Be Immortals
        # record what type was played this turn (for Pocahontas / Carl triggers).
        # Recorded AFTER on_play so a card's own play-trigger doesn't see itself.
        if card.is_character:
            self.turn_flags.add(("played_char", p))
            if obj is not None:
                self.turn_flags.add(("played_char_uid", obj.uid))
                # per-player count (Nick Wilde - Toy Drive Officer: "if you
                # played 2 or more characters this turn")
                self.turn_flags.add(("played_char_n", p, self.cards_played[p]))
                # "if you played a Hero character this turn" (Super Suit)
                for _cls in card.classifications:
                    self.turn_flags.add(("played_class", p, _cls))
                # "if you've played a character with cost 5 or more" (Ichabod)
                self.turn_flags.add(("played_char_cost", p, card.cost))
        elif card.is_location:
            self.turn_flags.add(("played_loc", p))
        # "whenever you pay N ink or less to play a card" triggers (free counts as 0)
        abilities.on_pay_to_play(self, p, card, paid if not free else 0)
        schema.dispatch_card_played(self, p, card, obj)   # Genie - WT


def _sch3_any_discard_play(g, p):
    return schema.allows_discard_play(g, p)


# Imported at the bottom, not the top: engine <-> abilities is a genuine cycle
# (abilities needs engine.LocInPlay). Binding here works because abilities.py
# has no module-level imports of its own, so it loads cleanly once engine's
# classes are defined. Previously each of the 24 call sites re-ran the import
# machinery on every call -- millions of _handle_fromlist calls per search.
from . import abilities  # noqa: E402
from . import coconut  # noqa: E402
from . import schema  # noqa: E402

# Pure delegations, bound as methods: g.eff_lore(ch) calls
# abilities.lore(g, ch) directly, one Python call instead of two. These run
# hundreds of thousands of times per search (speedup S5c).
Game.eff_willpower = abilities.willpower
Game.eff_lore = abilities.lore
Game.eff_resist = abilities.resist
Game.has_evasive = abilities.has_evasive
Game.can_challenge_evasive = abilities.can_challenge_evasive
Game.has_rush = abilities.has_rush
Game.has_bodyguard = abilities.has_bodyguard
