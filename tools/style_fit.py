#!/usr/bin/env python3
"""Fit a style (lorcana/style.py) to someone's logged games.

    python3 tools/style_fit.py test/logs/game0*.log --name my-style

For each GAME.log it reads GAME.deck.txt (their deck) and GAME.meta.txt (the
opponent's). It writes styles/NAME.json, and prints how well the model predicts
games it wasn't fitted on (each game is held out in turn), next to the engine
alone and the random-mistake pilot. Run it again whenever there are new logs.

When inking before or after a move makes no difference (no new cards seen, no
card that looks at the inkwell), both orders count as what they did.

--iters is the pilot's own search per decision. The weights belong to that
search, so the pilot always uses it. Rollouts are 2 half-turns scored by the
learned evaluator.
"""
import argparse
import collections
import json
import math
import multiprocessing as mp
import os
import random
import re
import sys

import numpy as np
from scipy.optimize import minimize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lorcana import mcts, style as S  # noqa: E402
from lorcana.cards import CardDB, parse_decklist  # noqa: E402
from lorcana.review import decisions as D, logparse  # noqa: E402

CARDS = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
SEARCH = {"rollout_cap": 2, "evaluator": "learned"}


def read_game(job):
    """One log -> (name, [per decision: (turn, event kind, [replicate])], misses,
    undone, opening hand). A replicate is (X, chosen mask, engine's pick,
    visit shares) from one search."""
    path, me, iters, reps, seed = job
    db = CardDB(CARDS)
    base = re.sub(r"\.log$", "", path)
    mine = parse_decklist(base + ".deck.txt", db)[0]
    opp = parse_decklist(base + ".meta.txt", db)[0]
    text = open(path, encoding="utf-8").read()
    ds, missed, undone = D.decisions(text, me, db, mine, opp, worlds=reps, seed=seed)
    out = []
    for n, d in enumerate(ds):
        rr = []
        for r, g in enumerate(d.worlds):
            legal = g.legal_actions()
            chosen = d.matches(g, legal)
            if not chosen:
                continue
            sigs = S.groups(g, legal)
            if len(sigs) < 2:
                continue
            _, ranked = mcts.search(g, iterations=iters,
                                    rng=random.Random(f"{seed}:{path}:{n}:{r}"), **SEARCH)
            fs, st = S.features(g, sigs), S.search_terms(sigs, ranked)
            X = np.zeros((len(sigs), len(S.TERMS)))
            for i, s in enumerate(sigs):
                X[i, 0], X[i, 1] = st[s][0], st[s][1]
                for k, v in fs[s].items():
                    X[i, S.TERMS.index(k)] = v
            y = np.array([any(a in chosen for a in acts) for acts in sigs.values()])
            vis = {a: k for a, k, _ in ranked}
            share = np.array([sum(vis.get(a, 0) for a in acts) for acts in sigs.values()], float)
            eng = np.array([ranked[0][0] in acts for acts in sigs.values()])
            rr.append((X, y, eng, share / share.sum()))
        if rr:
            out.append((d.my_turn, d.event[0], rr))
    ev, _ = logparse.parse(text, name_ok=lambda n: db.get(n) is not None)
    hand = next((e[2] for e, _, _ in ev if e[0] == "hand" and e[1] == me), None)
    back = next((e[2] for e, _, _ in ev if e[0] == "mulligan" and e[1] == me), [])
    opening = None
    if hand and not isinstance(back, int):
        left = collections.Counter(back)
        opening = []
        for nm in hand:
            c = db.get(nm)
            opening.append((c.cost, bool(c.inkable), nm, left[nm] > 0))
            left[nm] -= 1
    return os.path.basename(base), out, deck_group(mine), missed, undone, opening


def deck_group(deck):
    """What same_deck() compares: the names in the list."""
    return frozenset(c.name for c in deck)


def same_deck(sets, share=0.4):
    """A label per decklist: lists sharing `share` of their names (with the
    first list of a group) are versions of one deck."""
    heads, out = [], []
    for s in sets:
        for i, h in enumerate(heads):
            if len(s & h) >= share * min(len(s), len(h)):
                out.append(i)
                break
        else:
            heads.append(s)
            out.append(len(heads) - 1)
    return out


