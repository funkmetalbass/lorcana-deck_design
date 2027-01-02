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
import re
from collections import Counter


MOVE_COST = [None]   # set by review_game: name -> move cost
_LORE_STEP = re.compile(r"(\d+) -> (\d+)")
_MOVES_CHAR = re.compile(r"^(.+?)'s [A-Z][A-Z0-9 ,.'&!?-]* moves a character to (.+?)$")
_CHOSE = re.compile(r"^Player \d+ chose (.+?) \([A-Z]")
_MOVE_ABILITY = re.compile(r"\((?:MOVING DAY|MAGICAL TRAVEL)\)")
_ENTERS_EXERTED = re.compile(r"^Player \d+ chose: Enter Exerted \((.+)\)$")
_EXERTS_CHOSEN = re.compile(r"^Player \d+ chose (.+?) \((?:FRAGILE AS A FLOWER|CHILL OUT)\)$")
_COST_END = re.compile(r"\s[-\u2013\u2014]\s")      # "cost \u2014 effect" in rules text
_ZOOTOPIA = re.compile(r"^(Zootopia - Police Headquarters)'s NEW INFORMATION draws")
_PLAYED_FREE = re.compile(r"^(.+?)'s [A-Z][A-Z0-9 ,.'&!?-]* Played (.+) for free$")
UNKNOWN = "?"   # a face-down card whose name the log never gives


def activation_cost(text, ability):
    """(ink, exerts itself?, banishes itself?) to use `ability`, read from the
    rules text `text` of the card that has (or grants) it; None if it isn't
    there. The client logs "activated X on Y" but never what was paid."""
    for line in (text or "").splitlines():
        m = re.match(rf"\s*\[{re.escape(ability)}(?: (\d+))?\]\s*(.*)", line)
        if not m:
            continue
        printed, rest = m.groups()
        q = re.search(r'gains? (?:[^"]* and )?"(.*)', rest)      # a granted ability
        if q:
            rest = q.group(1)
        end = _COST_END.search(rest)
        if not end:
            return (0, False, False)
        cost = rest[:end.start()]
        ink = re.search(r"(\d+) Ink\b", cost)
        if ink:
            n = int(ink.group(1))
        else:       # "[I CAN TAKE IT 1] Ink - ...": the 1 slipped into the name
            n = int(printed) if printed and re.match(r"Ink\b", cost) else 0
        exert = re.search(r"(?:^|, )\s*(?:\[Exert\]|\{E\}|Exert)\s*(?=,|$|\d)", cost)
        return (n, bool(exert),
                bool(re.search(r"Banish this (?:item|character|location)", cost)))
    return None


class Slot:
    __slots__ = ("name", "born")

    def __init__(self, name=None, born=0):
        self.name = name
        self.born = born

    def __repr__(self):
        return self.name or "?"


class Copy:
    """One permanent in play."""
    __slots__ = ("name", "damage", "exerted", "turn_played", "under", "kind",
                 "cid", "at", "drew")
    _next = 0

    def __init__(self, name, turn_played, kind="Character"):
        self.name = name
        self.damage = 0
        self.exerted = False
        self.turn_played = turn_played
        self.under = []
        self.kind = kind
        Copy._next += 1
        self.cid = Copy._next   # names this copy across snapshots
        self.at = None          # cid of the location this character is at
        self.drew = 0           # the turn its once-a-turn draw was last used

    def clone(self):
        c = Copy(self.name, self.turn_played, self.kind)
        c.cid, c.at, c.drew = self.cid, self.at, self.drew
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
        self.drops = 0         # ink drop counters (one-use ink, kept across turns)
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
        s.drops = self.drops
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
            out.update(n for n in c.under if n != UNKNOWN)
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
        self.won = False       # you won during this turn
        self.lines = []        # your log lines this turn (what you did)


