"""Log cleaning, decisions from logs, and the style pilot.
Run: python3 test/test_style.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)
_os.chdir(_ROOT)
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import json, random, subprocess, sys, tempfile
from lorcana import mcts, pilot, style as S
from lorcana.cards import parse_decklist
from lorcana.policies import default_mulligan, greedy_policy
from lorcana.review import decisions as D, logclean, logparse, tracker

db, C, FILLER = cards("infinity")
LOG = "test/logs/game{:03d}"


def read(n):
    with open(LOG.format(n) + ".log", encoding="utf-8") as f:
        return f.read()


# --- taken-back moves in real logs -------------------------------------------
UNDONE = {1: [], 2: [12], 3: [6, 8, 14], 4: [7], 5: [17], 7: [7], 8: [10],
          10: [6], 14: [], 16: [8], 17: [], 18: []}
got = {n: sorted(t for t, _ in logclean.clean(read(n), "Player 1", db)[1]) for n in UNDONE}
check("taken-back moves are found, and only those", got == UNDONE, got)

text, _ = logclean.clean(read(18), "Player 1", db)
check("an explicitly cancelled play is dropped",
      "cancelled" not in text and text.count("played Strength of a Raging Fire (cost 3)")
      == read(18).count("played Strength of a Raging Fire (cost 3)") - 1)


def track(n):
    text, _ = logclean.clean(read(n), "Player 1", db)
    ev, _ = logparse.parse(text, name_ok=lambda x: db.get(x) is not None)
    return tracker.track(ev, "Player 1", lambda x: db.get(x).card_type if db.get(x) else None,
                         lambda x: db.get(x).text if db.get(x) else "", decisions=True)


T = {n: track(n) for n in (3, 12, 17)}
check("cleaned logs hold no contradictions", all(not t.problems for t in T.values()),
      {n: t.problems for n, t in T.items()})
check("final lore is right", [(t.sides["Player 1"].lore, t.sides["Player 2"].lore)
                              for t in T.values()] == [(8, 20), (18, 20), (20, 3)])
# game 17, turn 15: Lilo moves to Castle Wyvern, then quests
snap = next(s for e, s in T[17].decisions if s.turn == 15 and e[0] == "quest")
lilo = next(c for c in snap.me.chars if c.name.startswith("Lilo"))
check("characters at a location are tracked",
      lilo.at is not None and lilo.at == snap.me.locs[0].cid)

# --- decisions -----------------------------------------------------------------
b = LOG.format(17)
ds, missed, _ = D.decisions(read(17), "Player 1", db, parse_decklist(b + ".deck.txt", db)[0],
                            parse_decklist(b + ".meta.txt", db)[0], worlds=1)
check("every action of game 17 matches a legal engine action", not missed, missed)
check("a decision has a choice, and yours is one of the options",
      len(ds) > 25 and all(d.chosen and len(d.legal) > 1 and set(d.chosen) <= set(d.legal)
                           for d in ds))
d = next(d for d in ds if d.turn == 15 and d.event[0] == "quest")
g = d.worlds[0]
check("the rebuilt position puts her at the location",
      next(c for c in g.my_chars(0) if c.card.name.startswith("Lilo")).location in g.locs)

# --- when the moment of inking matters ------------------------------------------
INK, PLAY, QUEST = ("ink", "P", "a"), ("play", "P", "b", 2), ("quest", "P", "c")
RANDALL, END = ("quest", "P", "Randall Boggs - Envious Coworker"), ("pass", "P")
looks = lambda ev: ev == RANDALL                                       # noqa: E731


def same(evs, i, news=()):
    return D.ink_free_order(evs, i, [k in news for k in range(len(evs))], looks)


check("ink then play = play then ink",
      same([INK, PLAY, END], 0) == PLAY and same([PLAY, INK, END], 0) == INK)
check("inking late: each move before it could have waited",
      [same([PLAY, QUEST, INK, END], i) for i in range(3)] == [INK, INK, None])
check("not when the play showed new cards",
      same([INK, PLAY, END], 0, news={1}) is None and same([PLAY, INK, END], 0, news={0}) is None)
check("not for a card that looks at the inkwell (Randall Boggs)",
      same([INK, RANDALL, END], 0) is None and same([RANDALL, INK, END], 0) is None)
check("no ink this turn, or ink then end: nothing to swap",
      same([PLAY, QUEST, END], 0) is None and same([INK, END], 0) is None)

# --- going second -----------------------------------------------------------------
b = LOG.format(22)
d22, missed, _ = D.decisions(read(22), "Player 1", db, parse_decklist(b + ".deck.txt", db)[0],
                             parse_decklist(b + ".meta.txt", db)[0], worlds=1)
check("game 22, going second: Underdog's discount is there on turn 2", not missed, missed)
check("the rebuilt position knows who went first",
      d22[0].worlds[0].first == 1 and ds[0].worlds[0].first == 0
      and d22[0].worlds[0].clone().first == 1)

# --- the style model ----------------------------------------------------------------
SPEC = {"version": S.VERSION, "name": "t",
        "search": {"iterations": 8, "rollout_cap": 2, "evaluator": "basic"},
        "weights": {"value": 1.0, "visits": 1.0},
        "mulligan": {"all_without_one_drop": 1.0, "base": -50, "cost": 0,
                     "not_inkable": 0, "extra_copy": 0}}
pos = [d.worlds[0] for d in ds[:12]]
sty = S.Style(SPEC)
ok = True
for p in pos:
    legal = p.legal_actions()
    _, ranked = mcts.search(p, 8, random.Random(1), rollout_cap=2)
    opts = sty.chances(p, legal, ranked)
    ok &= abs(sum(x for *_, x in opts) - 1) < 1e-9 and all(a in legal for _, a, _ in opts)
check("chances cover the options and sum to 1", ok)
fs = [S.features(p, S.groups(p, p.legal_actions())) for p in pos]
check("every feature is a known term",
      all(k in S.HABITS for f in fs for v in f.values() for k in v))

t6 = next(d for d in d22 if d.turn == 6 and d.event[0] == "ink").worlds[0]   # 2 ink, Angela costs 3
t6.players[0].hand = [c for c in t6.players[0].hand if c.cost != 3 or c.name.startswith("Angela")]
f6 = S.features(t6, S.groups(t6, t6.legal_actions()))
check("ink_unlocks: an ink that pays for a card out of reach, but not for itself",
      f6[("ink", "Darkwing Duck - Crime Fighter")].get("ink_unlocks") == 1.0
      and "ink_unlocks" not in f6[("ink", "Angela - Night Warrior")], f6)

p1, p2 = S.style_policy_factory(sty, seed=4), S.style_policy_factory(sty, seed=4)
a1, a2 = [p1(p.clone()) for p in pos], [p2(p.clone()) for p in pos]
check("same seed, same moves; all legal",
      a1 == a2 and all(a in p.legal_actions() for a, p in zip(a1, pos)))
loves = S.Style({**SPEC, "weights": {"quest": 60.0}})
hates = S.Style({**SPEC, "weights": {"quest": -60.0}})
q = [p for p in pos if any(a[0] == "quest" for a in p.legal_actions())]
check("a quest-loving style quests, a quest-hating one doesn't",
      q and all(S.style_policy_factory(loves, 1)(p.clone())[0] == "quest" for p in q)
      and all(S.style_policy_factory(hates, 1)(p.clone())[0] != "quest" for p in q))

# --- mulligan ------------------------------------------------------------------------
ones = [c for c in db.cards.values() if c.cost == 1][:2]
fours = [c for c in db.cards.values() if c.cost == 4][:7]
r = random.Random(1)
check("no 1-cost card: the whole hand goes back", sty.mulligan(fours, r) == fours)
check("with one, this style keeps everything", sty.mulligan(ones + fours[:5], r) == [])
plain = pilot.mulligan_for(0, mcts.mcts_policy_factory(4, seed=1))
gm = fresh(stack=False, turn=0)
gm.start()
check("other pilots mulligan as before",
      all(plain(gm, s) == default_mulligan(gm, s) for s in (0, 1)))
mine = pilot.mulligan_for(1, p1)
check("a style mulligans only its own seat", mine(gm, 0) == default_mulligan(gm, 0))

# --- the deck search's switch ----------------------------------------------------------
check("off by default", not pilot.active() and pilot.describe() == "")
with tempfile.TemporaryDirectory() as tmp:
    path = _os.path.join(tmp, "t.json")
    with open(path, "w") as f:
        json.dump(SPEC, f)

    def run(code, **env):
        e = {k: v for k, v in _os.environ.items() if not k.startswith("LORCANA_PILOT")}
        return subprocess.run([sys.executable, "-c", code], env={**e, **env},
                              capture_output=True, text=True)
    r = run("from lorcana import pilot as p; q=p.make_pilot('greedy',5,1);"
            "print(p.describe(), hasattr(q,'style'), p.make_policy('mcts',5,1).__name__)",
            LORCANA_PILOT_STYLE=path)
    check("LORCANA_PILOT_STYLE plays the studied seat, in greedy phases too",
          r.stdout.startswith("pilot=style:t@") and " True " in r.stdout, r.stdout + r.stderr)
    r = run("from lorcana import pilot", LORCANA_PILOT_STYLE=path, LORCANA_PILOT_MISTAKE="0.1")
    check("it refuses to be combined with a mistake rate",
          r.returncode != 0 and "combined" in r.stderr)
try:
    S.Style({**SPEC, "weights": {"no_such": 1.0}})
    bad = False
except ValueError:
    bad = True
check("unknown terms are refused", bad)
if _os.path.exists("styles/my-style.json"):
    check("the saved style loads", bool(S.Style.load("styles/my-style.json").w))

done()
