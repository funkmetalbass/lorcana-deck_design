"""Moved to lorcana/analysis/analyze.py. This alias keeps `lorcana.analyze` (and
`from lorcana import analyze`) working: it is the very same module object.
"""
import sys

from .analysis import analyze as _module

sys.modules[__name__] = _module
