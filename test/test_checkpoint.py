"""Gauntlet checkpoint/resume regression test. Run: python3 test/test_checkpoint.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import os, sys
sys.path.insert(0, _ROOT)
from lorcana.analysis import gauntlet as G


CANDS = ["Winterspell", "John Silver - Greedy Treasure Seeker"]
KW = dict(games=8, iters=1, a_pol="greedy", b_pol="greedy", workers=1, seed0=0)

# reference: uninterrupted, no checkpoint
ref = G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
                     CANDS, checkpoint=None, **KW)

# crash midway, then resume from checkpoint
ckpath = "/tmp/_test_ckpt.jsonl"
if os.path.exists(ckpath):
    os.remove(ckpath)

orig = G._play
state = {"n": 0}
def crashing(*a, **k):
    state["n"] += 1
    if state["n"] > 9:
        raise RuntimeError("simulated crash")
    return orig(*a, **k)

G._play = crashing
crashed = False
try:
    G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
                   CANDS, checkpoint=ckpath, **KW)
except RuntimeError:
    crashed = True
G._play = orig
check("crash interrupted the run", crashed)
check("checkpoint file was written", os.path.exists(ckpath))

resumed = G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
                         CANDS, checkpoint=ckpath, **KW)
check("resumed baseline matches uninterrupted", resumed["baseline"] == ref["baseline"])
check("resumed cuts match uninterrupted", resumed["cut"] == ref["cut"])

# signature guard: different params must not reuse the checkpoint
import io
err = io.StringIO(); old = sys.stderr; sys.stderr = err
G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
               CANDS, checkpoint=ckpath, **{**KW, "games": 6})
sys.stderr = old
check("signature mismatch is detected", "does not match" in err.getvalue())

# resume=False starts fresh
G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
               CANDS, checkpoint=ckpath, resume=False, **KW)
check("no-resume produced a fresh valid file", os.path.exists(ckpath))

# a fully-completed checkpoint re-run skips everything and still matches
again = G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
                       CANDS, checkpoint=ckpath, **KW)
check("re-run of complete checkpoint matches", again["cut"] == ref["cut"])

# partial results are written mid-run and marked as incomplete
ppath = "/tmp/_test_partial.txt"
if os.path.exists(ppath):
    os.remove(ppath)
state2 = {"n": 0}
def crashing2(*a, **k):
    state2["n"] += 1
    if state2["n"] > 12:
        raise RuntimeError("simulated kill")
    return orig(*a, **k)
G._play = crashing2
try:
    G.run_gauntlet("card_lists/master_list-infinity.json", "sample:A", ["sample:B"],
                   CANDS, checkpoint=None, partial_out=ppath,
                   field_labels=["deckB"], **KW)
except RuntimeError:
    pass
G._play = orig
check("partial report written mid-run", os.path.exists(ppath))
if os.path.exists(ppath):
    body = open(ppath).read()
    check("partial report marked PARTIAL", "PARTIAL RESULTS" in body)
    check("partial report shows sample sizes", "n=" in body)
    check("partial report splits win rates by who went first",
          "play   draw" in body and "unavailable" not in body, body[:300])
    os.remove(ppath)

if os.path.exists(ckpath):
    os.remove(ckpath)

done()
