#!/usr/bin/env python3
"""Equal-time strength test between two MCTS settings (branch short-rollout).

Each side is a spec "cap=N,eval=NAME,iters=K":
    cap    rollout length in half-turns (default 25, today's search)
    eval   position evaluator: basic (default) or plan
    mistake  chance per decision of playing another move than the best
           (mcts.mistake_policy_factory; default 0), the deck search's
           weaker pilot
    iters  MCTS iterations per decision; "auto" (B only) picks the count that
           costs the same CPU time per decision as A, measured on sample
           positions first (--calib-* options)

Games are paired. For each pair of meta decks (X, Y) and one game seed:
    game 1: A plays X (goes first)  vs  B plays Y
    game 2: B plays X (goes first)  vs  A plays Y
Same seed, so both games deal the same shuffles; only the policies swap.
Each side plays each deck and seat equally often.

The report gives A's score (win = 1, draw = 0.5) with a 95% interval from the
per-pair scores, and the CPU time per searched decision each side really
used, which is the check that the time budget was equal.

    python3 tools/mcts_ab.py --a "cap=25,iters=40" --b "cap=2,iters=auto" \\
        --out runs/ab/cap2.jsonl --workers 2

--out is a JSONL checkpoint: rerunning the same command resumes it.
"""
import argparse, json, math, multiprocessing as mp, os, random, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from lorcana.cards import CardDB, parse_decklist          # noqa: E402
from lorcana.engine import Game                          # noqa: E402
from lorcana.policies import default_mulligan, greedy_policy  # noqa: E402
from lorcana import mcts                                 # noqa: E402

DB = "card_lists/master_list-infinity.json"
FIELD_DIR = "test/decks/meta"


def parse_spec(s):
    out = {"cap": 25, "eval": "basic", "iters": 40, "mistake": 0.0}
    for part in filter(None, (p.strip() for p in s.split(","))):
        k, _, v = part.partition("=")
        k = k.strip()
        if k not in out:
            raise SystemExit(f"unknown key {k!r} in {s!r} (cap, eval, iters, mistake)")
        out[k] = v.strip()
    out["cap"] = int(out["cap"])
    out["mistake"] = float(out["mistake"])
    if out["iters"] != "auto":
        out["iters"] = int(out["iters"])
    mcts._resolve_evaluator(out["eval"])
    return out


def spec_str(sp):
    return (f"cap={sp['cap']},eval={sp['eval']},iters={sp['iters']}"
            + (f",mistake={sp['mistake']:g}" if sp["mistake"] else ""))


# ---------------------------------------------------------------- workers ---
_W = {}


def _init(db_path, deck_paths):
    db = CardDB(db_path)
    _W["decks"] = _load_decks(db, deck_paths)


def _load_decks(db, paths):
    decks = []
    for p in paths:
        deck, errs, _warns = parse_decklist(p, db)
        if errs:
            raise SystemExit(f"{p}: {errs[0]}")
        decks.append(deck)
    return decks


class _Timed:
    """An MCTS policy that records its CPU time on searched decisions."""

    def __init__(self, sp, seed):
        if sp["mistake"]:
            self.pol = mcts.mistake_policy_factory(
                iterations=sp["iters"], seed=seed, mistake_rate=sp["mistake"],
                rollout_cap=sp["cap"], evaluator=sp["eval"])
        else:
            self.pol = mcts.mcts_policy_factory(iterations=sp["iters"], seed=seed,
                                                rollout_cap=sp["cap"],
                                                evaluator=sp["eval"])
        self.cpu = 0.0
        self.searched = 0

    def __call__(self, g, rng):
        forced = len(g.legal_actions()) == 1
        t = time.process_time()
        a = self.pol(g, rng)
        if not forced:
            self.cpu += time.process_time() - t
            self.searched += 1
        return a


