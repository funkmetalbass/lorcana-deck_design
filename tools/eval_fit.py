#!/usr/bin/env python3
"""Fit a learned MCTS evaluator from tools/eval_data.py files (branch short-rollout).

Model: P(viewer wins) = sigmoid(w . x), where x is lorcana/eval_features.py's
position (the viewer's features minus the opponent's). There's no intercept:
x is antisymmetric, so the model is consistent from both seats.

The weights are an L1-penalised logistic regression. The penalty drives
features that don't help predict the winner to exactly zero, which is the
paring-down step. A path of penalties is cross-validated with folds split by
game, since positions of one game are not independent:
  - "min": the penalty with the best held-out log loss
  - "1se": the strongest penalty within one standard error of that (fewer
    features, about as good; the default)

Deck strength: the winner depends on the matchup as well as the position,
and some features mostly tell which deck is which (items, Evasive, ...).
Without care they would earn weight for being in the stronger deck. So the fit
also has one strength term per deck (+1 for the viewer's deck, -1 for the
opponent's), with only a light ridge penalty. Those terms absorb the matchup, and they are left
out of the weights MCTS uses. --no-deck-terms turns them off.

Reports, from held-out games:
  - log loss and accuracy of the learned model, and of the stored basic and
    plan evaluator values (does the learned one predict better?);
  - the order in which features enter the path (an importance ranking);
  - the weights, both raw and per standard deviation.

Writes the chosen weights as JSON for mcts evaluator "learned:PATH".

    python3 tools/eval_fit.py runs/evaldata/*.jsonl --out lorcana/eval_weights.json

Needs numpy (pip install numpy); the engine itself does not.
"""
import argparse, glob, json, math, os, sys

try:
    import numpy as np
except ImportError:
    raise SystemExit("tools/eval_fit.py needs numpy: pip install numpy")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lorcana import eval_features as F  # noqa: E402


def load(paths, min_turn):
    X, y, grp, vb, vp, turn, dk = [], [], [], [], [], [], []
    games = skipped = 0
    for path in paths:
        hp = path + ".head.json"
        if not os.path.exists(hp):
            raise SystemExit(f"{path}: no {hp} next to it")
        head = json.load(open(hp))
        if head["features_version"] != F.FEATURES_VERSION \
                or head["features"] != list(F.FEATURES):
            raise SystemExit(f"{path}: features version {head['features_version']}, "
                             f"this code has {F.FEATURES_VERSION}")
        names = [os.path.basename(f) for f in head["field"]]
        for line in open(path):
            g = json.loads(line)
            if g["winner"] is None:            # turn cap with no winner
                skipped += 1
                continue
            games += 1
            gid = f"{path}:{g['id']}"
            lab = 1.0 if g["winner"] == 0 else 0.0
            for p in g["pos"]:
                if p["t"] < min_turn:
                    continue
                X.append([a - b for a, b in zip(p["f0"], p["f1"])])
                y.append(lab)
                grp.append(gid)
                vb.append(p["vb"])
                vp.append(p["vp"])
                turn.append(p["t"])
                dk.append((names[g["x"]], names[g["y"]]))
    if not X:
        raise SystemExit("no positions")
    return (np.array(X, float), np.array(y), grp, np.array(vb), np.array(vp),
            np.array(turn), dk, games, skipped)


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


RIDGE = 1e-3     # light L2 on the deck terms, so a few games can't blow them up


