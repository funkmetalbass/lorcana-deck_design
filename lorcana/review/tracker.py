"""Events -> snapshots of every zone at the start and end of each of your turns.

Unlike lorcana_boardstate.py, which counts cards, this follows each card by
name and each copy in play separately (damage, exerted, the turn it was
played, the cards under it).

Hands are lists of Slot objects. A slot is a card in hand whose name may not
be known yet: the opening hand and face-down draws start unnamed. When a card
leaves a hand (inked, played, sung, discarded) and no named slot matches, the
oldest unnamed slot takes its name. Snapshots hold the same Slot objects, so a
name learned on turn 9 also fills in the turn-3 snapshot: after the whole log
is read, your hand at every turn is known except cards you never revealed.
"""
from collections import Counter


class Slot:
    __slots__ = ("name", "born")

    def __init__(self, name=None, born=0):
        self.name = name
        self.born = born

    def __repr__(self):
        return self.name or "?"


class Copy:
    """One permanent in play."""
    __slots__ = ("name", "damage", "exerted", "turn_played", "under", "kind")

    def __init__(self, name, turn_played, kind="Character"):
        self.name = name
        self.damage = 0
        self.exerted = False
        self.turn_played = turn_played
        self.under = []
        self.kind = kind

    def clone(self):
        c = Copy(self.name, self.turn_played, self.kind)
        c.damage, c.exerted, c.under = self.damage, self.exerted, list(self.under)
        return c

    def __repr__(self):
        s = self.name
        if self.damage:
            s += f" [{self.damage} dmg]"
        if self.exerted:
            s += " (exerted)"
        return s


class Side:
    def __init__(self, label):
        self.label = label
        self.lore = 0
        self.hand = [Slot(None, 0) for _ in range(7)]
        self.chars = []
        self.items = []
        self.locs = []
        self.discard = []
        self.ink = []          # names (None when inked face down)
        self.spent = 0         # ink spent this turn
        self.inked_this_turn = False
        self.played_this_turn = 0

    def permanents(self):
        return self.chars + self.items + self.locs

    def snapshot(self):
        s = Side.__new__(Side)
        s.label, s.lore = self.label, self.lore
        s.hand = list(self.hand)                    # same Slot objects
        s.chars = [c.clone() for c in self.chars]
        s.items = [c.clone() for c in self.items]
        s.locs = [c.clone() for c in self.locs]
        s.discard = list(self.discard)
        s.ink = list(self.ink)
        s.spent = self.spent
        s.inked_this_turn = self.inked_this_turn
        s.played_this_turn = self.played_this_turn
        return s

    def hand_names(self):
        return [sl.name for sl in self.hand]

    def known_out_of_deck(self):
        """Names of this side's cards that are known not to be in the deck."""
        out = Counter(n for n in self.hand_names() if n)
        for c in self.permanents():
            out[c.name] += 1
            out.update(c.under)
        out.update(self.discard)
        out.update(n for n in self.ink if n)
        return out


class Snapshot:
    """Both sides at one moment. `when` is 'start' (after your draw, before
    your first action) or 'end' (after your last action, before you pass)."""

    def __init__(self, turn, when, me, opp, me_label, opp_label, lineno):
        self.turn, self.when = turn, when
        self.me, self.opp = me, opp
        self.me_label, self.opp_label = me_label, opp_label
        self.lineno = lineno


class MyTurn:
    def __init__(self, turn):
        self.turn = turn
        self.start = None
        self.end = None
        self.now = None        # in-progress log: the position where it stops
        self.lines = []        # your log lines this turn (what you did)


