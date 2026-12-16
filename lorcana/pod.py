"""Moved to lorcana/analysis/pod.py. This alias keeps `lorcana.pod` (and
`from lorcana import pod`) working: it is the very same module object.
"""
import sys

from .analysis import pod as _module

sys.modules[__name__] = _module