def fit(X, y, lam, w0=None, free=None, tol=1e-7, max_outer=60):
    """min  mean logloss(sigmoid(Xw), y) + lam * |w|_1  over the feature
    columns, + RIDGE/2 * w^2 over columns in the boolean mask `free` (the deck
    terms). Proximal Newton: each outer step forms the d x d weighted Gram
    matrix once and solves the L1 subproblem by coordinate descent, so a pass
    over the data costs one matrix product however many coordinates move."""
    n, d = X.shape
    free = np.zeros(d, bool) if free is None else free
    pen = np.where(free, 0.0, lam)
    rid = np.where(free, RIDGE, 0.0)
    w = np.zeros(d) if w0 is None else w0.copy()

    def objective(v):
        z = X @ v
        # mean log(1 + e^z) - y z, computed stably
        ll = np.mean(np.logaddexp(0.0, z) - y * z)
        return ll + np.sum(pen * np.abs(v)) + 0.5 * np.sum(rid * v * v)

    obj = objective(w)
    for _ in range(max_outer):
        p = sigmoid(X @ w)
        W = np.maximum(p * (1 - p), 1e-6)
        g = X.T @ (p - y) / n + rid * w
        H = (X * W[:, None]).T @ X / n + np.diag(rid)
        Hd = np.maximum(np.diag(H).copy(), 1e-12)
        # quadratic model in v: (g - H w).v + 1/2 v'Hv + pen.|v|
        b = g - H @ w
        v = w.copy()
        Hv = H @ v
        for _sweep in range(500):
            big = 0.0
            for j in range(d):
                r = b[j] + Hv[j] - H[j, j] * v[j]
                nv = -np.sign(r) * max(abs(r) - pen[j], 0.0) / Hd[j]
                dv = nv - v[j]
                if dv:
                    Hv += H[:, j] * dv
                    v[j] = nv
                    big = max(big, abs(dv))
            if big < 1e-10:
                break
        # backtracking on the true objective
        step, delta = 1.0, v - w
        while True:
            cand = w + step * delta
            co = objective(cand)
            if co <= obj + 1e-12 or step < 1e-4:
                break
            step *= 0.5
        moved = np.max(np.abs(cand - w))
        w, obj = cand, co
        if moved < tol:
            break
    return w


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="+", help="eval_data.py JSONL files (globs ok)")
    ap.add_argument("--out", help="write the chosen weights here (JSON)")
    ap.add_argument("--pick", choices=("1se", "min"), default="1se")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--path", type=int, default=30, help="penalties on the path")
    ap.add_argument("--min-turn", type=int, default=0,
                    help="skip positions before this turn")
    ap.add_argument("--no-deck-terms", action="store_true",
                    help="don't fit a strength term per deck")
    a = ap.parse_args()

    paths = sorted({p for f in a.files for p in glob.glob(f)})
    X, y, grp, vb, vp, turn, dk, games, skipped = load(paths, a.min_turn)
    n, d = X.shape
    print(f"{games} games ({skipped} without a winner skipped), {n} positions, "
          f"{d} features, from {len(paths)} file(s)")

    # scale by RMS (no centring: x must stay antisymmetric); drop constant columns
    scale = np.sqrt(np.mean(X ** 2, axis=0))
    live = scale > 1e-12
    for j in np.where(~live)[0]:
        print(f"  {F.FEATURES[j]}: always equal for both sides here; left out")
    scale[~live] = 1.0
    Xs = X / scale
    Xs[:, ~live] = 0.0
    # one free strength column per deck: +1 viewer's (seat 0's) deck, -1 the other's
    decks = sorted({x for pair in dk for x in pair}) if not a.no_deck_terms else []
    if decks:
        col = {name: i for i, name in enumerate(decks)}
        D = np.zeros((n, len(decks)))
        for r, (x0, x1) in enumerate(dk):
            D[r, col[x0]] += 1.0
            D[r, col[x1]] -= 1.0
        Xs = np.hstack([Xs, D])
    free = np.r_[np.zeros(d, bool), np.ones(len(decks), bool)]
    print(f"deck strength terms: {len(decks)} ({'off' if a.no_deck_terms else 'ridge-penalised'})")

    # folds by game
    games_ids = sorted(set(grp))
    rng = np.random.default_rng(0)
    order = rng.permutation(len(games_ids))
    fold_of = {games_ids[i]: k % a.folds for k, i in enumerate(order)}
    fold = np.array([fold_of[g] for g in grp])

    lam_max = float(np.max(np.abs(Xs[:, :d].T @ (0.5 - y))) / n)
    lams = lam_max * np.logspace(0, -4, a.path)

    # cross-validated path
    cv = np.zeros((a.path, a.folds))
    for k in range(a.folds):
        tr, te = fold != k, fold == k
        w = None
        for i, lam in enumerate(lams):
            w = fit(Xs[tr], y[tr], lam, w, free=free)
            cv[i, k] = logloss(sigmoid(Xs[te] @ w), y[te])
    mean = cv.mean(axis=1)
    se = cv.std(axis=1, ddof=1) / math.sqrt(a.folds)
    i_min = int(np.argmin(mean))
    i_1se = int(min(i for i in range(a.path) if mean[i] <= mean[i_min] + se[i_min]))

    # full-data path: entry order and the weights at each penalty
    path_w, w = [], None
    for lam in lams:
        w = fit(Xs, y, lam, w, free=free)
        path_w.append(w.copy())
    entry = {}
    for i, w in enumerate(path_w):
        for j in np.nonzero(w[:d])[0]:
            entry.setdefault(int(j), i)

    print("\npenalty path (held-out log loss by game folds; lower is better)")
    print(f"  {'penalty':>9}  {'features':>8}  {'log loss':>9}  {'+-':>6}")
    for i, lam in enumerate(lams):
        mark = " <- min" if i == i_min else (" <- 1se" if i == i_1se else "")
        print(f"  {lam:9.2e}  {int(np.count_nonzero(path_w[i][:d])):8d}  "
              f"{mean[i]:9.4f}  {se[i]:6.4f}{mark}")

    pick = i_1se if a.pick == "1se" else i_min
    w = path_w[pick]

    # held-out comparison with the hand-made evaluators, at the chosen penalty
    pred = np.zeros(n)          # features only: what MCTS will see
    pred_d = np.zeros(n)        # with the deck terms
    for k in range(a.folds):
        tr, te = fold != k, fold == k
        wk = fit(Xs[tr], y[tr], lams[pick], w, free=free)
        pred[te] = sigmoid(Xs[te, :d] @ wk[:d])
        pred_d[te] = sigmoid(Xs[te] @ wk)
    print("\nheld-out games: how well each evaluator predicts the winner")
    print(f"  {'':10} {'log loss':>9} {'accuracy':>9}")
    rows = [("learned", pred), ("plan", vp), ("basic", vb)]
    if decks:
        rows.insert(1, ("+ decks", pred_d))
    for name, p in rows:
        acc = float(np.mean((p > 0.5) == (y > 0.5)))
        print(f"  {name:10} {logloss(p, y):9.4f} {acc:9.3f}")
    print(f"  {'(coin)':10} {math.log(2):9.4f} {0.5:9.3f}")
    early, late = turn < np.median(turn), turn >= np.median(turn)
    for lab, m in (("early half of turns", early), ("late half", late)):
        print(f"  {lab}: learned {logloss(pred[m], y[m]):.4f}, "
              f"plan {logloss(vp[m], y[m]):.4f}, basic {logloss(vb[m], y[m]):.4f}")

    if decks:
        print("  (learned = the features alone, as MCTS uses them; + decks also"
              " knows both decks' strength terms)")
        strength = w[d:]
        print("\ndeck strength terms (logit; higher = stronger in this data):")
        for i in np.argsort(-strength):
            print(f"  {strength[i]:+7.3f}  {decks[i]}")
    w = w[:d]
    raw = w / scale
    print(f"\nweights at the '{a.pick}' penalty ({int(np.count_nonzero(w))} features kept), "
          "by size per standard deviation")
    print(f"  {'feature':22} {'per SD':>8} {'raw':>9}  entered at")
    for j in sorted(range(d), key=lambda j: -abs(w[j])):
        ent = entry.get(j)
        print(f"  {F.FEATURES[j]:22} {w[j]:8.3f} {raw[j]:9.4f}  "
              f"{'-' if ent is None else f'step {ent + 1}'}")
    print("\nfeature ranking (order of entry on the path):")
    print("  " + ", ".join(F.FEATURES[j] for j in sorted(entry, key=entry.get)))

    if a.out:
        out = {"version": F.FEATURES_VERSION,
               "weights": {F.FEATURES[j]: float(raw[j]) for j in range(d) if raw[j]},
               "pick": a.pick, "penalty": float(lams[pick]),
               "cv_logloss": float(mean[pick]), "games": games, "positions": n,
               "sources": paths}
        os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
        with open(a.out, "w") as fh:
            json.dump(out, fh, indent=1)
        print(f"\nwrote {a.out}: use it with eval=learned:{a.out}")


if __name__ == "__main__":
    main()
