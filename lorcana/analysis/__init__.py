"""Deck analysis built on the engine (the CLI commands' logic lives here):

    analyze.py    per-card win rates of one deck vs another (`analyze`)
    gauntlet.py   A/B test cutting cards against a field, in parallel, resumable
                  (`gauntlet`; tools/field_eval.py reuses its game runner)
    deckbuild.py  genetic search for a deck from a card pool (`deckbuild`)
    pod.py        3-4 player games and their report (`pod`, `coconut`)

lorcana.analyze, lorcana.gauntlet, lorcana.deckbuild and lorcana.pod still
work: those old paths are aliases of these modules.
"""
