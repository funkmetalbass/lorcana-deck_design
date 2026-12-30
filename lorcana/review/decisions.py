"""Your logged actions as engine decisions: the position just before each one,
every legal action there, and which of them you took.

A log names cards, not copies or targets, so a decision's `chosen` is the set
of legal actions that read the same in the log (either of two Mr. Incredibles,
a play with any of its targets). Positions come from position.build_worlds,
so effects that last "this turn" are missing, and a few of your actions can't
be matched (a song's discount on the next character, a granted Rush); those
decisions are counted and left out.
"""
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


class Decision:
    """One real choice of yours. worlds: the position with hidden cards
    sampled K times; legal / chosen: actions of worlds[0] (your hand and the
    board are the same in every world unless a card was never revealed)."""
    __slots__ = ("turn", "my_turn", "event", "worlds", "legal", "chosen")

    def __init__(self, turn, my_turn, event, worlds, legal, chosen):
        self.turn, self.my_turn, self.event = turn, my_turn, event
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
    out, missed = [], []
    for n, (ev, snap) in enumerate(t.decisions):
        ws = build_worlds(snap, db, mine, opp, worlds, seed * 7919 + n)
        g = ws[0]
        legal = g.legal_actions()
        chosen = matching(g, ev, legal)
        if not chosen:
            missed.append((snap.turn, ev))
        elif len(legal) > 1:
            out.append(Decision(snap.turn, turns[snap.turn], ev, ws, legal, chosen))
    return out, missed, undone