def _play(job):
    """job: (pair, game_no, x, y, seed, a_first, spec_a, spec_b)."""
    pair, game_no, x, y, seed, a_first, sa, sb = job
    decks = _W["decks"]
    pa, pb = _Timed(sa, seed * 2 + 1), _Timed(sb, seed * 2 + 2)
    first, second = (pa, pb) if a_first else (pb, pa)
    g = Game(decks[x], decks[y], seed=seed)
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    rng = random.Random(seed)
    while g.winner is None and g.turn < 120:
        pol = first if g.active == 0 else second
        g.apply(pol(g, rng))
    w = g.winner
    if w is None and g.players[0].lore != g.players[1].lore:
        w = 0 if g.players[0].lore > g.players[1].lore else 1
    a_seat = 0 if a_first else 1
    score_a = 0.5 if w is None else (1.0 if w == a_seat else 0.0)
    return {"pair": pair, "game": game_no, "x": x, "y": y, "seed": seed,
            "a_first": a_first, "score_a": score_a, "turns": g.turn,
            "a_cpu": pa.cpu, "a_searched": pa.searched,
            "b_cpu": pb.cpu, "b_searched": pb.searched}


# ------------------------------------------------------------ calibration ---
def _sample_positions(decks, n, seed):
    """n mid-game positions with real choices, from greedy games over random
    pairings of the field."""
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        x, y = rng.sample(range(len(decks)), 2)
        g = Game(decks[x], decks[y], seed=rng.randrange(10**9))
        g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
        prng = random.Random(rng.randrange(10**9))
        want = sorted(rng.sample(range(4, 30), 3))
        while g.winner is None and g.turn < 60 and want:
            if g.turn >= want[0] and len(g.legal_actions()) > 2:
                out.append(g.clone())
                want.pop(0)
            g.apply(greedy_policy(g, prng))
    return out[:n]


def _cpu_per_iter(positions, sp, iters):
    t = time.process_time()
    for i, pos in enumerate(positions):
        mcts.search(pos, iterations=iters, rng=random.Random(i),
                    rollout_cap=sp["cap"], evaluator=sp["eval"])
    return (time.process_time() - t) / (len(positions) * iters)


def calibrate(decks, sa, sb, n, probe, seed):
    pos = _sample_positions(decks, n, seed)
    ma = _cpu_per_iter(pos, sa, probe)
    mb = _cpu_per_iter(pos, sb, probe)
    iters = max(1, round(sa["iters"] * ma / mb))
    print(f"calibration on {len(pos)} positions, {probe} iterations each: "
          f"A {ma * 1000:.2f} ms/iter, B {mb * 1000:.2f} ms/iter "
          f"-> B gets {iters} iterations for A's {sa['iters']}", flush=True)
    return iters