class Tracker:
    def __init__(self, me_label, card_type):
        """card_type(name) -> 'Character' / 'Action' / 'Item' / 'Location'
        (or None if the card is unknown)."""
        self.me_label = me_label
        self.card_type = card_type
        self.sides = {}
        self.turn = 0
        self.active = None
        self.started = False       # first turn header seen
        self.warnings = []
        self.my_turns = []
        self._cur = None           # MyTurn being recorded
        self._pending_start = False
        self.unparsed = []

    # -- helpers --------------------------------------------------------
    def side(self, label):
        if label not in self.sides:
            self.sides[label] = Side(label)
        return self.sides[label]

    def other(self, label):
        for k in self.sides:
            if k != label:
                return self.sides[k]
        return self.side("Player 2" if label == "Player 1" else "Player 1")

    def warn(self, lineno, msg):
        self.warnings.append(f"line {lineno}: {msg}")

    def _leave_hand(self, side, name, lineno):
        """Take `name` out of side's hand, naming an unknown slot if needed."""
        for i, sl in enumerate(side.hand):
            if sl.name == name:
                return side.hand.pop(i)
        unknown = [i for i, sl in enumerate(side.hand) if sl.name is None]
        if unknown:
            i = min(unknown, key=lambda j: side.hand[j].born)
            sl = side.hand.pop(i)
            sl.name = name
            return sl
        if side.label == self.me_label:
            self.warn(lineno, f"{name} left your hand, but the tracked hand "
                              f"had no room for it (log line missed earlier?)")
        return None

    def _draw(self, side, names, n):
        if not self.started:
            # Before the first turn, a named draw is the opening hand (or a
            # mulligan redraw): it names unknown slots rather than adding.
            for nm in names:
                unk = [sl for sl in side.hand if sl.name is None]
                if unk:
                    unk[0].name = nm
                else:
                    side.hand.append(Slot(nm, self.turn))
            for _ in range(n - len(names)):
                if len(side.hand) < 7:
                    side.hand.append(Slot(None, self.turn))
            return
        for nm in names:
            side.hand.append(Slot(nm, self.turn))
        for _ in range(n - len(names)):
            side.hand.append(Slot(None, self.turn))

    def _find(self, side, name, prefer_ready=None, prefer_dry=False):
        cands = [c for c in side.chars if c.name == name]
        if not cands:
            low = name.lower()
            cands = [c for c in side.chars if c.name.lower() == low]
        if not cands:
            return None
        if prefer_ready is not None:
            pr = [c for c in cands if c.exerted != prefer_ready]
            cands = pr or cands
        if prefer_dry:
            pd = [c for c in cands if c.turn_played < self.turn]
            cands = pd or cands
        return cands[0]

    def _find_any(self, name, prefer_label=None):
        """(side, copy, zone) of a permanent named `name`, trying
        prefer_label's side first."""
        order = list(self.sides.values())
        if prefer_label is not None:
            order.sort(key=lambda s: s.label != prefer_label)
        for s in order:
            for zone in (s.chars, s.items, s.locs):
                for c in zone:
                    if c.name == name or c.name.lower() == name.lower():
                        return s, c, zone
        return None, None, None

    def _snap(self, when, lineno):
        me = self.side(self.me_label).snapshot()
        opp = self.other(self.me_label).snapshot()
        return Snapshot(self.turn, when, me, opp, self.me_label, opp.label, lineno)

    def _close_my_turn(self, lineno):
        if self._cur is None:
            return
        if self._pending_start:
            self._cur.start = self._snap("start", lineno)
            self._pending_start = False
        self._cur.end = self._snap("end", lineno)
        self.my_turns.append(self._cur)
        self._cur = None

    # -- main -----------------------------------------------------------
    ACTION_KINDS = {"ink", "play", "shift", "sing", "quest", "challenge",
                    "boost", "pass", "other"}

    def feed(self, ev, lineno, text):
        kind = ev[0]
        if kind == "turn":
            self._close_my_turn(lineno)
            self.turn = ev[1]
            self.started = True
            return
        if kind == "begin":
            self._close_my_turn(lineno)
            self.active = ev[1]
            s = self.side(ev[1])
            self.other(ev[1])
            for c in s.permanents():
                c.exerted = False
            s.spent = 0
            s.inked_this_turn = False
            s.played_this_turn = 0
            if ev[1] == self.me_label:
                self._cur = MyTurn(self.turn)
                self._pending_start = True
            return

        actor = ev[1] if len(ev) > 1 and isinstance(ev[1], str) \
            and ev[1].startswith("Player") else None
        mine = self._cur is not None and actor == self.me_label
        if mine and self._pending_start and kind in self.ACTION_KINDS:
            self._cur.start = self._snap("start", lineno)
            self._pending_start = False
        if self._cur is not None and kind not in ("turn", "begin"):
            self._cur.lines.append(text)

        if kind == "pass":
            if actor == self.me_label:
                self._close_my_turn(lineno)
            return
        if kind == "mulligan":
            s = self.side(ev[1])
            body = ev[2]
            if isinstance(body, int):
                gone = [sl for sl in s.hand if sl.name is None][:body]
                for sl in gone:
                    s.hand.remove(sl)
                s.hand.extend(Slot(None, 0) for _ in gone)
            else:
                for nm in body:
                    self._leave_hand(s, nm, lineno)
                    s.hand.append(Slot(None, 0))
            return
        if kind == "draw":
            self._draw(self.side(ev[1]), ev[2], len(ev[2]))
            return
        if kind == "draw_hidden":
            self._draw(self.side(ev[1]), [], ev[2])
            return
        if kind == "tohand":
            self._draw(self.side(ev[1]), [], 1)
            return
        if kind == "ink":
            s = self.side(ev[1])
            name = ev[2]
            self._leave_hand(s, name, lineno)
            s.ink.append(name)
            s.inked_this_turn = True
            return
        if kind == "play":
            s = self.side(ev[1])
            _, _, name, cost = ev
            self._leave_hand(s, name, lineno)
            s.spent += cost
            s.played_this_turn += 1
            ct = self.card_type(name)
            if ct is None:
                self.warn(lineno, f"unknown card '{name}'")
            if ct == "Action":
                s.discard.append(name)
            elif ct == "Item":
                s.items.append(Copy(name, self.turn, "Item"))
            elif ct == "Location":
                s.locs.append(Copy(name, self.turn, "Location"))
            else:
                s.chars.append(Copy(name, self.turn))
            return
        if kind == "shift":
            s = self.side(ev[1])
            _, _, top, base, cost = ev
            self._leave_hand(s, top, lineno)
            if cost:
                s.spent += cost
            s.played_this_turn += 1
            b = self._find(s, base)
            new = Copy(top, self.turn)
            if b is not None:
                s.chars.remove(b)
                new.damage, new.exerted = b.damage, b.exerted
                new.turn_played = b.turn_played      # shifted chars stay dry
                new.under = b.under + [b.name]
            else:
                self.warn(lineno, f"shift base '{base}' not found in play")
            s.chars.append(new)
            return
        if kind == "sing":
            s = self.side(ev[1])
            _, _, song, singers = ev
            self._leave_hand(s, song, lineno)
            s.discard.append(song)
            s.played_this_turn += 1
            for nm in singers:
                c = self._find(s, nm, prefer_ready=True)
                if c is not None:
                    c.exerted = True
            return
        if kind == "quest":
            s = self.side(ev[1])
            _, _, name, lore = ev
            c = self._find(s, name, prefer_ready=True, prefer_dry=True)
            if c is not None:
                c.exerted = True
            else:
                self.warn(lineno, f"quester '{name}' not found in play")
            s.lore = lore
            return
        if kind == "challenge":
            s = self.side(ev[1])
            o = self.other(ev[1])
            _, _, att, dfn, ddmg, admg = ev
            a = self._find(s, att, prefer_ready=True, prefer_dry=True)
            if a is not None:
                a.exerted = True
                if admg is not None:
                    a.damage = admg
            d = self._find(o, dfn, prefer_ready=False)
            if d is not None and ddmg is not None:
                d.damage = ddmg
            elif d is None:
                _, loc, _ = self._find_any(dfn, o.label)
                if loc is not None and ddmg is not None:
                    loc.damage = ddmg
            return
        if kind == "discard":
            s = self.side(ev[1])
            self._leave_hand(s, ev[2], lineno)
            s.discard.append(ev[2])
            return
        if kind == "banished":
            name = ev[1]
            # prefer a copy whose damage has reached its willpower; else the
            # player who isn't acting (most banishes hit the defender)
            prefer = None
            for s in self.sides.values():
                if any(c.name == name for c in s.permanents()):
                    prefer = prefer or s.label
            nonact = self.other(self.active).label if self.active else None
            if nonact and any(c.name == name for c in self.side(nonact).permanents()):
                prefer = nonact
            s, c, zone = self._find_any(name, prefer)
            if c is None:
                self.warn(lineno, f"banished '{name}' not found in play")
                return
            zone.remove(c)
            s.discard.extend(c.under)
            s.discard.append(c.name)
            return
        if kind == "damage":
            name, n = ev[1], ev[2]
            nonact = self.other(self.active).label if self.active else None
            s, c, _ = self._find_any(name, nonact)
            if c is not None:
                c.damage += n
            return
        if kind == "lore":
            self.side(ev[1]).lore = ev[2]
            return
        if kind == "won":
            self.side(ev[1]).lore = ev[2]
            return
        if kind == "other":
            self.unparsed.append((lineno, text))
            return

    def finish(self, lineno=0):
        """Close a turn still open at the end of the log (an in-progress log
        stops mid-turn: its last turn gets a start snapshot only)."""
        if self._cur is not None:
            if self._pending_start:
                self._cur.start = self._snap("start", lineno)
                self._pending_start = False
            else:
                self._cur.now = self._snap("end", lineno)
            self.my_turns.append(self._cur)
            self._cur = None
        return self.my_turns


