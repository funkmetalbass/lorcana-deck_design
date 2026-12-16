#!/usr/bin/env python3
"""Golden decision traces: the refactor and speedup safety net.

Plays a fixed set of games and records, for every decision a policy makes,
the turn, the active player, the full legal_actions() list and the chosen
action, plus the game log and the final state. Each game is reduced to one
SHA-256 digest, stored in test/golden_traces.json. Any change that moves a
decision, a legal-action list, the RNG stream or the final state changes a
digest.

    python3 tools/golden_trace.py                  # check (exit 1 on a difference)
    python3 tools/golden_trace.py record           # re-record after an intended change
    python3 tools/golden_trace.py --only sets1-8   # games whose id matches a regex
    python3 tools/golden_trace.py --dump ID OUT    # write one game's full trace
    python3 tools/golden_trace.py --coverage       # which effects/conditions ran
    python3 tools/golden_trace.py --selfcheck 40   # tracing doesn't perturb play

The game set (see build_specs):
  meta       all 210 ordered pairings of the 15 Set 14 meta decks, greedy
  powerline  the 6 Powerline seed decks vs every meta deck, greedy
  mine       your decks (and the project's deck files) vs each other, greedy
  sets1-8    seeded random two-ink decks per set (1..8), from Sets 1-8
             together and from the whole Infinity pool, greedy
  sweep      the card pool dealt into two-ink decks so nearly every card is
             in some game: 4 deals of Sets 1-8, 2 of all of Infinity, greedy
  pod        3- and 4-player games: Format Coconut (with Coconut effects) and
             plain pods, greedy
  mcts       10 games with one MCTS seat at 40 iterations, covering locations,
             songs, shift, Boost, challenge-heavy decks and Sets 1-8 cards

Every deck is a frozen copy under test/decks/, so editing a deck in
meta_decks/, seeds/ or my_decks/ never changes the golden set. Results don't
depend on --workers. Run from anywhere; paths are relative to the repo root.

To find where a changed game first diverges: run `--dump ID a.txt` at the old
commit (e.g. in a git worktree) and at the new one, then diff the two files.
"""
import argparse
import glob
import hashlib
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DB_PATH = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
DECKS = os.path.join(ROOT, "test", "decks")
OUT_PATH = os.path.join(ROOT, "test", "golden_traces.json")
FORMAT_VERSION = 1

INKS = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]
MCTS_ITERS = 40


# ---------------------------------------------------------------------
# The game set
# ---------------------------------------------------------------------
def _rel(path):
    return os.path.relpath(path, ROOT)


def _decks(sub):
    return sorted(_rel(p) for p in glob.glob(os.path.join(DECKS, sub, "*.txt")))


def _short(path):
    return os.path.splitext(os.path.basename(path))[0].replace("set14meta_", "")


