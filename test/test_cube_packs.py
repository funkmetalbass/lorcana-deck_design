"""The cube pack builder (tools/cube_packs.py). Run: python3 test/test_cube_packs.py"""

import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_sys.path.insert(0, _os.path.join(_ROOT, "tools"))
_os.chdir(_ROOT)
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import json
import random
import types
import cube_packs as CP

themes, infos = CP.setup(types.SimpleNamespace(cmd="test", cube=CP.PACKS))
byname = {c.name: c for c in CP.load_pool(CP.CardDB(CP.DB))}

# --- shift targets -----------------------------------------------------------
kida = infos["Kida - Crystal Scion"]
check("a cheaper same-name character is a base", "Kida - Guardian of the Path" in kida.bases)
check("a card is never its own base", kida.name not in kida.bases)
check("another name is not a base", "Belle - Strange but Special" not in kida.bases)
check("bases always cost less than the shift card",
      all(byname[b].cost < byname[x.name].cost for x in infos.values() for b in x.bases))
baymax = infos["Baymax - Giant Robot"]
check("Universal Shift goes onto any cheaper character", "Belle - Strange but Special" in baymax.bases)

two = sorted(kida.bases)[:2]
check("one base is not enough", not CP.shift_ok(kida, {kida.name, two[0]}))
check("two bases are enough", CP.shift_ok(kida, {kida.name, *two}))
filler = [x.name for x in infos.values()
          if x.ink == "Sapphire" and not x.shift and x.inkable and x.name not in kida.bases][:14]
hard, _ = CP.problems([kida.name] + filler, "Sapphire / Items", infos)
check("a pack with a stranded shift card fails hard", any("shift" in m for _, m in hard), hard)
hard, _ = CP.problems([kida.name, *two] + filler[:12], "Sapphire / Items", infos)
check("the same pack with two bases passes", not any("shift" in m for _, m in hard), hard)

# --- the random decks ----------------------------------------------------------
tasks = CP.random_tasks(20000, 1, 48)
check("no pack is in both decks, or twice in one",
      all(len(set(a) | set(b)) == 6 for a, b, _, _ in tasks))
check("each matchup is played from both seats",
      all(x[:3] == y[:3] and x[3] != y[3] for x, y in zip(tasks[::2], tasks[1::2])))
one_ink = sum(len({i // 8 for i in a}) == 1 for a, _, _, _ in tasks) / len(tasks)
check("fully random: about 1.9% of decks are one ink", abs(one_ink - 336 / 17296) < 0.005, one_ink)

# --- the fit finds planted strengths ----------------------------------------------
rng = random.Random(5)
true = [rng.gauss(0, 4) for _ in range(48)]
m = sum(true) / 48
true = [t - m for t in true]
res = [(a, b, f, int(rng.random() < 0.5 + (0.05 if f else -0.05)
                     + (sum(true[i] for i in a) - sum(true[i] for i in b)) / 100)) for a, b, _, f in
       CP.random_tasks(60000, 2, 48)]
eff, se, seat = CP.fit_packs(res, 48)
rms = (sum((e - t) ** 2 for e, t in zip(eff, true)) / 48) ** 0.5
check("fit_packs recovers planted pack strengths to within its SE", rms < 1.4 * se, (rms, se))
check("fit_packs recovers the going-first edge", abs(seat - 5) < 1, seat)

few, _, _ = CP.fit_packs(res[:4], 48)
check("fit_packs copes with packs that were never drawn", len(few) == 48 and max(map(abs, few)) < 60)

# --- the saved cube -------------------------------------------------------------------
if _os.path.exists(CP.PACKS):
    cube = json.load(open(CP.PACKS))["packs"]
    allc = [n for p in cube.values() for n in p]
    check("cube: 63 packs, 945 different cards", len(cube) == 63 and len(set(allc)) == len(allc) == 945)
    check("cube: 8 packs per ink and one per pair",
          all(sum(CP.group_of(k) == i for k in cube) == 8 for i in CP.INKS)
          and sorted(k for k in map(CP.group_of, cube) if k in CP.PAIRS) == sorted(CP.PAIRS))
    mix = {k: {kind: sum(infos[n].ink == kind for n in p) for kind in CP.quota(CP.group_of(k))}
           for k, p in cube.items()}
    check("cube: 15 of one ink, or 5 + 5 + 5", all(v == CP.quota(CP.group_of(k)) for k, v in mix.items()), mix)
    bad = [m for k, p in cube.items() for m in CP.problems(p, k, infos)[0]]
    check("cube: no hard rule broken (shift bases, uninkables)", not bad, bad)

done()
