"""MCTS rollout length and evaluator options (branch short-rollout).
Run: python3 test/test_short_rollout.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/ is root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import random, subprocess
from lorcana import mcts
from lorcana.policies import greedy_policy, default_mulligan

db, C, FILLER = cards("infinity")

# a mid-game position from a greedy game
g0 = fresh(stack=False, turn=0)
g0.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
r = random.Random(4)
while g0.turn < 8 and g0.winner is None:
    g0.apply(greedy_policy(g0, r))

# --- rollout_cap -------------------------------------------------------------
for cap in (1, 2, 4):
    g = g0.clone()
    start = g.turn
    v = mcts.rollout(g, 0, random.Random(1), cap=cap)
    check(f"rollout cap={cap} stops within {cap} half-turns",
          g.winner is not None or g.turn == start + cap, (start, g.turn))
    check(f"rollout cap={cap} value in [0, 1]", 0.0 <= v <= 1.0, v)
g = g0.clone(); start = g.turn
mcts.rollout(g, 0, random.Random(1))
check("rollout default runs up to ROLLOUT_TURN_CAP (25) half-turns",
      g.winner is not None or g.turn == start + mcts.ROLLOUT_TURN_CAP, (start, g.turn))

# --- defaults are the original search ---------------------------------------
d = mcts.search(g0, iterations=12, rng=random.Random(7))
e = mcts.search(g0, iterations=12, rng=random.Random(7), rollout_cap=25, evaluator="basic")
check("search defaults == cap 25 + basic evaluator", d == e)
f = mcts.search(g0, iterations=12, rng=random.Random(7), rollout_cap=2)
check("a short cap changes the search's values", f[1] != d[1])
check("module defaults with no environment", mcts.DEFAULT_ROLLOUT_CAP is None
      and mcts.DEFAULT_EVALUATOR == "basic")

# --- evaluator names ---------------------------------------------------------
try:
    mcts.mcts_policy_factory(10, seed=1, evaluator="nope")
    bad = False
except ValueError:
    bad = True
check("an unknown evaluator name fails when the policy is made", bad)
check("an evaluator may be a function",
      mcts.search(g0, iterations=4, rng=random.Random(1),
                  evaluator=lambda g, p: 0.5)[0] in g0.legal_actions())

# --- evaluate_plan -------------------------------------------------------------
vp = mcts.evaluate_plan(g0, 0)
check("evaluate_plan in (0, 1)", 0.0 < vp < 1.0, vp)
gw = g0.clone(); gw.winner = 1
check("evaluate_plan of a finished game is 0/1", mcts.evaluate_plan(gw, 0) == 0.0
      and mcts.evaluate_plan(gw, 1) == 1.0)

# a Shift card in hand whose base is in play, with ink for it, is worth more
shifter = next(c for c in db.cards.values() if c.is_character and c.shift_ink
               and c.lore >= 2 and c.cost >= 4)
base = next(c for c in db.cards.values() if c.is_character
            and c.base_name == shifter.base_name and not c.shift_ink)
g = fresh(turn=6, active=0)
ink(g, 0, shifter.shift_ink); ink(g, 1, shifter.shift_ink)
put(g, base.name, 0)
without = mcts.evaluate_plan(g, 0), mcts.evaluate(g, 0)
g.players[0].hand.append(shifter)
with_ = mcts.evaluate_plan(g, 0), mcts.evaluate(g, 0)
check(f"plan: a ready shift ({shifter.name} onto {base.base_name}) adds more "
      "than one more card in hand", with_[0] - without[0] > with_[1] - without[1],
      (without, with_))
g.players[0].hand.pop(); g.chars.clear()
lone = mcts.evaluate_plan(g, 0)
g.players[0].hand.append(shifter)
check("plan: no bonus without the base in play",
      abs((mcts.evaluate_plan(g, 0) - lone) - (with_[0] - without[0])) > 1e-9)

# --- the environment sets the defaults (pool workers inherit it) --------------
out = subprocess.run(
    [_sys.executable, "-c", "import lorcana.mcts as m; "
     "print(m.DEFAULT_ROLLOUT_CAP, m.DEFAULT_EVALUATOR)"],
    env=dict(_os.environ, LORCANA_MCTS_ROLLOUT_CAP="3", LORCANA_MCTS_EVAL="plan"),
    capture_output=True, text=True, cwd=_ROOT).stdout.split()
check("LORCANA_MCTS_ROLLOUT_CAP / LORCANA_MCTS_EVAL set the defaults",
      out == ["3", "plan"], out)

done()
