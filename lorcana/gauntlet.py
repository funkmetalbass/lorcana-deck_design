"""Moved to lorcana/analysis/gauntlet.py. This alias keeps `lorcana.gauntlet` (and
`from lorcana import gauntlet`) working: it is the very same module object.
"""
import sys

from .analysis import gauntlet as _module

sys.modules[__name__] = _module