def build_specs():
    """Every game, as plain data. Order and seeds are fixed."""
    specs = []

    def two(gid, a, b, pols=("greedy", "greedy"), seed=0):
        specs.append({"id": gid, "kind": "2p", "decks": [a, b],
                      "pols": list(pols), "seed": seed})

    meta = _decks("meta")
    seeds = _decks("seeds")
    mine = _decks("mine")

    # meta: all ordered pairings
    k = 0
    for a in meta:
        for b in meta:
            if a != b:
                two(f"meta|{_short(a)}|{_short(b)}", a, b, seed=1000 + k)
                k += 1

    # powerline: each seed deck vs the field, seat alternating
    for i, s in enumerate(seeds):
        for j, m in enumerate(meta):
            a, b = (s, m) if (i + j) % 2 == 0 else (m, s)
            two(f"powerline|{_short(a)}|{_short(b)}", a, b, seed=2000 + 100 * i + j)

    # mine: each of your decks vs the next three (cyclic), seat alternating
    for i, a in enumerate(mine):
        for d in (1, 2, 3):
            b = mine[(i + d) % len(mine)]
            x, y = (a, b) if d % 2 else (b, a)
            two(f"mine|{_short(x)}|{_short(y)}", x, y, seed=3000 + 10 * i + d)

    # sets1-8: random two-ink decks
    groups = [(f"set{s}", [str(s)], 12) for s in range(1, 9)]
    groups += [("sets1-8", [str(s) for s in range(1, 9)], 24),
               ("infinity", None, 24)]
    for gi, (label, sets, n) in enumerate(groups):
        for i in range(n):
            seed = 4000 + 100 * gi + i
            ref = {"random": sets, "seed": seed}
            two(f"sets1-8|{label}|{i}", dict(ref, side=0), dict(ref, side=1),
                seed=seed)

    # sweep: the whole pool dealt into two-ink decks (see sweep_decks), so
    # nearly every card is in some golden game. Four deals of Sets 1-8, two
    # of the full Infinity pool; decks 0v1, 2v3, ...
    for label, sets, deals in (("1-8", [str(s) for s in range(1, 9)], 4),
                               ("all", None, 2)):
        for d in range(1, deals + 1):
            n = sweep_size(sets, d)
            ref = {"sweep": sets, "seed": d}
            for i in range(0, n - 1, 2):
                two(f"sweep|{label}|d{d}|{i // 2}", dict(ref, index=i),
                    dict(ref, index=i + 1), seed=7000 + 1000 * d + i
                    + (0 if sets is None else 500))

    # pod: Format Coconut with your four Coconut decks (every seating), the
    # Coconut test decks, and plain 3- and 4-player pods of meta decks.
    cocos = _decks("coconut-mine")
    fixtures = _decks("coconut-sparring")
    for s in range(3):
        for r in range(4):
            order = [cocos[(i + r) % 4] for i in range(4)]
            specs.append({"id": f"pod|coconut-mine|s{s}r{r}", "kind": "pod",
                          "decks": order, "pols": ["greedy"] * 4,
                          "seed": 5000 + 10 * s + r, "coconut": True})
    for r in range(4):
        order = [fixtures[(i + r) % 4] for i in range(4)]
        specs.append({"id": f"pod|coconut-fixtures|r{r}", "kind": "pod",
                      "decks": order, "pols": ["greedy"] * 4,
                      "seed": 5100 + r, "coconut": True})
    for i in range(6):
        n = 3 if i % 2 == 0 else 4
        order = [meta[(i * 5 + 3 * j) % len(meta)] for j in range(n)]
        specs.append({"id": f"pod|plain{n}|{i}", "kind": "pod", "decks": order,
                      "pols": ["greedy"] * n, "seed": 5200 + i, "coconut": False})

    # mcts: one MCTS seat (alternating) vs greedy
    def m(name):
        return next(p for p in meta + mine if _short(p) == name)
    mcts_pairs = [
        ("amber-steel_aggro", "emerald-steel_evasive"),           # challenges, evasive
        ("amethyst-steel_midrange", "amber-sapphire_princesses"),  # songs
        ("emerald-ruby_actions", "amethyst-emerald_retro"),       # actions, Tod
        ("amber-ruby_actions", "amethyst-steel_shere-khan"),      # shift
        ("amber-sapphire_detectives", "emerald-sapphire_mickey-and-minnie"),
        ("amber-emerald_circle", "amethyst-ruby_midrange"),       # Boost
        ("deck-A_ruby_steel_locations", "amethyst-steel_midrange"),  # locations
        ("project_deck-B_ruby_steel_infinity_locations",
         "project_deck-C_amethyst_sapphire_steel_tink_pingers_eternal"),  # Sets 1-8
    ]
    for i, (a, b) in enumerate(mcts_pairs):
        pols = ("mcts", "greedy") if i % 2 == 0 else ("greedy", "mcts")
        two(f"mcts|{a}|{b}", m(a), m(b), pols=pols, seed=6000 + i)
    for i in range(2):
        seed = 6100 + i
        ref = {"random": [str(s) for s in range(1, 9)], "seed": seed}
        pols = ("mcts", "greedy") if i % 2 == 0 else ("greedy", "mcts")
        two(f"mcts|sets1-8|{i}", dict(ref, side=0), dict(ref, side=1),
            pols=pols, seed=seed)
    return specs