# ----------------------------------------------------------------- report ---
def report(rows, sa, sb, n_jobs):
    pairs = {}
    for r in rows:
        pairs.setdefault(r["pair"], []).append(r["score_a"])
    full = [sum(v) / 2 for v in pairs.values() if len(v) == 2]
    games = len(rows)
    score = sum(r["score_a"] for r in rows) / games if games else 0.0
    lines = [f"A = {spec_str(sa)}", f"B = {spec_str(sb)}",
             f"games: {games}/{n_jobs}  ({len(full)} complete pairs)"]
    if len(full) >= 2:
        m = sum(full) / len(full)
        sd = math.sqrt(sum((s - m) ** 2 for s in full) / (len(full) - 1))
        half = 1.96 * sd / math.sqrt(len(full))
        both = sum(1 for s in full if s == 1.0)
        none = sum(1 for s in full if s == 0.0)
        lines.append(f"A score: {m:.3f}  (95% interval {max(0, m - half):.3f} to "
                     f"{min(1, m + half):.3f}; "
                     f"0.500 = equal)")
        lines.append(f"pairs: A won both {both}, split {len(full) - both - none}, "
                     f"B won both {none}")
        if 0 < m < 1:
            lines.append(f"Elo difference (A - B): {-400 * math.log10(1 / m - 1):+.0f}")
    else:
        lines.append(f"A score: {score:.3f}")
    for side in ("a", "b"):
        cpu = sum(r[f"{side}_cpu"] for r in rows)
        n = sum(r[f"{side}_searched"] for r in rows)
        if n:
            lines.append(f"{side.upper()} CPU per searched decision: {cpu / n * 1000:.0f} ms "
                         f"({n} decisions)")
    lines.append(f"average game length: {sum(r['turns'] for r in rows) / max(1, games):.1f} half-turns")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--a", default="cap=25,eval=basic,iters=40")
    ap.add_argument("--b", required=True)
    ap.add_argument("--field", default=FIELD_DIR, help="folder of decklists")
    ap.add_argument("--pairs", type=int, default=0,
                    help="deck pairs to play (0 = every pair once)")
    ap.add_argument("--repeat", type=int, default=1,
                    help="play each pair this many times (new seeds)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--out", required=True, help="JSONL checkpoint / results")
    ap.add_argument("--calib-positions", type=int, default=24)
    ap.add_argument("--calib-iters", type=int, default=20)
    a = ap.parse_args()

    sa, sb = parse_spec(a.a), parse_spec(a.b)
    if sa["iters"] == "auto":
        raise SystemExit("A needs a fixed iteration count")
    paths = sorted(os.path.join(a.field, f) for f in os.listdir(a.field)
                   if f.endswith(".txt"))
    db = CardDB(DB)
    decks = _load_decks(db, paths)

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    head_path = a.out + ".head.json"
    if os.path.exists(head_path):
        head = json.load(open(head_path))
        if (head["a"], head["b_spec"], head["field"]) != (a.a, a.b, paths):
            raise SystemExit(f"{a.out} belongs to another test; use another --out")
        sb["iters"] = head["b_iters"]
        print(f"resuming: B iterations {sb['iters']} (from the checkpoint)")
    else:
        if sb["iters"] == "auto":
            sb["iters"] = calibrate(decks, sa, sb, a.calib_positions,
                                    a.calib_iters, a.seed + 99)
        json.dump({"a": a.a, "b_spec": a.b, "b_iters": sb["iters"],
                   "field": paths}, open(head_path, "w"))

    rng = random.Random(a.seed)
    all_pairs = [(x, y) for x in range(len(decks)) for y in range(x + 1, len(decks))]
    jobs = []
    for rep in range(a.repeat):
        pairs = list(all_pairs)
        rng.shuffle(pairs)
        if a.pairs:
            pairs = pairs[:a.pairs]
        for x, y in pairs:
            seed = rng.randrange(10**9)
            pid = len(jobs) // 2
            jobs.append((pid, 1, x, y, seed, True, sa, sb))
            jobs.append((pid, 2, x, y, seed, False, sa, sb))

    done = {}
    if os.path.exists(a.out):
        for line in open(a.out):
            r = json.loads(line)
            done[(r["pair"], r["game"])] = r
    todo = [j for j in jobs if (j[0], j[1]) not in done]
    print(f"{len(jobs)} games ({len(done)} done), {a.workers} workers; "
          f"A {spec_str(sa)}  B {spec_str(sb)}", flush=True)
    rows = [done[k] for k in sorted(done)]
    t0 = time.time()
    with open(a.out, "a") as fh, mp.Pool(a.workers, _init, (DB, paths)) as pool:
        for i, r in enumerate(pool.imap_unordered(_play, todo), 1):
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            rows.append(r)
            if i % 20 == 0 or i == len(todo):
                el = time.time() - t0
                s = sum(x["score_a"] for x in rows) / len(rows)
                print(f"  {len(rows)}/{len(jobs)} games  A {s:.3f}  "
                      f"{el / 60:.1f} min, ETA {el / i * (len(todo) - i) / 60:.0f} min",
                      flush=True)
    print()
    print(report(rows, sa, sb, len(jobs)))


if __name__ == "__main__":
    main()
