"""A turn that never ends is stopped and reported (lorcana/loopguard.py, Dec 30).
Run: python3 test/test_loopguard.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)
_os.chdir(_ROOT)
from helpers import *  # noqa: F401,F403
import contextlib, io, random
from lorcana import mcts, loopguard
from lorcana.analysis import gauntlet

db, C, FILLER = cards("core")


def endless(game, rng=None, epsilon=0):
    """Always a free move between two Carl's Houses, never a pass (clears the
    free-move guard's flags, so the turn really would never end)."""
    for f in [f for f in game.turn_flags if isinstance(f, tuple) and f[0] == "visited"]:
        game.turn_flags.discard(f)
    m = [x for x in game.legal_actions() if x[0] == "move"]
    return m[0] if m else ("pass",)


def board():
    g = fresh(turn=6, active=0)
    a = put_loc(g, "Carl's House - Flying High", 0)
    put_loc(g, "Carl's House - Flying High", 0)
    ch = put(g, "Raya - Determined Explorer", 0)
    ch.location = a.uid
    return g


# --- rollouts ----------------------------------------------------------------
real = mcts.greedy_policy
mcts.greedy_policy = endless
err = io.StringIO()
try:
    with contextlib.redirect_stderr(err):
        v = mcts.rollout(board(), 0, random.Random(1), cap=2)
finally:
    mcts.greedy_policy = real
check("rollout: an endless turn is stopped and scored", 0.0 <= v <= 1.0, v)
check("rollout: the report names the looping action",
      "LOOP-GUARD (rollout)" in err.getvalue()
      and "Carl's House - Flying High" in err.getvalue(), err.getvalue()[:300])

# --- real games ----------------------------------------------------------------
deck = [C("Carl's House - Flying High")] * 4 + [C("Raya - Determined Explorer")] * 4 \
    + [FILLER[0]] * 52


def builder(game, rng=None):
    """Ink, play Carl's Houses and Raya, put Raya at a house, then loop."""
    legal = game.legal_actions()
    for kind in ("ink", "play", "move"):
        opts = [x for x in legal if x[0] == kind]
        if kind == "play":
            opts = [x for x in opts if x[1] in ("Carl's House - Flying High",
                                               "Raya - Determined Explorer")]
        if kind == "move":
            return endless(game)
        if opts:
            return opts[0]
    return ("pass",)


err = io.StringIO()
with contextlib.redirect_stderr(err):
    won = gauntlet._play(deck, deck, builder, builder, seed=3, study_on_seat0=True)
check("game: a game whose turn never ends still finishes", won in (0, 1), won)
check("game: ... and the stopped turn is reported",
      "LOOP-GUARD (game)" in err.getvalue(), err.getvalue()[:200])
check("caps: rollout 500, game 1000", (loopguard.ROLLOUT_CAP, loopguard.GAME_CAP) == (500, 1000))

done()
