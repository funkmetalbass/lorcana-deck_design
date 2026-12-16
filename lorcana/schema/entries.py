"""Ability entries: loading abilities_manual.json and abilities_auto.json, and
looking a card's entries up.

entries_for(card, trigger) is the hot path; registry() is the merged
name -> entries table (a card's manual entries replace its auto ones, and
hand-coded Python cards ignore their auto entries).
"""
import functools
import json
import os


_REGISTRY = None
_HERE = os.path.dirname(os.path.dirname(__file__))   # lorcana/, where the JSON files live
MANUAL_PATH = os.path.join(_HERE, "abilities_manual.json")
AUTO_PATH = os.path.join(_HERE, "abilities_auto.json")   # not present yet


def registry():
    """Load and merge ability data. Manual entries override auto entries."""
    global _REGISTRY
    if _REGISTRY is None:
        merged = {}
        if os.path.exists(AUTO_PATH):
            with open(AUTO_PATH) as f:
                merged.update(json.load(f))
        if os.path.exists(MANUAL_PATH):
            with open(MANUAL_PATH) as f:
                merged.update(json.load(f))
        # "You may" entries (optional: true) get a stable id so the engine
        # can offer accept / decline as separate actions for MCTS to search.
        for name, ents in merged.items():
            if not isinstance(ents, list):
                continue
            for i, e in enumerate(ents):
                if isinstance(e, dict) and e.get("optional"):
                    e.setdefault("may_id", f"{name}#{i}")
        _REGISTRY = merged
    return _REGISTRY


_HAND = None


def _hand_implemented():
    # No try/except: if abilities.HAND_IMPLEMENTED can't be read (say, an
    # entries_for call while abilities.py is still importing), fail loudly.
    # Falling back to an empty set would silently let every Python card's
    # auto entries run as well.
    global _HAND
    if _HAND is None:
        from ..abilities import HAND_IMPLEMENTED
        _HAND = set(HAND_IMPLEMENTED)
    return _HAND


_EMPTY = ()


@functools.lru_cache(maxsize=None)
def entries_for(card_name, trigger):
    # A card implemented in Python must never also run schema entries, or its
    # effects would double-apply. Manual entries are exempt (they are authored
    # deliberately and are expected to be the single source for that card).
    #
    # Pure function of (card_name, trigger) over immutable JSON, so memoized:
    # this was rebuilding a list several million times per search. The returned
    # sequence is SHARED -- callers must treat it as read-only. lru_cache
    # serves repeat calls in C, without a Python frame (speedup S5b); call it
    # with positional arguments only, so equal calls share one cache entry.
    if card_name in _hand_implemented() and card_name not in registry_manual_names():
        return _EMPTY
    ents = registry().get(card_name) or _EMPTY
    return [e for e in ents
            if isinstance(e, dict) and e.get("trigger") == trigger] or _EMPTY


_MANUAL_NAMES = None


def registry_manual_names():
    global _MANUAL_NAMES
    if _MANUAL_NAMES is None:
        names = set()
        if os.path.exists(MANUAL_PATH):
            try:
                with open(MANUAL_PATH) as f:
                    names = set(k for k in json.load(f).keys()
                                if not k.startswith("_"))
            except Exception:
                names = set()
        _MANUAL_NAMES = names
    return _MANUAL_NAMES


def has_schema_entry(card_name):
    ents = registry().get(card_name)
    return bool(ents)