def name_hand(snapshot, names):
    """Fill the unrevealed slots of your hand in `snapshot` with `names`
    (the cards you know you hold; ones already known are skipped)."""
    want = Counter(names)
    want -= Counter(n for n in snapshot.me.hand_names() if n)
    slots = [sl for sl in snapshot.me.hand if sl.name is None]
    fill = [n for n, k in want.items() for _ in range(k)]
    for sl, n in zip(slots, fill):
        # copy: the Slot is shared with other snapshots
        i = snapshot.me.hand.index(sl)
        snapshot.me.hand[i] = Slot(n, sl.born)
    return len(fill) - len(slots)


def guess_me(events, deck_names):
    """The player label whose played/inked cards best match your decklist."""
    deck = {n.lower() for n in deck_names}
    score = Counter()
    for ev, _, _ in events:
        if ev[0] in ("ink", "play", "shift", "sing", "discard", "draw"):
            names = ev[2] if ev[0] == "draw" else [ev[2]]
            for n in names:
                score[ev[1]] += 1 if n.lower() in deck else -1
    if not score:
        return "Player 1"
    return max(sorted(score), key=lambda k: score[k])


def track(events, me_label, card_type):
    t = Tracker(me_label, card_type)
    last = 0
    for ev, lineno, text in events:
        t.feed(ev, lineno, text)
        last = lineno
    t.finish(last)
    return t
