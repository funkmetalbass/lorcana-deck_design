"""deckbuild options (formerly tools/deckbuild_plus.py): defaults, --force,
seed decks and robust fitness. Run: python3 test/test_deckbuild.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, pools/, test/decks/ are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import random
from lorcana.analysis import deckbuild as D
from lorcana.cards import CardDB

DB_PATH = "card_lists/master_list-infinity.json"
POOL = "pools/powerline_ruby-emerald.txt"
INKS = ["Ruby", "Emerald"]
OPP_A = "test/decks/meta/set14meta_emerald-steel_evasive.txt"
OPP_B = "test/decks/meta/set14meta_amber-steel_aggro.txt"
SEED_DECK = "test/decks/meta/set14meta_emerald-ruby_actions.txt"
POWERLINE = "Powerline - World's Greatest Rock Star"

db = CardDB(DB_PATH)
pool = D.load_pool(POOL, db, INKS)

# --- defaults: nothing forced, no quotas ----------------------------------
check("deckbuild forces nothing by default",
      D.FORCE == {} and D.MIN_SONGS == 0 and D.MIN_ONE_DROPS == 0,
      (D.FORCE, D.MIN_SONGS, D.MIN_ONE_DROPS))

# --- --force parsing ---------------------------------------------------------
check("--force NAME:N splits at the last colon",
      D.parse_force(["A: B:3", POWERLINE + ":2"]) == {"A: B": 3, POWERLINE: 2})

# --- floors are enforced by repair() -----------------------------------------
D.configure({POWERLINE: 3}, min_songs=8, min_one_drops=0)
g = D.random_genome(pool, random.Random(5), INKS)
by_name = {c.name: c for c in pool}
songs = sum(k for n, k in g.items() if by_name[n].is_song)
check("a forced card reaches its floor", g.get(POWERLINE, 0) >= 3, g.get(POWERLINE))
check("the song floor is met", songs >= 8, songs)
check("the repaired genome is a legal 60", D.genome_size(g) == D.DECK_SIZE,
      D.genome_size(g))
D.configure()

# --- seed decks lead generation 0; no seeds = the old cluster seeds ----------
seed = D.read_seed_deck(SEED_DECK)
check("read_seed_deck reads a 60-card list", sum(seed.values()) == 60,
      sum(seed.values()))
r1, r2 = random.Random(9), random.Random(9)
check("no seed decks: identical to the cluster seeds",
      D.seeded_genomes(pool, r1, 6, INKS) == D._cluster_genomes(pool, r2, 6, INKS))
pop = D.seeded_genomes(pool, random.Random(9), 6, INKS,
                       seed_decks=[(SEED_DECK, seed)])
kept = sum(min(k, pop[0].get(n, 0)) for n, k in seed.items())
check("a seed deck (repaired) leads generation 0", len(pop) == 6 and kept >= 40,
      (len(pop), kept))

# --- robust fitness ----------------------------------------------------------
genomes = pop[:3]
kw = dict(games=4, pol="greedy", iters=1, workers=1, seed0=100)


def ev(field, robust=None):
    D._W.clear()          # the serial path caches the field per process
    return D.evaluate_population(genomes, DB_PATH, field, robust=robust, **kw)


plain = ev([OPP_A, OPP_B])
check("robust lambda 0 is the plain score, exactly",
      ev([OPP_A, OPP_B], robust=(0.55, 0.0)) == plain)
wa, wb = ev([OPP_A]), ev([OPP_B])          # per-opponent win rates, same seeds
T, L = 0.55, 1.0
expect = [(a + b) / 2 - L * (max(0.0, T - a) + max(0.0, T - b)) / 2
          for a, b in zip(wa, wb)]
got = ev([OPP_A, OPP_B], robust=(T, L))
check("robust fitness = mean - L * mean shortfall under the target",
      all(abs(x - y) < 1e-12 for x, y in zip(got, expect)), (got, expect))
check("with equal games per opponent, plain = mean of per-opponent rates",
      all(abs(p - (a + b) / 2) < 1e-12 for p, a, b in zip(plain, wa, wb)))

done()
