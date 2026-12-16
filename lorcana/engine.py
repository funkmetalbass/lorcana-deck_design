"""Lorcana rules engine.

Turn structure: Ready -> Set (locations gain lore, start-of-turn triggers) ->
Draw (first player skips on turn 1) -> Main (actions until pass) -> end-of-turn
triggers. Win at 20 lore; a player forced to draw from an empty deck loses.

Multiplayer (2+ players, e.g. Format Coconut): ``Game(d0, d1, d2, d3, ...)``.
Turns pass to the left (seat p -> p+1), skipping players who have left. With
3+ players the deck-out rule is CR 1.8.1.2 (a player who ENDS their turn with
an empty deck loses) and a player who loses leaves the game (CR 9.2.3): all
their cards and triggered effects go; generated effects with a stated duration
run out on schedule. The last player remaining wins. 2-player games keep the
original rules and code paths exactly (see ``Game.opp_chars`` etc.).
"""
# The rules (abilities, schema, hand) never import the engine, so the engine
# imports them normally (test_invariants guard 6 keeps it that way).
from . import abilities
from .game.actions import ActionsMixin
from .game.apply import ApplyMixin
from .game.core import GameCore, LORE_TO_WIN, _sch3_any_discard_play  # noqa: F401
from .state import (  # noqa: F401  (re-exported: lorcana.engine.CharInPlay etc.)
    _BoardDict, _BoardVersion, _ItemList, _ItemsDict, CharInPlay, DiscardPile,
    ItemInPlay, LocInPlay, PlayerState,
)


class Game(GameCore, ActionsMixin, ApplyMixin):
    """One game of Lorcana. Its methods live in lorcana/game/: core.py (state,
    turn flow, zones, damage, costs), actions.py (legal actions) and apply.py
    (applying an action)."""


# Pure delegations, bound as methods: g.eff_lore(ch) calls
# abilities.lore(g, ch) directly, one Python call instead of two. These run
# hundreds of thousands of times per search (speedup S5c).
Game.eff_willpower = abilities.willpower
Game.eff_lore = abilities.lore
Game.eff_resist = abilities.resist
Game.has_evasive = abilities.has_evasive
Game.can_challenge_evasive = abilities.can_challenge_evasive
Game.has_rush = abilities.has_rush
Game.has_bodyguard = abilities.has_bodyguard
