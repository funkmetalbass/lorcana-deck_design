"""Your logged actions as engine decisions: the position just before each one,
every legal action there, and which of them you took.

A log names cards, not copies or targets, so a decision's `chosen` is the set
of legal actions that read the same in the log (either of two Mr. Incredibles,
a play with any of its targets). Positions come from position.build_worlds,
so effects that last "this turn" are missing, and a few of your actions can't
be matched (a song's discount on the next character, a granted Rush); those
decisions are counted and left out.
"""
import re

from . import logclean, logparse, tracker
from .position import DeckModel, build_worlds


def _name(g, uid):
    o = g.chars.get(uid) or g.locs.get(uid)
    if o is None:
        o = next((it for q in range(g.n) for it in g.items[q] if it.uid == uid), None)
    return o.card.name if o is not None else None


def _shift(a):
    return len(a) > 2 and isinstance(a[2], tuple) \
        and any(isinstance(x, tuple) and x and "shift" in str(x[0]) for x in a[2])


def matching(g, ev, legal):
    """The legal actions that a log event could be."""
    k = ev[0]
    out = []
    for a in legal:
        t = a[0]
        if k == "pass":
            ok = t == "pass"
        elif k == "ink":
            ok = t == "ink" and a[1] == ev[2]
        elif k == "play":
            ok = t in ("play", "play_discard") and a[1] == ev[2] and not _shift(a)
        elif k == "shift":
            ok = t == "play" and a[1] == ev[2] and _shift(a)
        elif k == "sing":
            ok = t in ("sing", "sing_together") and a[1] == ev[2]
        elif k == "quest":
            ok = t == "quest" and _name(g, a[1]) == ev[2]
        elif k == "challenge":
            ok = t == "challenge" and _name(g, a[1]) == ev[2] and _name(g, a[3]) == ev[3]
        elif k == "move":
            ok = t == "move" and _name(g, a[1]) == ev[2] and _name(g, a[2]) == ev[3]
        elif k == "boost":
            ok = t == "boost" and _name(g, a[2]) == ev[2]
        elif k == "activate":
            ok = t == "activate" and any(_name(g, x) == ev[2] for x in a[2:]
                                         if isinstance(x, int))
        else:
            ok = False
        if ok:
            out.append(a)
    return out


# a line that shows you a new card, or changes your hand or ink: what comes
# after it may depend on it
RE_NEWS = re.compile(r"\bdrew\b|draws? |looks at|reveal|into hand|to hand\b|"
                     r"'s hand\b|reordered|milled|ink drop|discard")


def ink_free_order(events, i, news, uses_ink):
    """The other event that could have come i-th in this turn with the same
    result, when that is only a matter of when you inked; else None.
    events: the turn's actions in order; news[k]: whether action k showed new
    cards; uses_ink(ev): whether its card looks at your inkwell (Randall Boggs).
    Whether the other event was legal yet is for the caller to check."""
    def neutral(k):
        return events[k][0] != "pass" and not news[k] and not uses_ink(events[k])
    if events[i][0] == "ink":
        # you inked, then did X: X first would have been the same
        j = i + 1
        return events[j] if j < len(events) and events[j][0] != "ink" and neutral(j) else None
    # you did X (and maybe more), then inked: inking first would have been
    j = i
    while j < len(events) and events[j][0] != "ink":
        if not neutral(j):
            return None
        j += 1
    return events[j] if j < len(events) else None


class Decision:
    """One real choice of yours. worlds: the position with hidden cards
    sampled K times; legal / chosen: actions of worlds[0] (your hand and the
    board are the same in every world unless a card was never revealed).
    same: another event that would have led to the same position, because only
    the moment of inking differs (ink_free_order), or None. chosen leaves it
    out; matches() counts it."""
    __slots__ = ("turn", "my_turn", "event", "worlds", "legal", "chosen", "same")

    def matches(self, g, legal):
        """The legal actions of world g that count as what you did."""
        out = matching(g, self.event, legal)
        if out and self.same is not None:
            out = out + matching(g, self.same, legal)
        return out

    def __init__(self, turn, my_turn, event, worlds, legal, chosen, same=None):
        self.turn, self.my_turn, self.event = turn, my_turn, event
        self.same = same
        self.worlds, self.legal, self.chosen = worlds, legal, chosen


def decisions(text, me, db, my_deck, opp_deck, worlds=2, seed=1):
    """([Decision], [(turn, event) that matched nothing], undone moves)."""
    text, undone = logclean.clean(text, me, db)
    events, _ = logparse.parse(text, name_ok=lambda n: db.get(n) is not None)
    tracker.MOVE_COST[0] = lambda n: (db.get(n).move_cost or 0) if db.get(n) else 0
    t = tracker.track(events, me, lambda n: db.get(n).card_type if db.get(n) else None,
                      lambda n: db.get(n).text if db.get(n) else "", decisions=True)
    mine, opp = DeckModel(my_deck), DeckModel(opp_deck)
    turns = {mt.turn: k for k, mt in enumerate(t.my_turns, 1)}
    lines = text.splitlines()
    at = [snap.lineno for _, snap in t.decisions]
    news = [bool(RE_NEWS.search("\n".join(lines[a:b])))
            for a, b in zip(at, at[1:] + [at[-1] if at else 0])]

    def uses_ink(ev):
        return any(isinstance(x, str) and db.get(x) is not None
                   and "inkwell" in (db.get(x).text or "").lower() for x in ev[2:4])

    by_turn = {}
    for n, (_, snap) in enumerate(t.decisions):
        by_turn.setdefault(snap.turn, []).append(n)
    out, missed = [], []
    for n, (ev, snap) in enumerate(t.decisions):
        ws = build_worlds(snap, db, mine, opp, worlds, seed * 7919 + n)
        g = ws[0]
        legal = g.legal_actions()
        chosen = matching(g, ev, legal)
        if not chosen:
            missed.append((snap.turn, ev))
        elif len(legal) > 1:
            ix = by_turn[snap.turn]
            same = ink_free_order([t.decisions[k][0] for k in ix], ix.index(n),
                                  [news[k] for k in ix], uses_ink)
            if same is not None and not matching(g, same, legal):
                same = None
            out.append(Decision(snap.turn, turns[snap.turn], ev, ws, legal, chosen, same))
    return out, missed, undone
