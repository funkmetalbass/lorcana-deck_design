"""Early stopping (lorcana/analysis/early_stop.py) and its use in
tools/field_eval.py and the gauntlet. Run: python3 test/test_early_stop.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, test/decks/ are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import csv
import os
import random
import subprocess
import sys
from lorcana.analysis import early_stop as ES
from lorcana.analysis import gauntlet as G

DB = "card_lists/master_list-infinity.json"
M = "test/decks/meta/"
STRONG = M + "set14meta_emerald-steel_evasive.txt"
AGGRO = M + "set14meta_amber-steel_aggro.txt"
WEAK = "test/decks/weak/vanilla_amber-steel.txt"
FIELD = [M + "set14meta_amethyst-ruby_midrange.txt",
         M + "set14meta_amethyst-steel_shere-khan.txt"]

# --- the numbers ---------------------------------------------------------------
check("looks(60, 10, 20) == [20, 30, 40, 50]", ES.looks(60, 10, 20) == [20, 30, 40, 50])
check("no looks at 20 games or fewer", ES.looks(20) == [] and ES.looks(10) == [])
check("z_for(0.05, 20) ~ 2.807", abs(ES.z_for(0.05, 20) - 2.807) < 0.001,
      ES.z_for(0.05, 20))

rng = random.Random(3)
same = [[rng.random() < 0.5 for _ in range(60)] for _ in range(3)]
indep = [[rng.random() < 0.5 for _ in range(60)] for _ in range(3)]
check("pairing: identical outcomes have a far smaller SE than independent ones",
      ES.mean_delta(same, same)[1] < ES.mean_delta(indep, same)[1] / 3)

# --- FieldStopper ----------------------------------------------------------------
st = ES.FieldStopper(4, 60, 0.55, 1.0)
for n in st.looks:
    outs = {d: [x[:n] for x in same] for d in range(4)}
    st.decide(n, outs)
check("identical outcome lists: nothing is dropped at any look",
      not st.dropped and st.active == {0, 1, 2, 3})

st = ES.FieldStopper(3, 60, 0.55, 1.0)
outs = {0: [[1] * 20] * 3, 1: [[0] * 20] * 3, 2: [x[:20] for x in same]}
dropped = st.decide(20, outs)
check("the leader wins every game, deck C loses every game: C dropped at n=20",
      1 in dropped and st.dropped[1][:2] == (20, 0), st.dropped)
check("a look that isn't one decides nothing",
      ES.FieldStopper(3, 60, 0.55, 1.0).decide(25, outs) == [])
st = ES.FieldStopper(3, 60, 0.55, 1.0, eligible=[1, 2])
st.decide(20, outs)
check("--best-among: the leader comes from the eligible decks; others can drop",
      all(v[1] in (1, 2) for v in st.dropped.values()) and 1 in st.dropped
      and 0 not in st.dropped, st.dropped)

# --- GauntletStopper -------------------------------------------------------------
gs = ES.GauntletStopper(["a", "b"], 60)
gs.decide(20, {None: [x[:20] for x in same], "a": [x[:20] for x in same],
               "b": [[0] * 20] * 3})
check("gauntlet: a cut equal to the baseline stays; a cut losing everything drops",
      "a" in gs.active and "b" in gs.dropped and gs.dropped["b"][0] == 20,
      gs.dropped)


# --- field_eval -------------------------------------------------------------------
def field_eval(tag, games, *extra):
    out = f"/tmp/_test_es_{tag}"
    cmd = [sys.executable, "tools/field_eval.py", "--db", DB,
           "--decks", STRONG, AGGRO, WEAK, "--field", *FIELD,
           "--games", str(games), "--workers", "2",
           "--out", out + ".md", "--csv", out + ".csv", *extra]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, "PYTHONHASHSEED": "0"})
    return open(out + ".md").read(), list(csv.reader(open(out + ".csv")))


fixed_md, fixed_csv = field_eval("fixed20", 20)
es_md, es_csv = field_eval("es20", 20, "--early-stop")
check("field_eval --early-stop with 20 games (no looks) plays the same games",
      [r[:-1] for r in es_csv] == fixed_csv and es_csv[0][-1] == "dropped_at"
      and all(r[-1] == "" for r in es_csv[1:]))

_rows = [dict(zip(fixed_csv[0], r)) for r in fixed_csv[1:]]
check("field_eval: play and draw games are half each and add up to the total",
      all(int(r["play_games"]) == int(r["draw_games"]) == 10
          and int(r["play_wins"]) + int(r["draw_wins"]) == int(r["wins"])
          for r in _rows), _rows[:2])
check("field_eval: the report shows both",
      "| opponent | win rate | 95% CI | on the play | on the draw | n |" in fixed_md)

ref_md, ref_csv = field_eval("ref", 40, "--early-stop")
check("field_eval drops the weak decks and records it",
      "dropped after" in ref_md and any(r[0] == "vanilla_amber-steel" and r[-1]
                                        for r in ref_csv[1:]))
ck = "/tmp/_test_es.ck"
if os.path.exists(ck):
    os.remove(ck)
field_eval("half", 20, "--checkpoint", ck)               # fixed mode, 20 games
res_md, res_csv = field_eval("resumed", 40, "--early-stop", "--checkpoint", ck)
check("field_eval: resumed from a checkpoint = uninterrupted (report and CSV)",
      res_md == ref_md and res_csv == ref_csv)
os.remove(ck)
field_eval("full", 40, "--checkpoint", ck)               # fixed mode, all games
res2_md, res2_csv = field_eval("resumed2", 40, "--early-stop", "--checkpoint", ck)
check("field_eval: games after a drop in the checkpoint are not counted",
      res2_md == ref_md and res2_csv == ref_csv)


# --- gauntlet -------------------------------------------------------------------------
CANDS = ["Darkwing Duck - Crime Fighter", "Tod - All Alone"]
KW = dict(games=30, iters=1, a_pol="greedy", b_pol="greedy", workers=1, seed0=0)


def same_results(r1, r2):
    return all(r1[k] == r2[k] for k in ("baseline", "cut", "played", "wins", "seats"))


fixed = G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, **KW)
nodrop = G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, early_stop=True,
                        margin=-1.0, **KW)
check("gauntlet --early-stop with nothing dropped = the fixed run",
      same_results(fixed, nodrop) and nodrop["dropped"] == {})

ref = G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, early_stop=True, margin=0.3, **KW)
check("gauntlet: forced drops at n=20, the baseline plays every game",
      set(ref["dropped"]) == set(CANDS)
      and all(v[0] == 20 for v in ref["dropped"].values())
      and ref["played"][(None, 0)] == 30
      and all(ref["played"][(c, 0)] == 20 for c in CANDS), ref["dropped"])
ckg = "/tmp/_test_es_g.ck"
if os.path.exists(ckg):
    os.remove(ckg)
orig, state = G._play, {"n": 0}


def crashing(*a, **k):
    state["n"] += 1
    if state["n"] > 25:
        raise RuntimeError("simulated crash")
    return orig(*a, **k)


G._play = crashing
try:
    G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, early_stop=True, margin=0.3,
                   checkpoint=ckg, **KW)
except RuntimeError:
    pass
G._play = orig
resumed = G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, early_stop=True, margin=0.3,
                         checkpoint=ckg, **KW)
check("gauntlet: crash and resume = uninterrupted (results and drops)",
      same_results(ref, resumed) and resumed["dropped"] == ref["dropped"])
full = "/tmp/_test_es_g_full.ck"
if os.path.exists(full):
    os.remove(full)
G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, checkpoint=full, **KW)   # fixed, all
resumed2 = G.run_gauntlet(DB, STRONG, FIELD[:1], CANDS, early_stop=True,
                          margin=0.3, checkpoint=full, **KW)
check("gauntlet: a fixed-mode checkpoint's later games for a dropped cut don't count",
      same_results(ref, resumed2) and resumed2["dropped"] == ref["dropped"])
# play/draw: an independent replay of the baseline, seat by seat
from lorcana.cards import CardDB, parse_decklist
_db = CardDB(DB)
_a, _o = (parse_decklist(p, _db)[0] for p in (STRONG, FIELD[0]))
_won = [G._play(_a, _o, G.make_policy("greedy", 1, seed=2 * g + 1),
                G.make_policy("greedy", 1, seed=2 * g + 2), g, g % 2 == 0)
        for g in range(30)]
check("gauntlet: the baseline's play/draw split matches a replay by seat",
      fixed["seats"][(None, 0)] == [sum(_won[0::2]), 15, sum(_won[1::2]), 15],
      (fixed["seats"][(None, 0)], sum(_won[0::2]), sum(_won[1::2])))
check("gauntlet: a dropped cut's split covers its games up to the drop",
      all(ref["seats"][(c, 0)][1::2] == [10, 10]
          and ref["dropped_baseline_seats"][c][(None, 0)][1::2] == [10, 10]
          for c in CANDS))
rep = G.format_gauntlet(ref, ["opp"])
check("the report tags dropped cuts", rep.count("dropped at n=20") == 2)

done()
