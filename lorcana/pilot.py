"""The studied deck's pilot in deck-search games (branch human-learning).

The deck search scores a deck by playing it against the field: the studied
deck's seat is played by `make_pilot`, the opponent's by `runner.make_policy`.
With the pilot settings unset, `make_pilot` *is* `make_policy`, so nothing
changes. With them set, the studied deck is played imperfectly while its
opponents stay at full strength, and the search favours decks that still win
when misplayed.

Settings (environment, so pool workers and every tool pick them up):
  LORCANA_PILOT_MISTAKE  chance per real decision of playing another move
                         than the best (0..1; mcts.mistake_policy_factory)
  LORCANA_PILOT_ITERS    MCTS iterations for the pilot (default: the same as
                         the opponents)

`describe()` gives the settings as a short string for checkpoint signatures.
It is "" when the pilot is off, so the signatures of runs without a pilot
stay what they always were.
"""
import os

from . import mcts
from .policies import greedy_policy
from .runner import make_policy


def _env_float(name):
    v = os.environ.get(name, "").strip()
    if not v:
        return 0.0
    x = float(v)
    if not 0.0 <= x <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1, got {v!r}")
    return x


def _env_int(name):
    v = os.environ.get(name, "").strip()
    if not v:
        return None
    n = int(v)
    if n < 1:
        raise ValueError(f"{name} must be at least 1, got {v!r}")
    return n


MISTAKE_RATE = _env_float("LORCANA_PILOT_MISTAKE")
PILOT_ITERS = _env_int("LORCANA_PILOT_ITERS")


def active():
    return bool(MISTAKE_RATE) or PILOT_ITERS is not None


def describe():
    """'' when off, else e.g. 'pilot=mistake:0.15,iters:20'."""
    if not active():
        return ""
    parts = []
    if MISTAKE_RATE:
        parts.append(f"mistake:{MISTAKE_RATE:g}")
    if PILOT_ITERS is not None:
        parts.append(f"iters:{PILOT_ITERS}")
    return "pilot=" + ",".join(parts)


def make_pilot(name, iters, seed):
    """The studied deck's player: make_policy(name, iters, seed) when the
    pilot is off, else a weaker version of it."""
    if not active():
        return make_policy(name, iters, seed)
    if name == "mcts":
        return mcts.mistake_policy_factory(
            iterations=PILOT_ITERS or iters, seed=seed, mistake_rate=MISTAKE_RATE)
    if name == "greedy" and MISTAKE_RATE:
        # greedy already plays a random move 10% of the time; mistakes add
        # an independent chance on top
        eps = 1.0 - (1.0 - 0.10) * (1.0 - MISTAKE_RATE)
        return lambda g, rng: greedy_policy(g, rng, epsilon=eps)
    return make_policy(name, iters, seed)
