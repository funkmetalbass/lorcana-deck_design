"""Game-log review: rebuild every one of your turns from a game log, load it
into the engine, and let the MCTS search say what the best line was.

    logparse  log text -> events (finished and in-progress log formats)
    tracker   events -> a snapshot of every zone at the start and end of each
              of your turns, with every card known by name where the log
              allows (your opening hand is filled in from later plays)
    position  snapshot -> engine Game (hidden cards sampled)
    advisor   search, recommended line, and how much each turn cost you
    synthlog  writes an engine game in the finished-log grammar (tests)

CLI: tools/review_game.py
"""
