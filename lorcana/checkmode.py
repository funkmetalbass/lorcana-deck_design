"""Check mode: slow self-checks for caches and shortcuts, off by default.

Set LORCANA_CHECK_CACHE=1 to turn it on. Every cache or shortcut that skips
work should, in check mode, also verify that skipping was correct and raise
CheckFailure when it wasn't. Play never changes with check mode on; it only
gets slower and louder.

    LORCANA_CHECK_CACHE=1 python3 test/test_set1.py

Current checks:
  schema/gate.py _on: a Sets 1-8 hook skipped by the per-game gate (Game._lg_active)
               while a card that uses it is actually in the game
  schema/core.py static_holders: the cached list of permanents with static
               abilities differs from a fresh scan of the board
  engine.py Game._own: the cached my_chars/my_locs lists differ from the board,
               or a board container doesn't share the game's board version
  memo.py @memoized: a memo hit differs from computing the value again
  memo.py frozen: the game state changed inside a read-only window
  engine.py Game.apply: called inside a read-only window
"""
import os

ENABLED = os.environ.get("LORCANA_CHECK_CACHE", "") not in ("", "0")


class CheckFailure(AssertionError):
    """A cache or shortcut disagreed with the slow, uncached answer."""
