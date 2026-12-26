"""MCTS rollout length and evaluator options (branch short-rollout).
Run: python3 test/test_short_rollout.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/ is root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import math, random, subprocess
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

# --- the plan score's ink count (fixed Dec 26) --------------------------------
g = g0.clone()
q = g.active
g.turn_flags.discard("inked")
before = g.players[q].ink_total
cheap = next(c for c in db.cards.values() if c.cost == before + 1 and not c.is_song)
g.players[q].hand[:] = [cheap]      # nothing else castable (castable is capped at 3)
s_can = mcts._plan_side(g, q, q)
g.turn_flags.add("inked")
s_inked = mcts._plan_side(g, q, q)
check("plan: the side to move that hasn't inked counts next ink for a card "
      "costing one more", s_can > s_inked, (s_can, s_inked))

# --- eval_features --------------------------------------------------------------
from lorcana import eval_features as EF
x0, x1 = EF.position(g0, 0), EF.position(g0, 1)
check("features: one value per name", len(x0) == EF.N_FEATURES == len(EF.FEATURES))
check("features: swapping the viewer negates the position",
      all(abs(a + b) < 1e-12 for a, b in zip(x0, x1)))
check("features: to_move is +1 for the side to move",
      x0[EF.FEATURES.index("to_move")] == (1 if g0.active == 0 else -1))

# --- learned evaluator ------------------------------------------------------------
import json, tempfile
wfile = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
json.dump({"version": EF.FEATURES_VERSION, "weights": {"lore": 0.2, "win_near": 2.0}}, wfile)
wfile.close()
ev = mcts._resolve_evaluator("learned:" + wfile.name)
want = 1 / (1 + math.exp(-(0.2 * x0[EF.FEATURES.index("lore")]
                           + 2.0 * x0[EF.FEATURES.index("win_near")])))
check("learned: sigmoid of the weighted features", abs(ev(g0, 0) - want) < 1e-12,
      (ev(g0, 0), want))
check("learned: the two seats' values add up to 1", abs(ev(g0, 0) + ev(g0, 1) - 1) < 1e-12)
check("learned: runs inside the search",
      mcts.search(g0, iterations=4, rng=random.Random(2),
                  rollout_cap=2, evaluator="learned:" + wfile.name)[0] in g0.legal_actions())
for bad, why in (({"version": EF.FEATURES_VERSION + 1, "weights": {}}, "another version"),
                 ({"version": EF.FEATURES_VERSION, "weights": {"nope": 1}}, "an unknown feature")):
    bf = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(bad, bf); bf.close()
    try:
        mcts.load_learned(bf.name); ok = False
    except ValueError:
        ok = True
    check(f"learned: weights for {why} are refused", ok)

done()
