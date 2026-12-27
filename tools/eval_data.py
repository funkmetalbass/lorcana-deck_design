#!/usr/bin/env python3
"""Collect training positions for a learned MCTS evaluator (branch short-rollout).

Plays MCTS-vs-MCTS games over random pairs of the meta decks, with no greedy
games. (Inside its search MCTS still uses greedy rollouts; every move of the
recorded games is an MCTS decision.) At the start of every turn, after the
draw and ready step, where short rollouts are scored, it records
lorcana/eval_features.py's features for both seats. The game's winner
labels the positions.

One JSON line per game in --out. Rerunning the same command resumes, game
ids are fixed by --seed, and running more --games later only adds games.
Running several machines with different --seed values writes separate files.
Feed them all to tools/eval_fit.py.

    python3 tools/eval_data.py --games 5000 --out runs/evaldata/s1.jsonl --seed 1

--spec is the MCTS setting for both seats (tools/mcts_ab.py's syntax). Give
it more than once to mix settings; each seat draws one at random per game.
"""
import argparse, json, multiprocessing as mp, os, random, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from lorcana.cards import CardDB, parse_decklist          # noqa: E402
from lorcana.engine import Game                          # noqa: E402
from lorcana.policies import default_mulligan            # noqa: E402
from lorcana import mcts, eval_features as F             # noqa: E402

DB = "card_lists/master_list-infinity.json"
TURN_CAP = 120
_W = {}


def parse_spec(s):
    out = {"cap": 25, "eval": "basic", "iters": 40}
    for part in filter(None, (p.strip() for p in s.split(","))):
        k, _, v = part.partition("=")
        if k.strip() not in out:
            raise SystemExit(f"unknown key {k!r} in {s!r} (cap, eval, iters)")
        out[k.strip()] = v.strip()
    out["cap"], out["iters"] = int(out["cap"]), int(out["iters"])
    mcts._resolve_evaluator(out["eval"])
    return out


def _load_decks(db, paths):
    decks = []
    for p in paths:
        deck, errs, _w = parse_decklist(p, db)
        if errs:
            raise SystemExit(f"{p}: {errs[0]}")
        decks.append(deck)
    return decks


def _init(db_path, paths):
    _W["decks"] = _load_decks(CardDB(db_path), paths)


def _round(v):
    return [round(x, 4) if isinstance(x, float) else x for x in v]


def _play(job):
    gid, x, y, seed, specs = job
    decks = _W["decks"]
    pols = [mcts.mcts_policy_factory(iterations=sp["iters"], seed=seed * 2 + i + 1,
                                     rollout_cap=sp["cap"], evaluator=sp["eval"])
            for i, sp in enumerate(specs)]
    g = Game(decks[x], decks[y], seed=seed)
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    rng = random.Random(seed)
    pos = []
    last = None
    t0 = time.process_time()
    while g.winner is None and g.turn < TURN_CAP:
        if g.turn != last:
            last = g.turn
            pos.append({"t": g.turn, "a": g.active,
                        "f0": _round(F.side_features(g, 0)),
                        "f1": _round(F.side_features(g, 1)),
                        "vb": round(mcts.evaluate(g, 0), 4),
                        "vp": round(mcts.evaluate_plan(g, 0), 4)})
        g.apply(pols[g.active](g, rng))
    return {"id": gid, "x": x, "y": y, "seed": seed,
            "specs": [mcts_spec_str(s) for s in specs],
            "winner": g.winner, "turns": g.turn,
            "lore": [g.players[0].lore, g.players[1].lore],
            "cpu": round(time.process_time() - t0, 2), "pos": pos}


def mcts_spec_str(sp):
    return f"cap={sp['cap']},eval={sp['eval']},iters={sp['iters']}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--games", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1,
                    help="fixes the deck pairs and game seeds; use a different "
                         "one on each machine")
    ap.add_argument("--spec", action="append",
                    help="MCTS setting (default cap=2,eval=plan,iters=40); repeat to mix")
    ap.add_argument("--field", default="test/decks/meta")
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    a = ap.parse_args()

    specs = [parse_spec(s) for s in (a.spec or ["cap=2,eval=plan,iters=40"])]
    paths = sorted(os.path.join(a.field, f) for f in os.listdir(a.field)
                   if f.endswith(".txt"))
    _load_decks(CardDB(DB), paths)                   # fail early on a bad deck

    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    head = {"features_version": F.FEATURES_VERSION, "features": list(F.FEATURES),
            "seed": a.seed, "specs": [mcts_spec_str(s) for s in specs],
            "field": paths}
    hp = a.out + ".head.json"
    if os.path.exists(hp):
        old = json.load(open(hp))
        if old != head:
            raise SystemExit(f"{a.out} was made with other settings or features; "
                             "use another --out")
    else:
        json.dump(head, open(hp, "w"), indent=1)

    done = set()
    if os.path.exists(a.out):
        for line in open(a.out):
            done.add(json.loads(line)["id"])
    jobs = []
    for gid in range(a.games):
        if gid in done:
            continue
        r = random.Random(f"{a.seed}:{gid}")
        x, y = r.sample(range(len(paths)), 2)
        jobs.append((gid, x, y, r.randrange(10**9),
                     [r.choice(specs), r.choice(specs)]))
    print(f"{a.games} games ({len(done)} done, {len(jobs)} to play), "
          f"{a.workers} workers; MCTS {', '.join(head['specs'])}", flush=True)
    t0 = time.time()
    npos = 0
    with open(a.out, "a") as fh, mp.Pool(a.workers, _init, (DB, paths)) as pool:
        for i, r in enumerate(pool.imap_unordered(_play, jobs), 1):
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
            fh.flush()
            npos += len(r["pos"])
            if i % 50 == 0 or i == len(jobs):
                el = time.time() - t0
                print(f"  {len(done) + i}/{a.games} games, {npos} positions, "
                      f"{el / 60:.1f} min, ETA {el / i * (len(jobs) - i) / 60:.0f} min",
                      flush=True)


if __name__ == "__main__":
    main()
