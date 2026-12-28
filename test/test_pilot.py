"""The studied deck's weaker pilot (branch human-learning).
Run: python3 test/test_pilot.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/ is root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import random, subprocess
from lorcana import mcts, pilot
from lorcana.runner import make_policy
from lorcana.policies import greedy_policy, default_mulligan

db, C, FILLER = cards("infinity")


def positions(n, seed=3):
    """n positions with a real choice, from one greedy game."""
    g = fresh(stack=False, turn=0)
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    r = random.Random(seed)
    out = []
    while g.winner is None and len(out) < n:
        if len(g.legal_actions()) > 2:
            out.append(g.clone())
        g.apply(greedy_policy(g, r))
    return out


POS = positions(12)

# --- off by default: make_pilot is make_policy ---------------------------------
check("pilot off with no environment", not pilot.active() and pilot.describe() == "")
pa, pb = pilot.make_pilot("mcts", 8, seed=5), make_policy("mcts", 8, seed=5)
same = all(pa(p.clone(), None) == pb(p.clone(), None) for p in POS)
check("pilot off: the same moves as the normal MCTS player", same)

# --- mistake rate 0 == the plain policy ----------------------------------------
m0 = mcts.mistake_policy_factory(8, seed=5, mistake_rate=0.0)
pl = mcts.mcts_policy_factory(8, seed=5)
check("mistake_rate 0: the same moves as mcts_policy_factory",
      all(m0(p.clone()) == pl(p.clone()) for p in POS))

# --- mistake rate 1: never the best move when there is another ------------------
m1 = mcts.mistake_policy_factory(8, seed=5, mistake_rate=1.0)
pl = mcts.mcts_policy_factory(8, seed=5)     # same seed: same searches
diff, legal_ok = [], True
for p in POS:
    a, b = m1(p.clone()), pl(p.clone())
    diff.append(a != b)
    legal_ok &= a in p.legal_actions()
check("mistake_rate 1: always another move than the best", all(diff), diff)
check("mistake_rate 1: the moves are legal", legal_ok)
check("mistake_rate 1: counts every decision as a mistake",
      m1.decisions == len(POS) == m1.mistakes, (m1.decisions, m1.mistakes))

# --- a middling rate makes some mistakes -----------------------------------------
mm = mcts.mistake_policy_factory(6, seed=9, mistake_rate=0.3)
for p in POS * 3:
    mm(p.clone())
frac = mm.mistakes / mm.decisions
check("mistake_rate 0.3: some but not all decisions are mistakes",
      0.05 < frac < 0.6, (mm.mistakes, mm.decisions))

# --- forced moves are never mistakes ------------------------------------------------
g = POS[0].clone()
forced = None
r = random.Random(1)
while g.winner is None:
    if len(g.legal_actions()) == 1:
        forced = g.clone(); break
    g.apply(greedy_policy(g, r))
if forced is not None:
    f1 = mcts.mistake_policy_factory(4, seed=1, mistake_rate=1.0)
    check("forced move: played, not counted",
          f1(forced) == forced.legal_actions()[0] and f1.decisions == 0)

try:
    mcts.mistake_policy_factory(4, seed=1, mistake_rate=1.5); bad = False
except ValueError:
    bad = True
check("a mistake rate above 1 is refused", bad)

# --- settings come from the environment (pool workers inherit them) -----------------
def env_run(code, **env):
    e = dict(_os.environ, **env)
    out = subprocess.run([_sys.executable, "-c", code], env=e, capture_output=True,
                         text=True, cwd=_ROOT)
    return out.stdout.strip(), out.returncode

out, rc = env_run("import lorcana.engine, lorcana.pilot as p; print(p.active(), p.describe())",
                  LORCANA_PILOT_MISTAKE="0.15", LORCANA_PILOT_ITERS="20")
check("LORCANA_PILOT_MISTAKE / LORCANA_PILOT_ITERS turn the pilot on",
      out == "True pilot=mistake:0.15,iters:20", out)
out, rc = env_run("import lorcana.engine, lorcana.pilot as p; print(p.active())",
                  LORCANA_PILOT_MISTAKE="0")
check("LORCANA_PILOT_MISTAKE=0 leaves it off", out == "False", out)
out, rc = env_run("import lorcana.engine, lorcana.pilot", LORCANA_PILOT_MISTAKE="2")
check("LORCANA_PILOT_MISTAKE out of range fails loudly", rc != 0)

# --- signatures change only when the pilot is set --------------------------------------
code = ("import lorcana.engine; from lorcana.analysis.gauntlet import _run_signature as s; "
        "print(s('d', 'a', ['f'], ['c'], 10, 40, 'mcts', 'mcts', 0))")
off, _ = env_run(code)
on, _ = env_run(code, LORCANA_PILOT_MISTAKE="0.1")
check("gauntlet signature: unchanged without a pilot, different with one",
      off == env_run(code)[0] and off != on, (off, on))

# --- the deckbuild fitness game uses the pilot for the genome's seat only ------------
code = ("import lorcana.engine, lorcana.analysis.deckbuild as D, lorcana.pilot as P; "
        "calls=[]; real=P.make_pilot\n"
        "def spy(*a, **k):\n    calls.append(a); return real(*a, **k)\n"
        "P.make_pilot=spy\n"
        "D._init_fit('card_lists/master_list-infinity.json', ['test/decks/meta/set14meta_amber-amethyst_merida.txt'])\n"
        "deck=D._W['field'][0]\n"
        "from collections import Counter\n"
        "g=sorted(Counter(c.name for c in deck).items())\n"
        "print(D._fit_task((0, g, 0, 7, True, 'greedy', 1))[3] in (0, 1), len(calls))")
out, rc = env_run(code, LORCANA_PILOT_MISTAKE="0.2")
check("deckbuild: one pilot per fitness game (the genome's seat)", out == "True 1", (out, rc))

done()
