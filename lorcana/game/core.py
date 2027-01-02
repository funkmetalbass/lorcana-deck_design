"""The core of Game: state, board queries, turn flow, zones, damage, costs.

Part of the Game class, which lorcana/engine.py assembles from GameCore,
ActionsMixin and ApplyMixin. Methods moved verbatim from engine.py.
"""
import random

from .. import abilities, coconut, schema
from ..checkmode import CheckFailure, ENABLED as _CHECK
from ..state import _BoardDict, _BoardVersion, _ItemsDict, PlayerState

LORE_TO_WIN = 20


class GameCore:
    """The game state and everything that changes it directly: setup and
    cloning, board queries, turn flow, zones, damage, banishing and costs."""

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
        self.first = 0           # the seat that took turn 1 (a position rebuilt
                                 # from a log can have another; see UNDERDOG)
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
        g = type(self).__new__(type(self))   # a Game
        g.rng = random.Random(self.rng.random())
        g.players = [p.clone() for p in self.players]
        g.n = self.n; g.alive = list(self.alive); g.eliminated = list(self.eliminated)
        g.coconuts = self.coconuts; g.lore_to_win = self.lore_to_win
        g.active = self.active; g.turn = self.turn; g.first = self.first
        g.winner = self.winner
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

    def check_lore_win(self):
        """A player may already have enough lore once an opposing "needs more
        lore to win" character (Megara - Double Agent, Donald Duck - Flustered
        Sorcerer) has left play."""
        if self.winner is not None \
                or not schema._on(self, "opponents_need_lore"):
            return
        for q in self.seat_order(self.active):
            if self.players[q].lore >= self.lore_to_win \
                    + schema.extra_lore_needed(self, q):
                self.winner = q
                return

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
        # VIGILANT). challenge=True: `ch` is being challenged (no caller
        # passes it today; challenge damage goes through _challenge_damage).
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

    def leave_play(self, obj, zone):
        """Move a character, item or location from play to its owner's hand,
        inkwell or deck. Every card under it goes to the same zone (CR
        5.1.1.7 and 8.10.7). Banishing has its own methods.

        zone: "hand"; "inkwell" (facedown and exerted, one at a time);
        "top" (the permanent's own card ends on top) or "bottom" of the deck;
        "deck" (the caller shuffles)."""
        if obj.uid in self.chars:
            del self.chars[obj.uid]
        elif obj.uid in self.locs:
            del self.locs[obj.uid]
            for ch in self.chars.values():
                if ch.location == obj.uid:
                    ch.location = None
        elif obj in self.items[obj.owner]:
            self.items[obj.owner].remove(obj)
        cards = [obj.card] + list(obj.under) + list(getattr(obj, "boosted", ()))
        pl = self.players[obj.owner]
        if zone == "hand":
            pl.hand.extend(cards)
        elif zone == "top":
            pl.deck.extend(reversed(cards))      # top of deck == end
        elif zone == "bottom":
            for c in cards:
                pl.deck.insert(0, c)
        elif zone == "deck":
            pl.deck.extend(cards)
        elif zone == "inkwell":
            for c in cards:
                pl.ink_cards.append(c)
                pl.ink_total += 1                # exerted -> not ink_ready
                self.card_inked(obj.owner)
        else:
            raise ValueError(zone)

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



def _sch3_any_discard_play(g, p):
    return schema.allows_discard_play(g, p)
