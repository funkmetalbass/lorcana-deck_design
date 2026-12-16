"""The parts the Game class is built from (assembled in lorcana/engine.py):

    core.py     GameCore      state and setup, clone, board queries, turn flow,
                              zones, damage, banishing, costs
    actions.py  ActionsMixin  legal_actions(), challenge_targets(), the "you may"
                              decline variants
    apply.py    ApplyMixin    apply(): ink, play, sing, quest, challenge, move

Import Game from lorcana.engine; these modules are not meant to be used alone.
"""
