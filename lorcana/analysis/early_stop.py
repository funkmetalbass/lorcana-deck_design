"""Sequential early stopping: stop playing games for decks (field_eval) or
cuts (gauntlet) that are confidently worse than the leader.

Games are played in rounds of BATCH games per (deck, opponent). After each
round whose game count is a *look* (a multiple of BATCH, at least DROP_MIN and
below the full count), every active deck is compared with the leader on the
games played so far, and a deck that is confidently worse is dropped: it plays
no more games. Everything else plays the full count. Matchups are never
stopped on their own (that biases win rates upward and doesn't pick better
than simply playing fewer games; see claude/DECKBUILD_OPTIMIZATION_IDEAS.md).

The comparison is paired: game g against opponent j uses the same seed and
seat for every deck, so the per-game outcomes x_C[g], x_L[g] of two decks are
compared directly and their correlation shrinks the standard error. Per
opponent, one pseudo-pair (1, 0) and one (0, 1) is added before estimating, so
a 0/n or n/n record never looks certain:

    n' = n + 2,  a = (sum x_C + 1)/n',  b = (sum x_L + 1)/n'
    c  = sum(x_C * x_L)/n' - a*b
    var_j = (sC^2 a(1-a) + sL^2 b(1-b) - 2 sC sL c) / n'     (clamped at 0)
    SE = sqrt(sum_j var_j) / K                               (K opponents)

where sC, sL are the slopes of the score at a and b: 1 for a plain win rate;
for the robust score f(p) = p - L*max(0, T - p), 1 above the target and 1 + L
below it. The difference itself uses the plain win rates, so it matches the
reports.

z is Bonferroni-corrected over every comparison that could drop something
(decks or cuts x looks), so the chance of ever dropping the truly best deck,
or a cut that doesn't hurt, stays at most alpha.

Pure and free of I/O, so it can be unit tested and simulated.
"""
import math
from statistics import NormalDist

BATCH = 10          # games per (deck, opponent) per round
DROP_MIN = 20       # no decision before this many games per matchup
DROP_ALPHA = 0.05   # family-wise chance of a wrong drop
MARGIN = 0.0        # gauntlet: drop a cut when confident its mean delta < this


def looks(games, batch=BATCH, min_n=DROP_MIN):
    """The game counts at which decisions are made: multiples of batch, at
    least min_n and below games. looks(60, 10, 20) == [20, 30, 40, 50]."""
    return [n for n in range(batch, games, batch) if n >= min_n]


def z_for(alpha, tests):
    """One-sided Bonferroni critical value for `tests` comparisons."""
    return NormalDist().inv_cdf(1 - alpha / max(1, tests))


def robust_score(p, target, lam):
    """f(p) = p - lam * max(0, target - p): the per-matchup robust score."""
    return p - lam * max(0.0, target - p)


def paired_var(xc, xl, slope_c=1.0, slope_l=None):
    """Variance of (f(p_C) - f(p_L)) for one opponent from paired 0/1 outcome
    lists of equal length. slope_c / slope_l: callables p -> slope, or numbers.
    Uses one pseudo-pair (1,0) and one (0,1)."""
    n = len(xc)
    assert len(xl) == n
    m = n + 2
    a = (sum(xc) + 1) / m
    b = (sum(xl) + 1) / m
    c = sum(u * v for u, v in zip(xc, xl)) / m - a * b
    sc = slope_c(a) if callable(slope_c) else slope_c
    sl_ = slope_c if slope_l is None else slope_l
    sl = sl_(b) if callable(sl_) else sl_
    var = (sc * sc * a * (1 - a) + sl * sl * b * (1 - b) - 2 * sc * sl * c) / m
    return max(0.0, var)


def robust_diff(outs_c, outs_l, target, lam):
    """R_C - R_L and its paired SE. outs_x[j] = 0/1 outcomes vs opponent j,
    paired by index. R = mean over opponents of robust_score(win rate)."""
    k = len(outs_c)
    slope = (lambda p: 1.0 if p >= target else 1.0 + lam)
    diff = sum(robust_score(sum(xc) / len(xc), target, lam)
               - robust_score(sum(xl) / len(xl), target, lam)
               for xc, xl in zip(outs_c, outs_l)) / k
    var = sum(paired_var(xc, xl, slope, slope) for xc, xl in zip(outs_c, outs_l))
    return diff, math.sqrt(var) / k


def mean_delta(outs_c, outs_b):
    """mean over opponents of (win rate C - win rate baseline), and its paired
    SE (both slopes 1)."""
    k = len(outs_c)
    diff = sum(sum(xc) / len(xc) - sum(xb) / len(xb)
               for xc, xb in zip(outs_c, outs_b)) / k
    var = sum(paired_var(xc, xb, 1.0, 1.0) for xc, xb in zip(outs_c, outs_b))
    return diff, math.sqrt(var) / k


class FieldStopper:
    """field_eval: drop a deck once confidently behind the leader.

    decks: number of decks at the start (D). eligible: the deck indices the
    leader is chosen from (--best-among; None = all). Any active deck other
    than the leader can be dropped, reference decks included. z uses
    (D - 1) * (number of looks) comparisons."""

    def __init__(self, decks, games, target, lam, alpha=DROP_ALPHA,
                 batch=BATCH, min_n=DROP_MIN, eligible=None):
        self.D = decks
        self.target, self.lam = target, lam
        self.looks = looks(games, batch, min_n)
        self.z = z_for(alpha, (decks - 1) * len(self.looks))
        self.eligible = None if eligible is None else set(eligible)
        self.active = set(range(decks))
        self.dropped = {}       # deck -> (n, leader, diff, se)

    def score(self, outs):
        return sum(robust_score(sum(x) / len(x), self.target, self.lam)
                   for x in outs) / len(outs)

    def decide(self, n, outs):
        """outs[d][j] = the first n outcomes of active deck d vs opponent j.
        Returns the decks dropped at this look (also recorded in .dropped)."""
        if n not in self.looks or len(self.active) < 2:
            return []
        pool = [d for d in sorted(self.active)
                if self.eligible is None or d in self.eligible]
        if not pool:
            return []
        leader = max(pool, key=lambda d: (self.score(outs[d]), -d))
        out = []
        for d in sorted(self.active):
            if d == leader:
                continue
            diff, se = robust_diff(outs[d], outs[leader], self.target, self.lam)
            if diff + self.z * se < 0:
                self.dropped[d] = (n, leader, diff, se)
                out.append(d)
        self.active -= set(out)
        return out


class GauntletStopper:
    """gauntlet: drop a cut once confident that cutting the card hurts on
    average (mean delta vs the baseline deck < margin). The baseline is never
    dropped. z uses (candidates) * (number of looks) comparisons."""

    def __init__(self, candidates, games, alpha=DROP_ALPHA, margin=MARGIN,
                 batch=BATCH, min_n=DROP_MIN):
        self.candidates = list(candidates)
        self.margin = margin
        self.looks = looks(games, batch, min_n)
        self.z = z_for(alpha, len(self.candidates) * len(self.looks))
        self.active = set(self.candidates)
        self.dropped = {}       # cut -> (n, mean_delta, se)

    def decide(self, n, outs):
        """outs[config][j] = the first n outcomes (config None = baseline).
        Returns the cuts dropped at this look (also recorded in .dropped)."""
        if n not in self.looks:
            return []
        out = []
        for c in self.candidates:
            if c not in self.active:
                continue
            diff, se = mean_delta(outs[c], outs[None])
            if diff + self.z * se < self.margin:
                self.dropped[c] = (n, diff, se)
                out.append(c)
        self.active -= set(out)
        return out
