"""The engine's line for the position on your screen, while you play a bot.

    position()  the live log and board -> the position to search, or why not
    Adviser     runs the searches in their own processes, so the recorder
                keeps recording, and reports how far they are

Two searches with different hidden cards run side by side; the line with the
higher value is shown, and whether the other agreed (claude/game-review-tool.md:
one search alone flips on close turns).

As you play, your moves are compared with the line: steps you have made are
ticked off in any order. The advice turns "old" when you do something else,
take a move back, or draw a card it couldn't know about.
"""
import multiprocessing as mp
import queue
import random
import signal
import time
import traceback

from ..review import advisor, logparse, tracker as tracking
from ..review.position import DeckModel, build_world
from ..runner import fmt_action
from . import check, recording

ME = "Player 1"
SEARCH = {"rollout_cap": 2, "evaluator": "learned"}


class NoAdvice(Exception):
    """Why this position can't be searched, in words for the player."""


def position(frame, cards, hand):
    """(snapshot, log lines) to search for `frame`. hand: your opening hand,
    when it was seen."""
    if frame.get("mulligan"):
        raise NoAdvice("Mulligan advice isn't built yet. Ask once the game has started.")
    if frame.get("log") is None:
        raise NoAdvice("This layout doesn't show the game log. Use a wider window.")
    lines = recording.log_lines(frame, hand)
    if not lines:
        raise NoAdvice("The game hasn't started yet.")
    t = check.track(lines, cards)
    if any(" won with " in ln for ln in lines[-3:]):
        raise NoAdvice("This game is over.")
    if t._cur is None or t.active != ME:
        raise NoAdvice("Ask on your own turn.")
    snap = t._snap("start" if t._pending_start else "mid", 0)
    shown = cards.board(frame)
    if shown and len(shown.me.hand) == len(snap.me.hand):
        tracking.name_hand(snap, shown.me.hand)
    return snap, lines


# --- steps in plain words, and how the log will name them --------------------

def _name(g, uid):
    for d in (g.chars, g.locs):
        if uid in d:
            return d[uid].card.name
    return next((it.card.name for p in range(g.n) for it in g.items[p]
                 if it.uid == uid), None)


def note(g, a):
    """{"say": the action in words, "key": what the log will show}."""
    text = fmt_action(g, a)
    extra = text[text.index(" ["):].strip(" []") if " [" in text else ""
    extra = extra.replace("] [", "; ")
    kind = a[0]
    if kind == "pass":
        return {"say": "End your turn", "key": ("pass",)}
    if kind == "ink":
        return {"say": f"Ink {a[1]}", "key": ("ink", a[1])}
    if kind in ("play", "play_discard", "cast"):
        pd = dict(a[2]) if kind == "play" and len(a) > 2 and a[2] else {}
        say = f"Play {a[1]}"
        if pd.get("shift") not in (None, False):
            say = f"Shift {a[1]} onto {_name(g, pd['shift']) or 'your character'}"
            extra = ", ".join(b for b in extra.split(", ") if not b.startswith("shift onto"))
        return {"say": say + (f" ({extra})" if extra else ""), "key": ("play", a[1])}
    if kind in ("sing", "sing_together"):
        who = [n for x in a[2:] for u in (x if isinstance(x, (tuple, list)) else [x])
               if isinstance(u, int) and not isinstance(u, bool)
               for n in [_name(g, u)] if n]
        return {"say": f"Sing {a[1]}" + (f" with {' and '.join(who)}" if who else ""),
                "key": ("sing", a[1])}
    if kind == "quest":
        n = _name(g, a[1])
        return {"say": f"Quest with {n} (+{g.eff_lore(g.chars[a[1]])} lore)"
                       + (f" ({extra})" if extra else ""), "key": ("quest", n)}
    if kind == "challenge":
        att, dfn = _name(g, a[1]), _name(g, a[3])
        return {"say": f"Challenge {dfn} with {att}", "key": ("challenge", att, dfn)}
    if kind == "move":
        ch, loc = _name(g, a[1]), _name(g, a[2])
        return {"say": f"Move {ch} to {loc}" + (f" ({extra})" if extra else ""),
                "key": ("move", ch, loc)}
    if kind == "boost":
        return {"say": f"Boost {_name(g, a[2])}", "key": ("boost", _name(g, a[2]))}
    if kind == "activate":
        n = _name(g, a[2]) if len(a) > 2 and isinstance(a[2], int) else None
        return {"say": f"Use {n}'s ability" if n else "Use an ability from your discard",
                "key": ("activate", n)}
    return {"say": text, "key": (kind,)}


