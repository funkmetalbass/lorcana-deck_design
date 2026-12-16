"""Moved to lorcana/analysis/deckbuild.py. This alias keeps `lorcana.deckbuild` (and
`from lorcana import deckbuild`) working: it is the very same module object.
"""
import sys

from .analysis import deckbuild as _module

sys.modules[__name__] = _module