def sweep_size(sets, seed):
    """Number of decks a sweep deal makes (needs the card DB in-process)."""
    if "db" not in _W:
        _init()
    return len(_sweep(sets, seed))


def spec_digest(specs):
    return hashlib.sha256(json.dumps(specs, sort_keys=True).encode()).hexdigest()


# ---------------------------------------------------------------------
# Worker side
# ---------------------------------------------------------------------
_W = {}


def _init(coverage=False):
    os.chdir(ROOT)
    from lorcana.cards import CardDB
    _W["db"] = CardDB(DB_PATH)
    with open(DB_PATH, encoding="utf-8") as f:
        _W["raw"] = json.load(f)
    _W["pools"] = {}
    _W["coverage"] = None
    if coverage:
        _W["coverage"] = _instrument()


def _instrument():
    """Count calls to every registered effect and condition. Wrapping the
    table values doesn't change behaviour (nothing compares them by
    identity), and this only runs with --coverage, never for record/check."""
    from lorcana import schema as S
    from lorcana.hand import HAND
    counts = {"effect": {}, "condition": {}, "hand": {}}

    def wrap(kind, key, fn):
        def w(*a, **kw):
            counts[kind][key] = counts[kind].get(key, 0) + 1
            return fn(*a, **kw)
        return w
    for k, fn in list(S._EFFECTS.items()):
        S._EFFECTS[k] = wrap("effect", k, fn)
    for k, fn in list(S._CONDITIONS.items()):
        S._CONDITIONS[k] = wrap("condition", k, fn)
    # hand-coded handlers (lorcana/hand/), keyed "hook[stage] card name"
    for hook, stages in HAND.items():
        for stage, table in stages.items():
            for name, fns in table.items():
                table[name] = [wrap("hand", f"{hook}[{stage}] {name}", f)
                               for f in fns]
    return counts


def _hand_keys():
    from lorcana.hand import HAND
    return {f"{hook}[{stage}] {name}" for hook, stages in HAND.items()
            for stage, table in stages.items() for name in table}


def _pool(sets):
    key = None if sets is None else tuple(sets)
    if key not in _W["pools"]:
        db, raw = _W["db"], _W["raw"]
        names = sorted(n for n, r in raw.items()
                       if sets is None or str(r.get("Set")) in sets)
        _W["pools"][key] = [db.get(n) for n in names if db.get(n)]
    return _W["pools"][key]


def build_random_deck(rng, pool, inks):
    """15 distinct cards of the two inks, 4 copies each (as tools/smoke_sets.py
    builds them). Copied here so changes to smoke_sets can't move the golden
    decks."""
    cards = [c for c in pool
             if all(i in inks for i in str(c.ink_type).split(";") if i.strip())]
    if len(cards) < 15:
        return None
    picks = rng.sample(cards, min(15, len(cards)))
    deck = []
    while len(deck) < 60:
        for c in picks:
            deck.append(c)
            if len(deck) == 60:
                break
    return deck


def _random_pair(sets, seed):
    pool = _pool(sets)
    r = random.Random(seed)
    while True:
        a = build_random_deck(r, pool, r.sample(INKS, 2))
        b = build_random_deck(r, pool, r.sample(INKS, 2))
        if a and b:
            return a, b