def my_moves(lines, cards):
    """[key] of what you did, in the form note() uses, with ("draw", name) for
    cards you drew."""
    events, _ = logparse.parse(lines, name_ok=cards.known)
    out, free = [], None
    for ev, _, text in events:
        kind = ev[0]
        if kind == "effect":
            m = tracking._PLAYED_FREE.match(text)
            free = m.group(2) if m else free
            continue
        if len(ev) < 2 or ev[1] != ME:
            continue
        if kind in ("play", "shift"):
            if ev[2] == free:          # an ability put it in play, not you
                free = None
                continue
            out.append(("play", ev[2]))
        elif kind in ("ink", "sing", "quest", "boost"):
            out.append((kind, ev[2]))
        elif kind in ("challenge", "move"):
            out.append((kind, ev[2], ev[3]))
        elif kind == "activate":
            out.append((kind, ev[2]))
        elif kind == "pass":
            out.append((kind,))
        elif kind == "draw":
            out += [("draw", n) for n in ev[2]]
        elif kind in ("draw_hidden", "tohand", "reveal_hand"):
            out.append(("draw", None))
    return out


def follow(steps, before, now):
    """(which steps are made, why the line no longer fits or None). before /
    now: my_moves() when you asked and at this moment."""
    done = [False] * len(steps)
    if now[:len(before)] != before:
        return done, "You took a move back."
    for move in now[len(before):]:
        if move[0] == "draw":
            if not all(d or s["key"][0] == "pass" for d, s in zip(done, steps)):
                return done, "You drew a card. Ask again to include it."
            continue
        i = next((i for i, s in enumerate(steps)
                  if not done[i] and tuple(s["key"]) == move), None)
        if move == ("pass",):
            return done, "Turn over."
        if i is None:
            return done, "You played something else. Ask again from here."
        done[i] = True
    return done, None


# --- the searches ------------------------------------------------------------

def _short(step):
    return {"say": step["say"], "key": list(step["key"]),
            "then": list(step.get("effects") or []), "rule": bool(step.get("rule_picked"))}


def search(job, db, tell=lambda *a: None):
    """One search: {"steps", "value"}. tell(step) is called as they are found."""
    mine, seen = DeckModel(job["mine"], job["my_seen"]), job["opp_seen"]
    # one sampled world per guess at the opponent's deck, in turn
    opps = [DeckModel(names, seen) for names in job["opps"]] or [DeckModel(None, seen)]
    worlds = [build_world(job["snap"], db, mine, opps[i % len(opps)], job["seed"] * 1000 + i)
              for i in range(job["worlds"])]
    steps, after = advisor.recommend_line(
        worlds, job["iters"], random.Random(job["seed"]), search_kw=SEARCH,
        note=note, on_step=lambda s: tell(_short(s)))
    # both searches' lines are scored with the same random numbers
    value = advisor.position_value(after, job["iters"] * 2, random.Random(7), SEARCH)
    return {"steps": [_short(s) for s in steps], "value": value}


def _work(cards_path, jobs, results):
    from ..cards import CardDB
    signal.signal(signal.SIGINT, signal.SIG_IGN)     # Ctrl+C is the helper's to handle
    db = CardDB(cards_path)
    while True:
        try:
            job = jobs.get(timeout=5)
        except queue.Empty:
            if not mp.parent_process().is_alive():   # its window was closed
                return
            continue
        where = (job["id"], job["n"])
        try:
            r = search(job, db, lambda s: results.put((*where, "step", s)))
            results.put((*where, "done", r))
        except Exception:
            results.put((*where, "error", traceback.format_exc()))


