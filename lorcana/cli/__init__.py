"""Command-line interface: `python3 run.py [--db ...] [--deck-a ...] [--deck-b ...] <command>`.

  manifest     audit every implemented card + assumptions        (cards.py)
  coverage     which source implements each card in the decks    (cards.py)
  sim          batch AI-vs-AI games, win-rate report             (games.py)
  watch        one verbose game                                  (games.py)
  play         interactive trainer: you pilot a deck vs MCTS     (games.py)
  analyze      per-card win-rate study of one deck               (analysis.py)
  gauntlet     A/B test cutting cards against a field            (analysis.py)
  pod          3-4 player games                                  (multiplayer.py)
  coconut      Format Coconut games                              (multiplayer.py)
  deckbuild    evolve a deck from a pool                         (deckbuild.py)

Each command module defines its subparser(s) in register(sub). The helpers
that used to live here (run_game, make_policy, fmt_action, card_sources, ...)
are in lorcana/runner.py and lorcana/card_coverage.py and are re-exported.
"""
import argparse

from . import analysis, cards, deckbuild, games, multiplayer
from ..card_coverage import (  # noqa: F401  (re-exported: lorcana.cli.card_sources etc.)
    COVERAGE_MAX_UNIMPL_PCT, card_sources, deck_coverage, enforce_coverage,
)
from ..runner import (  # noqa: F401  (re-exported: lorcana.cli.run_game etc.)
    _fmt_action, fmt_action, load, make_policy, run_game, show_board,
)
from .analysis import cmd_analyze, cmd_gauntlet, parse_decklist_path  # noqa: F401
from .cards import cmd_coverage, cmd_manifest  # noqa: F401
from .deckbuild import cmd_deckbuild  # noqa: F401
from .games import cmd_play, cmd_sim, cmd_watch  # noqa: F401
from .multiplayer import (  # noqa: F401
    COCONUT_LORE, COCONUT_SIZE, POD_LORE, POD_SIZES, cmd_coconut, cmd_pod, load_pod,
)


def main():
    ap = argparse.ArgumentParser(prog="lorcana-trainer")
    # The Infinity list is a superset of Core (and of future rotations), so
    # one default serves every format; a format-specific list can still be
    # passed with --db.
    ap.add_argument("--db", default="card_lists/master_list-infinity.json")
    # built-in sample decks (lorcana/sample_decks.py); pass any decklist path
    ap.add_argument("--deck-a", default="sample:A")
    ap.add_argument("--deck-b", default="sample:B")
    sub = ap.add_subparsers(dest="cmd", required=True)

    # in this order: manifest, coverage, sim, watch, play, analyze, gauntlet,
    # pod, coconut, deckbuild
    for mod in (cards, games, analysis, multiplayer, deckbuild):
        mod.register(sub)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
