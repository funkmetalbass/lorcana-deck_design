"""deckbuild options (formerly tools/deckbuild_plus.py): defaults, --force,
seed decks and robust fitness. Run: python3 test/test_deckbuild.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, pools/, test/decks/ are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import os
import random
import re
import sys
from lorcana.analysis import deckbuild as D
from lorcana.analysis import gauntlet as G
from lorcana.cards import CardDB, parse_decklist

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
# real decks that win some and lose some (the seed deck above loses every game)
genomes = [D.read_seed_deck(f"test/decks/meta/set14meta_{n}.txt") for n in
           ("emerald-steel_evasive", "amethyst-ruby_midrange", "amber-steel_aggro")]
kw = dict(games=4, pol="greedy", iters=1, workers=1, seed0=100)


def stats(field, robust=None, **more):
    D._W.clear()          # the serial path caches the field per process
    return D.evaluate_population(genomes, DB_PATH, field, robust=robust,
                                 **{**kw, **more})


def ev(field, robust=None, **more):
    return [st["score"] for st in stats(field, robust, **more)]


plain = ev([OPP_A, OPP_B])
check("robust lambda 0 is the plain score, exactly",
      ev([OPP_A, OPP_B], robust=(0.55, 0.0)) == plain)


def replay(genome, games):
    """The same games played directly: {(opponent, on the play?): [wins, games]}.
    Each opponent has its own block of seeds; seats alternate."""
    deck = [db.cards[n] for n, k in sorted(genome.items()) for _ in range(k)]
    t = {}
    for oi, path in enumerate((OPP_A, OPP_B)):
        opp = parse_decklist(path, db)[0]
        for gi in range(games):
            sd, first = 100 + oi * D.SEED_STRIDE + gi, (gi + oi) % 2 == 0
            cell = t.setdefault((oi, first), [0, 0])
            cell[0] += G._play(deck, opp, G.make_policy("greedy", 1, seed=2 * sd + 1),
                               G.make_policy("greedy", 1, seed=2 * sd + 2), sd, first)
            cell[1] += 1
    return t


_rp = [replay(g, 4) for g in genomes]
wa, wb = ([(t[(oi, True)][0] + t[(oi, False)][0]) / 4 for t in _rp] for oi in (0, 1))
check("the test games are a mix of wins and losses (or this tests nothing)",
      0 < sum(wa + wb) < len(wa + wb) and len(set(wa + wb)) > 1, (wa, wb))
T, L = 0.55, 1.0
expect = [(a + b) / 2 - L * (max(0.0, T - a) + max(0.0, T - b)) / 2
          for a, b in zip(wa, wb)]
got = ev([OPP_A, OPP_B], robust=(T, L))
check("robust fitness = mean - L * mean shortfall under the target",
      all(abs(x - y) < 1e-12 for x, y in zip(got, expect)), (got, expect))
check("with equal games per opponent, plain = mean of per-opponent rates",
      all(abs(p - (a + b) / 2) < 1e-12 for p, a, b in zip(plain, wa, wb)))

# --- on the play / on the draw --------------------------------------------------
_got, _want = stats([OPP_A, OPP_B], games=3), [replay(g, 3) for g in genomes]
_w = [[t[(0, st)][0] + t[(1, st)][0] for st in (True, False)] for t in _want]
check("play/draw win rates match a replay by seat, and odd game counts balance",
      all(t[(0, st)][1] + t[(1, st)][1] == 3 for t in _want for st in (True, False))
      and all(s_["on_play"] == p / 3 and s_["on_draw"] == d / 3
              and abs(s_["win_rate"] - (p + d) / 6) < 1e-12
              for s_, (p, d) in zip(_got, _w)), (_got, _w))
_one = stats([OPP_A], games=1)
check("no games on the draw: that rate is None, not 0",
      all(s["on_draw"] is None and s["on_play"] in (0, 1) for s in _one), _one)

# --- each matchup has its own shuffles ------------------------------------------
_seeds = {}
_orig = D._fit_task
D._fit_task = lambda t: _seeds.setdefault(t[2], []).append(t[3]) or (t[0], t[2], t[4], 0)
stats([OPP_A, OPP_B])
D._fit_task = _orig
check("no two matchups share a seed; every deck plays the same ones",
      not set(_seeds[0]) & set(_seeds[1])
      and all(len(set(v)) == 4 and len(v) == 4 * len(genomes)
              for v in _seeds.values()), _seeds)

# --- every seed deck enters before any mutant ------------------------------------
_five = [(f"seed{i}.txt", D.random_genome(pool, random.Random(50 + i), INKS))
         for i in range(5)]
_g0 = D.seeded_genomes(pool, random.Random(9), 8, INKS, seed_decks=_five)
check("5 seed decks in 8 slots: all 5 enter (2 were dropped until Dec 25)",
      len(_g0) == 8 and all(g in _g0 for _, g in _five))
_dup = D.seeded_genomes(pool, random.Random(9), 2, INKS,
                        seed_decks=[_five[0], ("copy.txt", dict(_five[0][1])), _five[1]])
check("a repeated seed deck takes one slot", _dup == [_five[0][1], _five[1][1]])

# --- the report never calls the score a win rate ----------------------------------
_st = [{"score": 0.38, "win_rate": 0.6, "on_play": 0.625, "on_draw": 4 / 7}]
_rep = D._format_report([seed], _st, [0], db.cards, [OPP_A] * 15,
                        "mcts", 2, 1, 1, (0.55, 1.0))
check("the report shows score, win rate, on the play and on the draw",
      "score  win rate  on the play  on the draw" in _rep
      and [x for x in _rep.splitlines() if x.startswith("  1. ")][0].split()[1:5]
      == ["38.0", "60.0%", "62.5%", "57.1%"], _rep[:900])

# --- the Powerline pool holds our own best lists, and only the one-drop floor
# --- (theirs: 3 and 4) can keep the search from playing them as they are ------------
_core = CardDB("card_lists/master_list-core.json")
_pp = D.load_pool("pools/powerline_ruby-amethyst_meta14.txt", _core, ["Ruby", "Amethyst"])
_sh = open("scripts/run_powerline_meta14.sh").read()
_dflt = {k: int(re.search(rf"^{k}=\$\{{{k}:-(\d+)\}}", _sh, re.M).group(1))
         for k in ("MIN_SONGS", "MAX_UNINKABLE")}
_req = re.findall(r'^\s*(?:REQUIRE=\(\s*)?"([^"]+:\d)"', _sh, re.M)
D.configure(D.parse_force(_req), _dflt["MIN_SONGS"], 3,
            _dflt["MAX_UNINKABLE"])
for _f in ("mine", "champ-dec22"):
    _g = D.read_seed_deck(f"seeds/powerline_ruby-amethyst_{_f}.txt")
    check(f"the Powerline search takes {_f} unchanged at a one-drop floor of 3",
          len(_req) == 3 and D.repair(dict(_g), _pp, random.Random(1),
                                      ["Ruby", "Amethyst"]) == _g, (_req, _dflt))
D.configure()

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