class Adviser:
    def __init__(self, cards, cards_path, searches=2, iters=2400, worlds=3):
        self.cards, self.cards_path = cards, cards_path
        self.searches, self.iters, self.worlds = searches, iters, worlds
        self.ctx = mp.get_context("spawn")      # the same on every system
        self.workers, self.results = [], None
        self.now = None                          # the question being answered
        self.count = 0
        self._start()

    def _start(self):
        self.jobs = self.ctx.Queue()
        self.results = self.ctx.Queue()
        self.workers = [self.ctx.Process(target=_work, daemon=True,
                                         args=(self.cards_path, self.jobs, self.results))
                        for _ in range(self.searches)]
        for w in self.workers:
            w.start()

    def close(self):
        for w in self.workers:
            w.terminate()
        for w in self.workers:
            w.join()

    def ask(self, game, frame, hand, decks):
        """Start searching `frame`. Raises NoAdvice. decks(lines) -> {"mine":
        your card names or None, "opps": [card names of each deck the opponent
        may have], "my_seen", "opp_seen": cards shown, "say": {"yours", "theirs"}:
        where the lists come from}."""
        snap, lines = position(frame, self.cards, hand)
        if self.now and not self.now["finished"]:
            self.close()                         # drop the old question
            self._start()
        known = decks(lines)
        self.count += 1
        self.now = {"id": self.count, "game": game, "turn": snap.turn, "since": time.time(),
                    "before": my_moves(lines, self.cards), "finished": None,
                    "found": [[] for _ in range(self.searches)],
                    "answers": [None] * self.searches, "error": None,
                    "decks": known.pop("say")}
        for n in range(self.searches):
            self.jobs.put({**known, "id": self.count, "n": n, "snap": snap,
                           "worlds": self.worlds, "iters": self.iters, "seed": n + 1})

    def _collect(self):
        q = self.now
        while True:
            try:
                qid, n, what, data = self.results.get_nowait()
            except queue.Empty:
                break
            if qid != q["id"]:
                continue
            if what == "step":
                q["found"][n].append(data)
            elif what == "done":
                q["answers"][n] = data
            else:
                q["error"] = data
        if not q["finished"]:
            if q["error"] or all(q["answers"]):
                q["finished"] = time.time()
            elif not all(w.is_alive() for w in self.workers):
                q["error"], q["finished"] = "a search process stopped", time.time()

    def state(self, game, lines):
        """What the page shows, given the log as it is now; None if nothing
        was asked in this game."""
        q = self.now
        if not q or q["game"] != game:
            return None
        self._collect()
        out = {"turn": q["turn"], "decks": q["decks"],
               "seconds": round((q["finished"] or time.time()) - q["since"])}
        if q["error"]:
            return {**out, "status": "error", "why": q["error"].strip().splitlines()[-1]}
        now = my_moves(lines, self.cards)
        if not q["finished"]:
            found = q["found"][0]
            done, why = follow(found, q["before"], now)
            # moves made while it thinks can't be judged until the line is known
            if why and now[:len(q["before"])] == q["before"] and "something else" in why:
                why = None
            return {**out, "status": "old" if why else "thinking", "why": why,
                    "steps": [{**s, "done": d} for s, d in zip(found, done)]}
        order = sorted(q["answers"], key=lambda r: -r["value"])
        best, others = order[0], order[1:]
        done, why = follow(best["steps"], q["before"], now)
        plan = lambda r: sorted(tuple(s["key"]) for s in r["steps"])
        differ = [r for r in others if plan(r) != plan(best)]
        out.update(status="old" if why else "ready", why=why, value=best["value"],
                   steps=[{**s, "done": d} for s, d in zip(best["steps"], done)],
                   agree=not differ,
                   other=[s["say"] for s in differ[0]["steps"]] if differ else None,
                   other_value=differ[0]["value"] if differ else None)
        return out