def sweep_decks(sets, seed):
    """Deal a card pool out into two-ink decks so that (nearly) every card is
    in some deck: shuffle each ink's single-ink cards, then cycle through the
    15 ink pairs taking 8 cards of the first ink and 7 of the second, with one
    dual-ink card of that pair (if any are left) in place of the last. Each
    deck is its 15 cards x 4, cut to 60. Leftovers (fewer than 8 of an ink)
    are dropped."""
    pool = _pool(sets)
    r = random.Random(seed)
    single = {i: [] for i in INKS}
    dual = {}
    for c in pool:
        inks = [i for i in str(c.ink_type).split(";") if i.strip()]
        if len(inks) == 1 and inks[0] in single:
            single[inks[0]].append(c)
        elif len(inks) == 2:
            dual.setdefault(tuple(sorted(inks)), []).append(c)
    for cards in single.values():
        r.shuffle(cards)
    for cards in dual.values():
        r.shuffle(cards)
    pairs = [(a, b) for i, a in enumerate(INKS) for b in INKS[i + 1:]]
    decks, k, idle = [], 0, 0
    while idle < len(pairs):
        a, b = pairs[k % len(pairs)]
        k += 1
        if len(single[a]) < 8 or len(single[b]) < 7:
            idle += 1
            continue
        idle = 0
        picks = [single[a].pop() for _ in range(8)] + [single[b].pop() for _ in range(7)]
        extra = dual.get((a, b), [])
        if extra:
            picks[-1] = extra.pop()
        decks.append((picks * 4)[:60])
    return decks


def _sweep(sets, seed):
    key = ("sweep", None if sets is None else tuple(sets), seed)
    if key not in _W["pools"]:
        _W["pools"][key] = sweep_decks(sets, seed)
    return _W["pools"][key]


def _deck(ref):
    from lorcana.cards import parse_decklist
    if isinstance(ref, dict) and "sweep" in ref:
        return _sweep(ref["sweep"], ref["seed"])[ref["index"]]
    if isinstance(ref, dict):
        return _random_pair(ref["random"], ref["seed"])[ref["side"]]
    cards, errs, _ = parse_decklist(ref, _W["db"])
    if errs:
        raise RuntimeError(f"{ref}: {errs}")
    return cards


def canon(x):
    s = repr(x)
    if " at 0x" in s or "object at" in s:
        raise RuntimeError(f"non-deterministic repr in trace: {s[:200]}")
    return s


def final_state(g):
    lines = [f"winner={g.winner} turn={g.turn} active={g.active}"
             f" alive={list(getattr(g, 'alive', []))}"
             f" eliminated={list(getattr(g, 'eliminated', []))}"]
    for p, pl in enumerate(g.players):
        lines.append(
            f"P{p} lore={pl.lore} ink={pl.ink_total}/{pl.ink_well}"
            f" drops={pl.ink_drops} deck={len(pl.deck)}"
            f" hand={[c.name for c in pl.hand]}"
            f" discard={[c.name for c in pl.discard]}"
            f" inked={sorted(c.name for c in pl.ink_cards)}")
    for uid in sorted(g.chars):
        ch = g.chars[uid]
        lines.append(f"char {uid} {ch.card.name} o={ch.owner} dmg={ch.damage}"
                     f" ex={ch.exerted} loc={ch.location}"
                     f" under={[c.name for c in ch.under]}"
                     f" boosted={[c.name for c in ch.boosted]}")
    for q in sorted(g.items):                  # player -> list of ItemInPlay
        for it in g.items[q]:
            lines.append(f"item {it.uid} {it.card.name} o={it.owner}"
                         f" ex={it.exerted} under={[c.name for c in it.under]}")
    for uid in sorted(g.locs):
        lc = g.locs[uid]
        lines.append(f"loc {uid} {lc.card.name} o={lc.owner} dmg={lc.damage}")
    return lines


def _traced(pol, sink):
    def policy(g, rng):
        legal = g.legal_actions()
        a = pol(g, rng)
        sink.append(f"T{g.turn} P{g.active} {canon(legal)} -> {canon(a)}")
        return a
    return policy