def loglik(w, reps):
    """Mean over replicates of log P(what they did), and its gradient."""
    ll, gr = 0.0, np.zeros_like(w)
    for X, y, _, _ in reps:
        z = X @ w
        z -= z.max()
        p = np.exp(z)
        p /= p.sum()
        py = p[y].sum()
        ll += math.log(max(py, 1e-12))
        gr += (p[y] / max(py, 1e-12)) @ X[y] - p @ X
    return ll / len(reps), gr / len(reps)


def fit(games, l2, terms, positive=(0, 1)):
    """Ridge-penalised weights over `terms` (column numbers)."""
    data = [r for g in games for _, _, r in g]
    keep = np.array(terms)

    def f(v):
        w = np.zeros(len(S.TERMS))
        w[keep] = v
        ll, gr = 0.0, np.zeros(len(S.TERMS))
        for r in data:
            a, b = loglik(w, r)
            ll += a
            gr += b
        pen = np.where(np.isin(keep, positive), 0.1, 1.0) * l2
        return -ll + 0.5 * float(pen @ (v * v)), -gr[keep] + pen * v

    bounds = [(0, None) if k in positive else (None, None) for k in keep]
    r = minimize(f, np.zeros(len(keep)), jac=True, method="L-BFGS-B", bounds=bounds)
    w = np.zeros(len(S.TERMS))
    w[keep] = r.x
    return w


def held_out(games, l2, terms, decks=None):
    """Per game: [log P] for each decision, fitted on the other games (with
    decks, on the games played with other decks)."""
    out = []
    for i, g in enumerate(games):
        w = fit([h for j, h in enumerate(games)
                 if j != i and (decks is None or decks[j] != decks[i])], l2, terms)
        out.append([(loglik(w, r)[0], top1(w, r)) for _, _, r in g])
    return out


def top1(w, reps):
    return float(np.mean([y[np.argmax(X @ w)] for X, y, _, _ in reps]))


def mistake_ll(rate, reps):
    """log P under the random-mistake pilot: its favourite with chance
    1 - rate, else another option by visit share. A move it would never make
    counts as a 1-in-1000 event, or one stray move would sink it entirely."""
    v = 0.0
    for _X, y, eng, sh in reps:
        alt = np.where(eng, 0.0, sh)
        alt = alt / alt.sum() if alt.sum() else alt
        p = (1 - rate) * eng + rate * alt
        v += math.log(max(1e-3, p[y].sum()))
    return v / len(reps)


