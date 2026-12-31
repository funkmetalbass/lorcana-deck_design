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
  LORCANA_PILOT_STYLE    a style file fitted to a person's logs by
                         tools/style_fit.py (lorcana/style.py): the pilot
                         chooses, and mulligans, like that person. It brings
                         its own search settings, so it can't be combined with
                         the two above.

`describe()` gives the settings as a short string for checkpoint signatures.
It is "" when the pilot is off, so the signatures of runs without a pilot
stay what they always were.
"""
import os

from . import mcts
from .policies import default_mulligan, greedy_policy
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


STYLE_PATH = os.environ.get("LORCANA_PILOT_STYLE", "").strip() or None
if STYLE_PATH and (MISTAKE_RATE or PILOT_ITERS is not None):
    raise ValueError("LORCANA_PILOT_STYLE can't be combined with "
                     "LORCANA_PILOT_MISTAKE or LORCANA_PILOT_ITERS")
_STYLE = None


def _style():
    """The style file, read once per process."""
    global _STYLE
    if _STYLE is None:
        from .style import Style
        _STYLE = Style.load(STYLE_PATH)
    return _STYLE


def active():
    return bool(MISTAKE_RATE) or PILOT_ITERS is not None or bool(STYLE_PATH)


def describe():
    """'' when off, else e.g. 'pilot=mistake:0.15,iters:20'."""
    if not active():
        return ""
    if STYLE_PATH:
        return f"pilot=style:{_style().key()}"
    parts = []
    if MISTAKE_RATE:
        parts.append(f"mistake:{MISTAKE_RATE:g}")
    if PILOT_ITERS is not None:
        parts.append(f"iters:{PILOT_ITERS}")
    return "pilot=" + ",".join(parts)


def make_pilot(name, iters, seed):
    """The studied deck's player: make_policy(name, iters, seed) when the
    pilot is off, else a weaker version of it, or the person in the style
    file. A style's policy has a .mulligan(game, seat) that the game loop
    uses in place of default_mulligan (see mulligan_for)."""
    if not active():
        return make_policy(name, iters, seed)
    if STYLE_PATH:
        # also in the greedy phases: a style is only defined for its search
        from .style import style_policy_factory
        return style_policy_factory(_style(), seed=seed)
    if name == "mcts":
        return mcts.mistake_policy_factory(
            iterations=PILOT_ITERS or iters, seed=seed, mistake_rate=MISTAKE_RATE)
    if name == "greedy" and MISTAKE_RATE:
        # greedy already plays a random move 10% of the time; mistakes add
        # an independent chance on top
        eps = 1.0 - (1.0 - 0.10) * (1.0 - MISTAKE_RATE)
        return lambda g, rng: greedy_policy(g, rng, epsilon=eps)
    return make_policy(name, iters, seed)


def mulligan_for(seat, policy):
    """The mulligan function for Game.start when `policy` plays `seat`: the
    policy's own rule for that seat, if it has one, else default_mulligan."""
    own = getattr(policy, "mulligan", None)
    if own is None:
        return lambda game, p: default_mulligan(game, p)
    return lambda game, p: own(game, p) if p == seat else default_mulligan(game, p)