def play(spec, traced=True):
    """Play one spec. Returns (trace lines, log lines, final-state lines)."""
    from lorcana.cli import make_policy, run_game
    decks = [_deck(r) for r in spec["decks"]]
    trace, log = [], []
    pols = []
    for i, name in enumerate(spec["pols"]):
        pol = make_policy(name, MCTS_ITERS, seed=spec["seed"] * 10 + i)
        pols.append(_traced(pol, trace) if traced else pol)
    if spec["kind"] == "2p":
        g = run_game(decks[0], decks[1], pols[0], pols[1],
                     seed=spec["seed"], log=log)
    else:
        from lorcana import coconut
        from lorcana.analysis import pod
        cocos = None
        if spec["coconut"]:
            cocos = [coconut.coconut_for_deck(p, _W["db"])[0]
                     for p in spec["decks"]]
        g = pod.run_pod(decks, pols, seed=spec["seed"], coconuts=cocos,
                        lore_to_win=25 if spec["coconut"] else 20, log=log)
    return trace, log, final_state(g)


def digest(trace, log, final):
    h = hashlib.sha256()
    for part in (trace, log, final):
        h.update("\n".join(part).encode())
        h.update(b"\n\x00\n")
    return h.hexdigest()


def run_one(spec):
    trace, log, final = play(spec)
    played = sorted({ln.split(" -> ")[1] for ln in trace
                     if " -> ('play'," in ln or " -> ('shift'," in ln})
    head = final[0].split()
    return spec["id"], {
        "digest": digest(trace, log, final),
        "decisions": len(trace),
        "summary": " ".join(head[:2]) + " " + " ".join(
            ln.split()[1] for ln in final if ln.startswith("P")),
    }, played, _W["coverage"]


# ---------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------
def run_all(specs, workers, coverage=False):
    # Longest games first so the pool doesn't end on one MCTS straggler.
    order = sorted(specs, key=lambda s: "mcts" not in s["pols"])
    results, played, cov = {}, set(), None
    if workers <= 1:
        _init(coverage)
        it = map(run_one, order)
        pool = None
    else:
        pool = ProcessPoolExecutor(workers, initializer=_init, initargs=(coverage,))
        it = pool.map(run_one, order, chunksize=1)
    t0 = time.time()
    for n, (gid, res, pl, c) in enumerate(it, 1):
        results[gid] = res
        played.update(pl)
        if c is not None:
            cov = c if cov is None else {
                k: {x: cov[k].get(x, 0) + c[k].get(x, 0)
                    for x in set(cov[k]) | set(c[k])} for k in cov}
        if n % 50 == 0 or n == len(order):
            print(f"  {n}/{len(order)} games  {time.time() - t0:.0f}s",
                  file=sys.stderr)
    if pool:
        pool.shutdown()
    return results, played, cov


def overall(results):
    h = hashlib.sha256()
    for gid in sorted(results):
        h.update(f"{gid} {results[gid]['digest']}\n".encode())
    return h.hexdigest()