def fit_mulligan(openings):
    """(1) how often a hand with no 1-cost card goes back whole; (2) for the
    other hands, a small ridge logistic model of which cards go back."""
    whole = [all(b for *_, b in h) for h in openings if min(c for c, *_ in h) > 1]
    rest = [h for h in openings
            if not (min(c for c, *_ in h) > 1 and all(b for *_, b in h))]
    X, y = [], []
    for h in rest:
        seen = set()
        for cost, inkable, nm, back in h:
            X.append((1.0, cost - 3, not inkable, nm in seen))
            y.append(back)
            seen.add(nm)
    X, y = np.array(X, float), np.array(y, float)

    def f(w):
        z = X @ w
        p = 1 / (1 + np.exp(-z))
        return (np.logaddexp(0, z) - y * z).sum() + 0.5 * (w[1:] @ w[1:]), \
            X.T @ (p - y) + np.r_[0, w[1:]]

    w = minimize(f, np.zeros(4), jac=True, method="BFGS").x
    # one pseudo-hand each way keeps a small sample off 0 and 1
    return {"all_without_one_drop": round((sum(whole) + 1) / (len(whole) + 2), 3),
            "base": round(float(w[0]), 3), "cost": round(float(w[1]), 3),
            "not_inkable": round(float(w[2]), 3), "extra_copy": round(float(w[3]), 3)}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--name", required=True)
    ap.add_argument("--me", default="Player 1")
    ap.add_argument("--iters", type=int, default=100)
    ap.add_argument("--reps", type=int, default=3,
                    help="searches per decision (their noise is part of the pilot)")
    ap.add_argument("--l2", type=float, nargs="+", default=[0.3, 1, 3, 10, 30])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    jobs = [(p, args.me, args.iters, args.reps, args.seed) for p in sorted(args.logs)
            if os.path.getsize(p) > 200]
    for p in args.logs:
        if os.path.getsize(p) <= 200:
            print(f"skipped {p}: no game in it")
    with mp.get_context("fork").Pool(args.workers) as pool:
        got = pool.map(read_game, jobs, chunksize=1)
    games = [g for _, g, *_ in got]
    n = sum(len(g) for g in games)
    print(f"{len(games)} games, {n} decisions, "
          f"{sum(len(m) for _, _, _, m, *_ in got)} actions not matched, "
          f"{sum(len(u) for *_, u, _ in got)} taken-back moves removed; "
          f"{args.iters} iterations")

    full = list(range(len(S.TERMS)))
    eng = [0, 1]
    base = [r for g in games for _, _, r in g]
    uni = np.mean([np.mean([math.log(y.sum() / len(y)) for _, y, _, _ in r]) for r in base])
    e1 = np.mean([np.mean([y[e].any() for _, y, e, _ in r]) for r in base])
    rates = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]
    mis = {q: np.mean([mistake_ll(q, r) for r in base]) for q in rates}
    q = max(mis, key=mis.get)
    print(f"\nHeld-out prediction (log P per decision, higher is better; top-1 match)")
    print(f"  any legal move            {uni:7.3f}")
    print(f"  random-mistake pilot      {mis[q]:7.3f}   {e1:5.1%}   (best rate {q})")
    res = {}
    for nm, terms in (("search only", eng), ("search + habits", full)):
        best = None
        for l2 in args.l2:
            h = held_out(games, l2, terms)
            ll = np.mean([a for g in h for a, _ in g])
            if best is None or ll > best[0]:
                best = (ll, l2, h)
        ll, l2, h = best
        res[nm] = best
        print(f"  {nm:24s}  {ll:7.3f}   {np.mean([t for g in h for _, t in g]):5.1%}   (l2 {l2:g})")
    diff = [np.sum([a - b for (a, _), (b, _) in zip(x, y)]) for x, y in
            zip(res["search + habits"][2], res["search only"][2])]
    rng = np.random.default_rng(0)
    cnt = np.array([len(g) for g in games])
    bs = []
    for _ in range(4000):
        i = rng.integers(0, len(games), len(games))
        bs.append(np.sum(np.array(diff)[i]) / cnt[i].sum())
    print(f"  habits add {np.sum(diff) / n:+.3f} per decision "
          f"(95% interval {np.percentile(bs, 2.5):+.3f} to {np.percentile(bs, 97.5):+.3f}); "
          f"better in {sum(d > 0 for d in diff)} of {len(diff)} games")

    l2 = res["search + habits"][1]
    decks = same_deck([k for _, _, k, *_ in got])
    if len(set(decks)) > 1:
        print("\nOn a deck it wasn't fitted on (all games of that deck held out):")
        a = held_out(games, l2, full, decks)
        b = held_out(games, res["search only"][1], eng, decks)
        for d in sorted(set(decks)):
            ix = [i for i, x in enumerate(decks) if x == d]
            m = lambda h: np.mean([v for i in ix for v, _ in h[i]])    # noqa: E731
            print(f"  {got[ix[0]][0]}..{got[ix[-1]][0]} ({len(ix)} games)  "
                  f"search only {m(b):7.3f}   search + habits {m(a):7.3f}")
    w = fit(games, l2, full)
    openings = [o for *_, o in got if o]
    spec = {
        "version": S.VERSION, "name": args.name,
        "search": {"iterations": args.iters, **SEARCH},
        "weights": {k: round(float(v), 4) for k, v in zip(S.TERMS, w)},
        "mulligan": fit_mulligan(openings),
        "fit": {"games": [nm for nm, *_ in got], "decisions": n, "l2": l2,
                "held_out_log_p": round(float(res["search + habits"][0]), 4),
                "search_only_log_p": round(float(res["search only"][0]), 4)},
    }
    out = args.out or os.path.join(ROOT, "styles", args.name + ".json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2)
        f.write("\n")
    print(f"\nweights (most influential habits first):")
    use = {k: sum(abs(X[:, i]).sum() > 0 for g in games for *_, r in g for X, *_ in r[:1])
           for i, k in enumerate(S.TERMS)}
    for k, v in sorted(spec["weights"].items(), key=lambda t: -abs(t[1])):
        print(f"  {k:24s} {v:+.2f}   in {use[k]} decisions")
    print("mulligan", spec["mulligan"])
    print("wrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    main()
