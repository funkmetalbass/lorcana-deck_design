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

# =====================================================================
# Angel - Siren Singer, UNDERDOG: "If this is your first turn and you're not
# the first player, you pay 1 Ink less to play this character." (Same entry
# as the other UNDERDOG cards; it had no code before.)
# =====================================================================
ANGEL = C("Angel - Siren Singer")
g = fresh(turn=2, active=1)          # turn 2 = the second player's first turn
check("Angel: 1 less on the second player's first turn", g.play_cost(1, ANGEL) == 1,
      g.play_cost(1, ANGEL))
ink(g, 1, 1)
g.players[1].hand.append(ANGEL)
register(g, ANGEL.name)
check("Angel: playable with 1 ink then", bool(plays(g, ANGEL.name)))
g = fresh(turn=4, active=1)
check("Angel: full cost on the second player's later turns",
      g.play_cost(1, ANGEL) == 2, g.play_cost(1, ANGEL))
g = fresh(turn=1, active=0)
check("Angel: full cost for the first player", g.play_cost(0, ANGEL) == 2,
      g.play_cost(0, ANGEL))
g = fresh(turn=2, active=1)
check("Angel matches the other UNDERDOG cards (Christopher Robin)",
      g.play_cost(1, C("Christopher Robin - Joining the Fun")) == 1)

# =====================================================================
# Max Goof - Rockin' Teen, I JUST WANNA STAY HOME: "This character can't
# move to locations."  No move action, and effects that move characters
# (Touch the Sky, Voyage, ...) pick someone else.
# =====================================================================
from lorcana import abilities as _A
MAX = "Max Goof - Rockin' Teen"
_can = getattr(_A, "can_move_to_locations", lambda g, c: True)
g = fresh()
ink(g, 0, 10)
mx = put(g, MAX, 0)
goofy = put(g, "Goofy - Knight for a Day", 0)
preserve = put_loc(g, "Game Preserve - Protected Land", 0)
check("Max: the predicate says he can't move; Goofy can",
      not _can(g, mx) and _can(g, goofy))
check("Max: no move action for him", not acts(g, "move", mx.uid),
      acts(g, "move", mx.uid))
check("Max: other characters still get their move action",
      bool(acts(g, "move", goofy.uid)))

g = fresh()
ink(g, 0, 10)
mx = put(g, MAX, 0)
put_loc(g, "Game Preserve - Protected Land", 0)
g.players[0].hand.append(C("Touch the Sky"))
register(g, "Touch the Sky")
check("Max: Touch the Sky has no legal move when he's the only character",
      not plays(g, "Touch the Sky"), plays(g, "Touch the Sky"))
goofy = put(g, "Goofy - Knight for a Day", 0)
opts = plays(g, "Touch the Sky")
check("Max: Touch the Sky offers only the other character",
      bool(opts) and all(dict(a[2])["char"] == goofy.uid for a in opts), opts)

g = fresh()
ink(g, 0, 10)
mx = put(g, MAX, 0)
goofy = put(g, "Goofy - Knight for a Day", 0)
preserve = put_loc(g, "Game Preserve - Protected Land", 0)
play(g, "Voyage")
check("Max: Voyage moves the other character", goofy.location == preserve.uid,
      goofy.location)
check("Max: Voyage leaves him where he is", mx.location is None, mx.location)

# =====================================================================
# Carl's House - Flying High, MOVING DAY: "Once during your turn, you may
# move chosen character from here to another location for free. If you do,
# gain 1 lore." The parser had built it from wrong text (it moved 1 damage
# counter from here to another location). Fixed Dec 30.
# =====================================================================
CARL = "Carl's House - Flying High"
g = fresh(turn=4, active=0)
house = put_loc(g, CARL, 0)
check("Carl's House: no MOVING DAY with no character here", not activate(g, house))
stadium = put_loc(g, "Khan Stadium - State of the Art", 0)
bst = put(g, "Beast - Snowfield Troublemaker", 0)
bst.location = house.uid
lore0 = g.players[0].lore
dmg0 = (house.damage, stadium.damage)
check("Carl's House: MOVING DAY is offered with a character here",
      activate(g, house))
check("Carl's House: the character moves to the other location",
      bst.location == stadium.uid, bst.location)
check("Carl's House: ... and you gain 1 lore", g.players[0].lore == lore0 + 1,
      (lore0, g.players[0].lore))
check("Carl's House: no damage counters move", (house.damage, stadium.damage) == dmg0)
bst.location = house.uid
check("Carl's House: once per turn", not activate(g, house))

g = fresh(turn=4, active=0)
house = put_loc(g, CARL, 0)
bst = put(g, "Beast - Snowfield Troublemaker", 0)
bst.location = house.uid
check("Carl's House: not offered without another location of yours",
      not activate(g, house))
put_loc(g, "Khan Stadium - State of the Art", 1)          # the opponent's
check("Carl's House: an opposing location doesn't count", not activate(g, house))

g = fresh(turn=4, active=0)
house = put_loc(g, CARL, 0)
put_loc(g, "Khan Stadium - State of the Art", 0)
mx = put(g, MAX, 0)
mx.location = house.uid            # placed there directly; he can't move away
check("Carl's House: Max Goof - Rockin' Teen can't be moved by it",
      not activate(g, house))

# =====================================================================
# Free moves: Carl's House has move cost 0, so with two in play a character
# could move back and forth forever, and the AI might never end its turn.
# legal_actions offers a free move only to a location the character hasn't
# been at this turn; paid moves stay unlimited. (Dec 30)
# =====================================================================
g = fresh(turn=6, active=0)
h1 = put_loc(g, CARL, 0); h2 = put_loc(g, CARL, 0)
ry = put(g, "Raya - Determined Explorer", 0); ry.location = h1.uid
ink(g, 0, 0)
n = 0
while n < 10:
    m = [x for x in g.legal_actions() if x[0] == "move" and x[1] == ry.uid]
    if not m:
        break
    g.apply(m[0]); n += 1
check("free moves: one move between two Carl's Houses, not a loop", n == 1, n)
ks = put_loc(g, "Khan Stadium - State of the Art", 0)
ink(g, 0, 1)
check("free moves: a paid move to a new location is still offered",
      bool(acts(g, "move", ry.uid, ks.uid)))
g.apply(acts(g, "move", ry.uid, ks.uid)[0])
check("free moves: no free move back to a house it was at this turn",
      not acts(g, "move", ry.uid, h1.uid) and not acts(g, "move", ry.uid, h2.uid))
g.turn_flags.clear()               # a new turn
check("free moves: next turn the house is offered again",
      bool(acts(g, "move", ry.uid, h1.uid)))

done()