def report_coverage(cov, played, specs):
    from lorcana import schema as S
    from lorcana.schema import gate
    _init()
    raw = _W["raw"]
    # effect/condition types that some Sets 1-8 card's entries use
    old_cards = {n for n, r in raw.items() if str(r.get("Set", "")).isdigit()
                 and int(r["Set"]) <= 8}
    old_keys = gate.active_keys(old_cards)
    for kind, table in (("effect", S._EFFECTS), ("condition", S._CONDITIONS)):
        keys = set(table)
        hit = {k for k, v in (cov or {}).get(kind, {}).items() if v}
        lk = keys & old_keys
        print(f"{kind} types run: {len(hit & keys)}/{len(keys)}"
              f"  (used by Sets 1-8 cards: {len(hit & lk)}/{len(lk)})")
        print(f"  never run (only unit tests can catch a break here):\n    "
              + "\n    ".join(", ".join(sorted(keys - hit)[i:i + 6])
                              for i in range(0, len(keys - hit), 6)))
    keys = _hand_keys()
    hit = {k for k, v in (cov or {}).get("hand", {}).items() if v}
    print(f"hand-coded handlers run: {len(hit & keys)}/{len(keys)}")
    print("  never run (only unit tests can catch a break here):\n    "
          + "\n    ".join(sorted(keys - hit)))
    names = {re.match(r"\('(?:play|shift)', ['\"](.+?)['\"]", p).group(1)
             for p in played if re.match(r"\('(?:play|shift)', ['\"]", p)}
    old = {n for n in names if str(raw.get(n, {}).get("Set", "")).isdigit()
           and int(raw[n]["Set"]) <= 8}
    print(f"distinct cards played: {len(names)} (Sets 1-8: {len(old)})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", nargs="?", default="check", choices=["check", "record"])
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--only", default=None, help="regex on game ids")
    ap.add_argument("--dump", nargs=2, metavar=("ID", "OUT"))
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--selfcheck", type=int, metavar="N", default=0,
                    help="replay N games without tracing and compare logs")
    ap.add_argument("--file", default=OUT_PATH)
    args = ap.parse_args()

    specs = build_specs()
    if args.dump:
        gid, out = args.dump
        spec = next((s for s in specs if s["id"] == gid), None)
        if spec is None:
            sys.exit(f"no game {gid!r}")
        _init()
        trace, log, final = play(spec)
        with open(out, "w", encoding="utf-8") as f:
            f.write("\n".join(["# decisions"] + trace + ["# log"] + log
                              + ["# final"] + final) + "\n")
        print(f"wrote {out}: {len(trace)} decisions, digest {digest(trace, log, final)}")
        return

    if args.selfcheck:
        _init()
        bad = 0
        cheap = [s for s in specs if "mcts" not in s["pols"]]
        step = max(1, len(cheap) // args.selfcheck)
        sample = cheap[::step][:args.selfcheck]     # spread over every category
        for spec in sample:
            _, log1, fin1 = play(spec, traced=True)
            _, log2, fin2 = play(spec, traced=False)
            if (log1, fin1) != (log2, fin2):
                bad += 1
                print(f"PERTURBED {spec['id']}")
        print(f"selfcheck: {args.selfcheck - bad}/{args.selfcheck} games identical"
              " with and without tracing")
        sys.exit(1 if bad else 0)

    full = args.only is None and not args.coverage
    run = [s for s in specs if args.only is None or re.search(args.only, s["id"])]
    t0 = time.time()
    results, played, cov = run_all(run, args.workers, args.coverage)
    secs = time.time() - t0
    if args.coverage:
        report_coverage(cov, played, run)
        return

    if args.mode == "record":
        if not full:
            sys.exit("record needs the full game set (no --only / --coverage)")
        data = {"format": FORMAT_VERSION, "spec_digest": spec_digest(specs),
                "overall": overall(results), "games": results}
        with open(args.file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"recorded {len(results)} games in {secs:.0f}s; overall {data['overall'][:16]}")
        return

    with open(args.file, encoding="utf-8") as f:
        ref = json.load(f)
    if full and ref.get("spec_digest") != spec_digest(specs):
        print("WARNING: the game set changed since recording (build_specs or the "
              "fixture deck list); games not in the file are reported as new.")
    bad = []
    for gid in sorted(results):
        old = ref["games"].get(gid)
        if old is None or old["digest"] != results[gid]["digest"]:
            bad.append((gid, old, results[gid]))
    print(f"golden traces: {len(results) - len(bad)}/{len(results)} identical"
          f"  ({secs:.0f}s, {sum(r['decisions'] for r in results.values())} decisions)")
    for gid, old, new in bad[:20]:
        if old is None:
            print(f"  NEW   {gid}")
        else:
            print(f"  DIFF  {gid}\n        was: {old['decisions']} decisions, "
                  f"{old['summary']}\n        now: {new['decisions']} decisions, "
                  f"{new['summary']}")
    if len(bad) > 20:
        print(f"  ... and {len(bad) - 20} more")
    if bad:
        print("Find the first divergence: --dump ID at both commits, then diff.")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
