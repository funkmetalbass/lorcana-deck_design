"""Card bugs fixed after the refactor: Windstorm, Angel - Siren Singer's
UNDERDOG, Max Goof - Rockin' Teen's I JUST WANNA STAY HOME.
Run: python3 test/test_card_fixes.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/ is root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)

db, C, FILLER = cards("infinity")

# =====================================================================
# Windstorm: "Deal 1 damage to each opposing character and location. Then,
# deal 2 damage to each opposing character with Evasive and each opposing
# location with Evasive."  Two hits, not one 3-damage hit.
# =====================================================================
g = fresh()
ink(g, 0, 10)
siblings = put(g, "Dash Parr & Violet Parr - Super Siblings", 1)   # Evasive, Resist +1
ratigan = put(g, "Ratigan - Criminal Mastermind", 1)                # Evasive, 1 Willpower
plain = put(g, "Goofy - Knight for a Day", 1)                       # no Evasive
preserve = put_loc(g, "Game Preserve - Protected Land", 1)          # 4 Willpower
pan = put(g, "Peter Pan - Never Landing", 1)                         # Evasive, 2 Willpower
pan.location = preserve.uid        # Game Preserve gains Evasive while he's there
mine_ = put(g, "Goofy - Knight for a Day", 0)
play(g, "Windstorm")
check("Windstorm: Evasive + Resist +1 takes (1-1) + (2-1) = 1, not 3-1 = 2",
      siblings.damage == 1, siblings.damage)
check("Windstorm: a 1-Willpower Evasive character is banished by the first hit",
      ratigan.uid not in g.chars)
check("Windstorm: a character without Evasive takes 1", plain.damage == 1, plain.damage)
check("Windstorm: a location with Evasive (Game Preserve) takes 1 + 2 = 3",
      preserve.damage == 3, preserve.damage)
check("Windstorm: the 2-Willpower Evasive character there is banished",
      pan.uid not in g.chars)
check("Windstorm: my own characters are untouched", mine_.damage == 0)

done()
