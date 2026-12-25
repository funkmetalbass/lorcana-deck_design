"""deckbuild options (formerly tools/deckbuild_plus.py): defaults, --force,
seed decks and robust fitness. Run: python3 test/test_deckbuild.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, pools/, test/decks/ are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import os
import random
import sys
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

# --- --max-uninkable: a ceiling on uninkable copies -------------------------
unink = sorted(c.name for c in pool if not c.inkable and not c.is_song)
uk_songs = sorted(c.name for c in pool if not c.inkable and c.is_song)
check("the test pool has uninkable cards to cap", len(unink) >= 5, len(unink))
heavy = {n: 4 for n in unink[:5]}                 # 20 uninkable copies

def _uk(gg):
    return sum(k for n, k in gg.items() if not by_name[n].inkable)

def _legal(gg):
    return D.genome_size(gg) == D.DECK_SIZE and min(gg.values()) >= 2 \
        and max(gg.values()) <= D.MAX_COPIES

check("no cap unless one is set", D.MAX_UNINKABLE is None, D.MAX_UNINKABLE)
D.configure()
g = D.repair(dict(heavy), pool, random.Random(3), INKS)
check("without a cap repair keeps 20 uninkable copies", _uk(g) >= 20, _uk(g))

D.configure(max_uninkable=12)
g = D.repair(dict(heavy), pool, random.Random(3), INKS)
check("repair trims uninkable copies to the cap", _uk(g) <= 12 and _legal(g),
      (_uk(g), D.genome_size(g)))
_bad = []
r = random.Random(11)
for _ in range(200):
    a = D.random_genome(pool, r, INKS)
    b = D.repair(dict(heavy), pool, r, INKS)
    for kid in (D.mutate(D.crossover(a, b, pool, r, INKS), pool, r, 0.25, INKS),
                D.mutate(b, pool, r, 0.5, INKS)):
        if _uk(kid) > 12 or not _legal(kid):
            _bad.append((_uk(kid), D.genome_size(kid)))
check("crossover and mutation never pass the cap (400 children)", not _bad,
      _bad[:5])

D.configure({unink[0]: 4, unink[1]: 4, unink[2]: 4, unink[3]: 3},
            max_uninkable=12)
g = D.repair({}, pool, random.Random(4), INKS)
check("forced uninkable copies count in full (15 forced, cap 12)",
      all(g.get(unink[i], 0) >= k for i, k in ((0, 4), (1, 4), (2, 4), (3, 3)))
      and _uk(g) == 15 and _legal(g), (_uk(g), {n: g.get(n) for n in unink[:4]}))

if uk_songs:
    D.configure(min_songs=8, max_uninkable=12)
    g = D.repair(dict(heavy, **{uk_songs[0]: 4}), pool, random.Random(6), INKS)
    songs = sum(k for n, k in g.items() if by_name[n].is_song)
    check("the song floor is met within the cap", songs >= 8 and _uk(g) <= 12
          and _legal(g), (songs, _uk(g)))

from lorcana.cli import deckbuild as _cli  # noqa: E402
import argparse as _ap  # noqa: E402
_p = _ap.ArgumentParser(); _sub = _p.add_subparsers(); _cli.register(_sub)
_a = _p.parse_args(["deckbuild", "--pool", "x", "--field", "y"])
check("run.py deckbuild caps uninkable copies at 12 by default",
      _a.max_uninkable == 12, _a.max_uninkable)
D.configure()

# --- the search operators don't drift decks toward piles of 2-ofs -----------
# With fitness switched off (random scores), 20 generations of crossover,
# mutate and repair from a real meta list should keep a meta-like shape.
# Before Dec 17, repair() topped up short decks with random NEW pool cards
# (each one becoming a 2-of) and shaved 3/4-ofs before dropping a 2-of; the
# same run then ended at ~27 different cards with ~1 four-of on average.
def _neutral_drift(start, gens=20, pop_n=16, elite=4, mut_rate=0.25, seed=3):
    rng = random.Random(seed)
    p = [D.repair(dict(start), pool, rng, INKS) for _ in range(pop_n)]
    for _ in range(gens):
        fits = [rng.random() for _ in p]
        order = sorted(range(len(p)), key=lambda i: -fits[i])
        nxt = [dict(p[i]) for i in order[:elite]]
        while len(nxt) < pop_n:
            a = D.tournament_select(p, fits, rng)
            b = D.tournament_select(p, fits, rng)
            nxt.append(D.mutate(D.crossover(a, b, pool, rng, INKS),
                                pool, rng, mut_rate, INKS))
        p = nxt
    uniq = sum(len(g) for g in p) / len(p)
    fours = sum(sum(1 for k in g.values() if k == 4) for g in p) / len(p)
    return uniq, fours

_u, _f4 = _neutral_drift(seed)
check("no-selection drift keeps a meta-like shape (<= 22 cards, >= 5 four-ofs)",
      _u <= 22 and _f4 >= 5, f"unique {_u:.1f}, four-ofs {_f4:.1f}")

# --- either/or floors ("A|B|C:N") ---------------------------------------------
_alts = sorted(c.name for c in pool if c.name != POWERLINE)[:3]
D.configure(D.parse_force(["|".join(_alts) + ":2"]))
_r = random.Random(3)
_gs = [D.random_genome(pool, _r, INKS) for _ in range(60)]
check("either/or: every deck has 2+ copies of one alternative",
      all(max(g.get(n, 0) for n in _alts) >= 2 for g in _gs))
_had = [D.repair({n: 2}, pool, _r, INKS) for n in _alts for _ in range(5)]
check("either/or: the alternative a deck already plays is kept",
      all(g.get(_alts[i // 5], 0) >= 2 for i, g in enumerate(_had)))
check("either/or: the search reaches every alternative",
      all(any(g.get(n, 0) >= 2 for g in _gs) for n in _alts))
D.configure()

# --- the same --seed gives the same deck in every process ---------------------
# (Python randomizes string hashing per process; set iteration order must not
# reach the search. It did until Dec 16, through the cluster seeds and
# crossover.)
import subprocess
champs = []
for h in ("1", "2"):
    out = f"/tmp/_test_deckbuild_h{h}.txt"
    subprocess.run([sys.executable, "run.py", "deckbuild", "--pool", POOL,
                    "--field", OPP_A, "--inks", ",".join(INKS),
                    "--generations", "2", "--pop", "6", "--elite", "2",
                    "--games", "1", "--verify-top", "1", "--verify-games", "1",
                    "--verify-iters", "2", "--workers", "1", "--out", out],
                   env={**os.environ, "PYTHONHASHSEED": h},
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    champs.append(open(out).read())
check("deckbuild is reproducible across processes (PYTHONHASHSEED 1 vs 2)",
      champs[0] == champs[1] and champs[0].strip())

done()