class Tracker:
    def __init__(self, me_label, card_type, card_text=None):
        """card_type(name) -> 'Character' / 'Action' / 'Item' / 'Location'
        (or None if the card is unknown); card_text(name) -> rules text."""
        self.me_label = me_label
        self.card_type = card_type
        self.card_text = card_text
        self.sides = {}
        self.turn = 0
        self.active = None
        self.started = False       # first turn header seen
        self.warnings = []
        self.problems = []         # (turn, what): lines that can't both be true,
                                   # e.g. ink overspent; see logclean.strip_undos
        self.decisions = []        # (event, snapshot just before it) for each
                                   # action of yours, when keep_decisions is on
        self.keep_decisions = False
        self._enters_exerted = None
        self._chosen = None        # the last card you chose for an ability
        self.my_turns = []
        self._cur = None           # MyTurn being recorded
        self._pending_start = False
        self.unparsed = []
        self._burst = []           # copies hit by the current run of damage lines
        self._from_discard = None  # an ability is about to play this from there
        self._sacrificed = None    # banished as an ability's cost just now
        self._discarded_now = []   # (side label, name) discarded this turn
        self.move_cost = MOVE_COST[0]   # name -> a location's move cost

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
        self.problem(msg)

    def problem(self, what):
        self.problems.append((self.turn, what))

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

    def _spend(self, s, cost):
        """Pay `cost`: ready ink first, then ink drops (as the engine does)."""
        ready = max(0, len(s.ink) - s.spent)
        if cost > ready + s.drops and s.label == self.me_label:
            self.problem("more ink spent than there was")
        s.spent += cost
        over = cost - ready
        if over > 0:
            s.drops = max(0, s.drops - over)

    def _boost_cost(self, name):
        text = self.card_text(name) if self.card_text else ""
        m = re.search(r"Boost (\d+)", text or "")
        return int(m.group(1)) if m else 0

    def _activate(self, s, name, ability):
        """Pay for an ability: ink, exerting, banishing itself."""
        text = self.card_text or (lambda n: "")
        granted = ability.endswith("(Granted)")
        bare = re.sub(r"\s*\(Granted\)$", "", ability)
        sources = [name]
        if granted:                # the cost is printed on the card granting it
            sources = [n for c in s.permanents() for n in [c.name] + c.under] + s.discard
        cost = next((k for n in sources if n != UNKNOWN
                     for k in [activation_cost(text(n), bare)] if k), None)
        if cost is None:
            return
        ink, exerts, banishes = cost
        if ink:
            self._spend(s, ink)
        zone = next((z for z in (s.chars, s.items, s.locs)
                     if any(c.name == name for c in z)), None)
        if zone is None:
            return
        same = [c for c in zone if c.name == name]
        c = next((c for c in same if not c.exerted), same[0])
        if exerts:
            c.exerted = True
        if banishes:
            zone.remove(c)
            s.discard.extend(n for n in c.under if n != UNKNOWN)
            s.discard.append(c.name)
            self._sacrificed = c.name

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

    DECISION_KINDS = {"ink", "play", "shift", "sing", "quest", "challenge",
                      "boost", "move", "activate", "pass"}

    def _move(self, s, c, loc_name):
        locs = [x for x in s.locs if x.name == loc_name]
        away = [x for x in locs if x.cid != c.at]
        if away:
            c.at = away[0].cid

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
            self._discarded_now = []
            if ev[1] == self.me_label:
                self._chosen = None
                self._cur = MyTurn(self.turn)
                self._pending_start = True
            return

        if kind != "damage":
            self._burst = []
        if kind in self.DECISION_KINDS:
            self._sacrificed = None
        actor = ev[1] if len(ev) > 1 and isinstance(ev[1], str) \
            and ev[1].startswith("Player") else None
        mine = self._cur is not None and actor == self.me_label
        if mine and self._pending_start and kind in self.ACTION_KINDS:
            self._cur.start = self._snap("start", lineno)
            self._pending_start = False
        if kind == "effect":
            m = _ZOOTOPIA.match(text)
            if m:
                for loc in self.side(self.active).locs if self.active else []:
                    if loc.name == m.group(1):
                        loc.drew = self.turn
            m = _PLAYED_FREE.match(text)
            if m and "from your discard" in (self.card_text(m.group(1)) or ""
                                             if self.card_text else ""):
                self._from_discard = m.group(2)
            m = _MOVES_CHAR.match(text)
            if m:                  # an ability moved a character
                s, c, _ = self._find_any(self._chosen or m.group(1), self.active)
                if c is None or c.kind != "Character":
                    s, c, _ = self._find_any(m.group(1), self.active)
                if c is not None and c.kind == "Character":
                    self._move(s, c, m.group(2))
            return
        if mine and self.keep_decisions and kind in self.DECISION_KINDS:
            self.decisions.append((ev, self._snap("mid", lineno)))
        if self._cur is not None and kind not in ("turn", "begin"):
            self._cur.lines.append(text)

        if kind == "pass":
            if actor == self.me_label:
                self._close_my_turn(lineno)
            return
        if kind == "hand":
            s = self.side(ev[1])
            s.hand = [Slot(n, 0) for n in ev[2]]
            return
        if kind == "mulligan":
            s = self.side(ev[1])
            body, drew = ev[2], ev[3]
            if isinstance(body, int):
                gone = [sl for sl in s.hand if sl.name is None][:body]
                for sl in gone:
                    s.hand.remove(sl)
                n = body
            else:
                for nm in body:
                    self._leave_hand(s, nm, lineno)
                n = len(body)
            if drew:
                s.hand.extend(Slot(nm, 0) for nm in drew)
                n -= len(drew)
            s.hand.extend(Slot(None, 0) for _ in range(max(0, n)))
            return
        if kind == "drops":
            self.side(ev[1]).drops = ev[2]
            return
        if kind == "ink_hidden":
            self.side(ev[1]).ink.append(None)
            return
        if kind == "tohand":
            # a face-down card from the deck ("put a card into hand(ABILITY)")
            self.side(ev[1]).hand.append(Slot(None, self.turn))
            return
        if kind == "returned":
            name, owner = ev[1], ev[2]
            side, c, zone = self._find_any(name, owner)
            if c is None:
                self.warn(lineno, f"returned '{name}' not found in play")
            else:
                zone.remove(c)
                # the cards under it go to the same zone (CR 5.1.1.7)
                side.hand.extend(Slot(n if n != UNKNOWN else None, self.turn)
                                 for n in c.under)
            self.side(owner).hand.append(Slot(name, self.turn))
            return
        if kind == "todeck":
            side, c, zone = self._find_any(ev[1], ev[2])
            if c is None:
                self.warn(lineno, f"to deck '{ev[1]}' not found in play")
            else:
                zone.remove(c)           # with every card under it
            return
        if kind == "from_discard":
            s = self.side(self.active)
            if ev[1] in s.discard:
                s.discard.remove(ev[1])
            s.hand.append(Slot(ev[1], self.turn))
            return
        if kind == "reveal_hand":
            self.side(ev[1]).hand.append(Slot(ev[2], self.turn))
            return
        if kind == "move_damage":
            _, a, b, n = ev
            for nm, d, pref in ((a, -n, self.active),
                                (b, n, self.other(self.active).label)):
                s, c, zone = self._find_any(nm, pref)
                if c is not None:
                    same = [x for x in zone if x.name == c.name]
                    c = max(same, key=lambda x: x.damage)
                    c.damage = max(0, c.damage + d)
            return
        if kind == "lore_gain":
            a = self.side(self.active)
            if ev[1] not in (a.lore, self.other(a.label).lore):
                self.problem("lore doesn't follow from the line before")
            s = a if a.lore == ev[1] or self.other(a.label).lore != ev[1] \
                else self.other(a.label)
            s.lore = ev[2]
            return
        if kind == "move":
            s = self.side(ev[1])
            c = self._find(s, ev[2])
            if c is not None:
                self._move(s, c, ev[3])
            cost = self.move_cost(ev[3]) if self.move_cost else 0
            if cost:
                self._spend(s, cost)
            return
        if kind == "boost":
            s = self.side(ev[1])
            _, _, name, n_under = ev
            cands = [c for c in s.chars if c.name == name]
            if n_under is not None:
                exact = [c for c in cands if len(c.under) == n_under - 1]
                cands = exact or cands
            if not cands:
                self.warn(lineno, f"boosted '{name}' not found in play")
                return
            c = cands[-1]          # when still ambiguous: the latest played
            c.under.append(UNKNOWN)
            card_cost = self._boost_cost(name)
            if card_cost:
                self._spend(s, card_cost)
            return
        if kind == "activate":
            self._activate(self.side(ev[1]), ev[2], ev[3])
            return
        if kind == "draw":
            self._draw(self.side(ev[1]), ev[2], len(ev[2]))
            return
        if kind == "draw_hidden":
            self._draw(self.side(ev[1]), [], ev[2])
            return
        if kind == "ink":
            s = self.side(ev[1])
            name = ev[2]
            in_hand = any(sl.name == name for sl in s.hand)
            if not in_hand and (s.label, name) in self._discarded_now \
                    and name in s.discard:
                # a card that goes to the inkwell when discarded
                s.discard.remove(name)
                self._discarded_now.remove((s.label, name))
            else:
                self._leave_hand(s, name, lineno)
            s.ink.append(name)
            s.inked_this_turn = True
            return
        if kind == "play":
            s = self.side(ev[1])
            _, _, name, cost = ev
            if name == self._from_discard and name in s.discard:
                s.discard.remove(name)
            else:
                self._leave_hand(s, name, lineno)
            self._from_discard = None
            self._spend(s, cost)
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
                if self._enters_exerted == name:      # Bodyguard
                    s.chars[-1].exerted = True
            self._enters_exerted = None
            return
        if kind == "shift":
            s = self.side(ev[1])
            _, _, top, base, cost = ev
            self._leave_hand(s, top, lineno)
            if cost:
                self._spend(s, cost)
            s.played_this_turn += 1
            b = self._find(s, base)
            new = Copy(top, self.turn)
            if b is not None:
                s.chars.remove(b)
                new.damage, new.exerted = b.damage, b.exerted
                new.turn_played = b.turn_played      # shifted chars stay dry
                new.under = b.under + [b.name]
                new.at = b.at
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
            m = _LORE_STEP.search(text)
            if m and int(m.group(1)) != s.lore:
                self.problem("lore doesn't follow from the line before")
            if c is not None:
                if c.exerted:
                    self.problem(f"{name} quested while exerted")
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
                if a.exerted:
                    self.problem(f"{att} challenged while exerted")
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
            self._discarded_now.append((s.label, ev[2]))
            return
        if kind == "banished":
            name = ev[1]
            if name == self._sacrificed:      # already gone: it was the cost
                self._sacrificed = None
                return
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
            same = [x for x in zone if x.name == c.name]
            c = max(same, key=lambda x: x.damage)
            zone.remove(c)
            s.discard.extend(n for n in c.under if n != UNKNOWN)
            s.discard.append(c.name)
            return
        if kind == "damage":
            name, n = ev[1], ev[2]
            nonact = self.other(self.active).label if self.active else None
            s, c, zone = self._find_any(name, nonact)
            if c is not None:
                # "1 damage counter put on Pete" twice in a row with two Petes
                # in play: one each
                fresh = [x for x in zone if x.name == c.name and x not in self._burst]
                if fresh:
                    c = fresh[0]
                c.damage += n
                self._burst.append(c)
            return
        if kind == "lore":
            self.side(ev[1]).lore = ev[2]
            return
        if kind == "won":
            self.side(ev[1]).lore = ev[2]
            if ev[1] == self.me_label and self._cur is not None:
                self._cur.won = True
                self._close_my_turn(lineno)
            return
        if kind == "other":
            m = _CHOSE.match(text.strip())
            if m and _MOVE_ABILITY.search(text):
                c = self._find(self.side(self.active), m.group(1))
                if c is not None:
                    self._chosen = c.name
            m = _ENTERS_EXERTED.match(text.strip())
            if m:
                self._enters_exerted = m.group(1)
            m = _EXERTS_CHOSEN.match(text.strip())
            if m:
                o = self.other(self.active)
                c = self._find(o, m.group(1), prefer_ready=True) \
                    or self._find(self.side(self.active), m.group(1), prefer_ready=True)
                if c is not None:
                    c.exerted = True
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


def track(events, me_label, card_type, card_text=None, decisions=False):
    t = Tracker(me_label, card_type, card_text)
    t.keep_decisions = decisions
    last = 0
    for ev, lineno, text in events:
        t.feed(ev, lineno, text)
        last = lineno
    t.finish(last)
    return t
