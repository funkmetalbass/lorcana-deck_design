#!/usr/bin/env python3
"""Build and balance a cube of 15-card packs: 48 single-ink packs (8 per ink) and
15 dual-ink packs, one per ink pair, with 5 cards of each ink and 5 dual-ink cards.
945 different cards in all.

Each player takes 3 random packs and plays the 45 cards. See cube/themes.json
for the themes, and the rules in `class Rules` below.

    python3 tools/cube_packs.py rate-cards  --games 200000     # -> cube/card_ratings.json
    python3 tools/cube_packs.py rate-duals  --games 40000      # adds dual-ink cards to it
    python3 tools/cube_packs.py build                          # -> cube/packs.json
    python3 tools/cube_packs.py add-duals                      # (re)build only the dual-ink packs
    python3 tools/cube_packs.py balance --rounds 5 --games 40000
    python3 tools/cube_packs.py report  --games 200000         # packs, pairs, real matchups
    python3 tools/cube_packs.py check                          # exit 1 if a pack breaks a hard rule
    python3 tools/cube_packs.py export --out cube/packs        # one decklist file per pack

--pool FILE (rate-cards and build) limits the cube to the cards in a decklist, e.g. ones you
own. --policy mcts --iters N (balance, report) uses the stronger, slower AI.
Packs are drawn fully at random: all three may share an ink.
"""
import argparse
import hashlib
import json
import math
import os
import random
import re
import sys
import time
import traceback
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lorcana import abilities as A                         # noqa: E402
from lorcana.analysis.gauntlet import _play                # noqa: E402
from lorcana.cards import CardDB, parse_decklist           # noqa: E402
from lorcana.runner import make_policy                     # noqa: E402
from lorcana.schema import statics as S                    # noqa: E402

DB = os.path.join(ROOT, "card_lists/master_list-infinity.json")
THEMES = os.path.join(ROOT, "cube/themes.json")
RATINGS = os.path.join(ROOT, "cube/card_ratings.json")
PACKS = os.path.join(ROOT, "cube/packs.json")
INKS = ("Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel")
PAIRS = tuple(f"{a} + {b}" for i, a in enumerate(INKS) for b in INKS[i + 1:])


def group_of(key):
    """A pack key is "Amber / Songs" or "Amber + Ruby / Racers"; this is the part before " / "."""
    return key.split(" / ")[0]


def quota(group):
    """Cards of each kind in a pack: {"Amber": 15}, or 5 + 5 + 5 for a pair."""
    if group in INKS:
        return {group: Rules.PACK}
    a, b = group.split(" + ")
    return {a: 5, b: 5, group: 5}


class Rules:
    PACK = 15
    SHIFT_TARGETS = 2             # a shift card needs this many cheaper bases in its pack
    MAX_SHIFT = 3                 # shift cards per pack
    CURVE = (4, 4, 3, 2, 2)       # cost 1-2, 3, 4, 5, 6+
    MAX_UNINKABLE = 3
    CHARACTERS = (8, 12)
    MIN_INTERACTION = 2
    MIN_DRAW = 1
    MIN_PAYOFF = 3
    MIN_ON_THEME = 9              # payoff or enabler
    MIN_TYPES = {"action": 1, "item": 1, "location": 1}   # in every pack, so in every deck
    MIN_SUPPLY = 3                # a card that needs songs/Pirates/... needs this many others


# --- card facts ---------------------------------------------------------------
def rules_text(card):
    """Rules text without reminder text or ability names."""
    t = re.sub(r"\([^()]*\)", " ", card.text)
    return re.sub(r"\[[^\]]*\]", " ", t)


INTERACTION = re.compile(
    r"banish (chosen|all|an opposing|each)(?! of your)|deals? \d+ damage|put \d+ damage"
    r"|return chosen (opposing )?(character|item|location|card)|exert chosen (opposing|character|damaged)"
    r"|(opponent|player)s? (chooses and )?discards?|chosen .{0,30}(gets|get) -\d+ Strength"
    r"|(their|chosen character)[^.]{0,40}into their inkwell", re.I)
DRAW = re.compile(r"\bdraws? (a|\d+|cards)|into your hand|to your hand", re.I)
NEEDS = {
    "song": re.compile(r"\bsongs?\b", re.I),
    "item": re.compile(r"your (other )?items?\b|(have|play|with) an(other)? item|item cards?"
                       r"|items? you|banish (one of your|an) items?|items? in play", re.I),
    "location": re.compile(r"your (other )?locations?\b|at a location|location cards?"
                           r"|(have|play) a location|to a location|while .{0,30}location", re.I),
    "action": re.compile(r"play an(other)? action|action cards?|actions? you", re.I),
}
MULTI = re.compile(r"any number of cards named|up to \d+ copies|\bcopies\b", re.I)
NAMED = re.compile(r"\bnamed\b")


def shift_price(card):
    v = A.shift_cost(card)
    if v is None and S.discard_shift_spec(card):
        v = 0
    return v


def is_base(card, base):
    """Could `card` be shifted onto `base`, by the same rules the engine uses?"""
    if base is card or not base.is_character:
        return False
    if any(e.get("effect", {}).get("type") == "shift_any_onto"
           for e in S.entries_for(base.name, "static")):
        return True
    cls = A.temporary_shift_classification(card)
    if cls is None and card.shift_ink is None:
        cs = A.classification_shift(card)
        cls = cs[0] if cs else None
    if cls == "Universal":
        return True
    if cls is not None:
        return cls in base.classifications
    if A.combo_shift_cost(card) is not None or A.duo_shift_cost(card) is not None:
        names = set(A.combo_shift_names(card))
    else:
        names = {card.base_name} | set(S.shift_onto_names(card))
    return base.base_name in names or bool(names & set(S.shift_aliases(base)))


def bucket(cost):
    return 0 if cost <= 2 else min(cost, 6) - 2


class Info:
    """Everything the builder needs to know about one card."""
    __slots__ = ("name", "ink", "bucket", "inkable", "char", "song", "interact", "draw",
                 "bases", "shift", "needs", "supplies", "payoff", "theme", "rating", "duo")


def load_pool(db, pool_file=None):
    cards = [c for c in db.cards.values() if len(c.ink_types) in (1, 2) and not c.placeholder]
    if pool_file:
        keep, errs, _ = parse_decklist(pool_file, db)
        for e in errs:
            print("WARNING:", e, file=sys.stderr)
        names = {c.name for c in keep}
        cards = [c for c in cards if c.name in names]
    out = []
    for c in cards:
        t = rules_text(c)
        if MULTI.search(c.text) or NAMED.search(t):    # needs copies, or one specific partner
            continue
        out.append(c)
    return out


def enables(card, t, spec):
    return (bool(card.classifications & set(spec.get("class", ())))
            or ("text" in spec and re.search(spec["text"], t, re.I) is not None)
            or card.card_type in spec.get("type", ())
            or (spec.get("song") and card.is_song)
            or ("min_lore" in spec and card.is_character and card.lore >= spec["min_lore"])
            or ("min_willpower" in spec and card.is_character
                and (card.willpower or 0) >= spec["min_willpower"])
            or ("max_cost" in spec and card.is_character and card.cost <= spec["max_cost"])
            or ("min_cost" in spec and card.is_character and card.cost >= spec["min_cost"]))


def card_infos(cards, themes, ratings):
    classes = sorted({k for c in cards for k in c.classifications})
    cls_re = {k: re.compile(r"\b%s\b" % (re.escape(k) + ("s?" if not k.endswith("y")
                            else "|" + re.escape(k[:-1]) + "ies"))) for k in classes}
    infos = {}
    for c in cards:
        t = rules_text(c)
        x = Info()
        x.name, x.ink, x.bucket, x.inkable = c.name, " + ".join(sorted(c.ink_types)), bucket(c.cost), c.inkable
        x.char, x.song = c.is_character, c.is_song
        x.interact = bool(INTERACTION.search(t))
        x.draw = bool(DRAW.search(t))
        x.shift = shift_price(c) is not None
        # Any ink: what matters is which of them are in the same pack.
        bases = [b for b in cards if b.cost < c.cost and is_base(c, b)] if x.shift else []
        x.bases = frozenset(b.name for b in bases)
        # Duo Shift needs one of EACH half
        x.duo = [frozenset(b.name for b in bases if b.base_name == n)
                 for n in A.combo_shift_names(c)] if A.duo_shift_cost(c) is not None else None
        x.needs = tuple([k for k, r in NEEDS.items() if r.search(t)]
                        + [k for k, r in cls_re.items() if k not in ("Song", "Action") and r.search(t)])
        sup = set(c.classifications)
        sup |= {"song"} if c.is_song else set()
        sup |= {c.card_type.lower()}
        x.supplies = frozenset(sup)
        x.payoff, x.theme = set(), set()
        for group in themes:
            if x.ink not in quota(group):
                continue
            for name, spec in themes[group].items():
                pay = re.search(spec["payoff"], t) is not None
                if pay:
                    x.payoff.add(f"{group} / {name}")
                if pay or enables(c, t, spec["enabler"]):
                    x.theme.add(f"{group} / {name}")
        # An equal share of the ink's effect, so a pack's ratings sum to its strength.
        ink, pair = ratings.get("ink", {}), ratings.get("pair", {})
        if x.ink in INKS:
            base = ink.get(x.ink, 0.0) / Rules.PACK
        else:       # whatever the 5 + 5 single-ink cards don't account for
            base = (pair.get(x.ink, 0.0) - sum(ink.get(i, 0.0) for i in c.ink_types) / 3) / 5
        x.rating = ratings.get("cards", {}).get(c.name, 0.0) + base
        infos[c.name] = x
    return infos


# --- scoring a pack -------------------------------------------------------------
def shift_ok(x, names):
    if len(x.bases & names) < Rules.SHIFT_TARGETS:
        return False
    return x.duo is None or all(half & names for half in x.duo)


def problems(pack, theme, infos):
    """theme: the pack's key. (hard, soft): lists of (weight, message). Hard ones must be empty."""
    xs = [infos[n] for n in pack]
    names = set(pack)
    hard, soft = [], []
    for kind, want in quota(group_of(theme)).items():
        have = sum(x.ink == kind for x in xs)
        if have != want:
            hard.append((5 * abs(have - want), f"{have} {kind} cards, want {want}"))
    for x in xs:
        if x.shift and not shift_ok(x, names):
            hard.append((3, f"{x.name}: shift without {Rules.SHIFT_TARGETS} bases"))
        for k in x.needs:
            have = sum(k in y.supplies for y in xs if y is not x)
            if have < Rules.MIN_SUPPLY:
                soft.append((1.5 * (Rules.MIN_SUPPLY - have), f"{x.name}: wants {k}, pack has {have}"))
    un = sum(not x.inkable for x in xs)
    if un > Rules.MAX_UNINKABLE:
        hard.append((3 * (un - Rules.MAX_UNINKABLE), f"{un} uninkable"))
    curve = [0] * 5
    for x in xs:
        curve[x.bucket] += 1
    off = sum(abs(a - b) for a, b in zip(curve, Rules.CURVE))
    if off:
        soft.append((1.5 * off, f"curve {curve}"))

    def floor(have, want, w, what):
        if have < want:
            soft.append((w * (want - have), f"{what} {have}/{want}"))
    ch = sum(x.char for x in xs)
    floor(ch, Rules.CHARACTERS[0], 2, "characters")
    floor(Rules.CHARACTERS[1], ch, 2, "too many characters: limit vs")
    for k, want in Rules.MIN_TYPES.items():
        have = sum(k in x.supplies for x in xs)
        if have < want:
            hard.append((2 * (want - have), f"no {k}"))
    floor(sum(x.interact for x in xs), Rules.MIN_INTERACTION, 2, "interaction")
    floor(sum(x.draw for x in xs), Rules.MIN_DRAW, 2, "draw")
    floor(sum(theme in x.payoff for x in xs), Rules.MIN_PAYOFF, 3, "payoffs")
    # Dual-ink packs have a smaller pool, so without a firmer floor strength beats theme.
    floor(sum(theme in x.theme for x in xs), Rules.MIN_ON_THEME,
          2 if group_of(theme) in INKS else 6, "on theme")
    floor(Rules.MAX_SHIFT, sum(x.shift for x in xs), 2, "too many shift cards: limit vs")
    return hard, soft


def pack_cost(pack, theme, infos, target, strength_w):
    hard, soft = problems(pack, theme, infos)
    c = 10 * sum(w for w, _ in hard) + sum(w for w, _ in soft)
    d = sum(infos[n].rating for n in pack) - target
    c += strength_w * d * d
    c -= 1.0 * min(1, sum(infos[n].shift for n in pack))     # prefer one shift line, don't force it
    c -= 0.15 * sum(theme in infos[n].theme for n in pack)   # a little more theme than the floor
    return c


def anneal(packs, infos, targets, rng, steps, t0, t1, strength_w=1.5, stay=None,
           duals_only=False, trade=False):
    """Improve packs in place by replacing cards from the unused pool and by swapping
    between packs. A card only ever trades places with one of the same ink (or pair), so
    5 + 5 + 5 stays 5 + 5 + 5. `stay`: packs to keep near their current cards.
    duals_only: leave the single-ink packs alone. trade: except for trades that help a
    dual-ink pack more than they cost (a Racer used as filler elsewhere, for example)."""
    used = {n for p in packs.values() for n in p}
    free = {}
    for n in sorted(infos):
        free.setdefault(infos[n].ink, [])
        if n not in used:
            free[infos[n].ink].append(n)

    def cost(k, p):
        c = pack_cost(p, k, infos, targets[k], strength_w)
        if stay and k in stay:
            c += 1.0 * sum(n not in stay[k] for n in p)     # few changes: each adds new error
        return c
    groups = [] if duals_only else [[k for k in packs if group_of(k) == i] for i in INKS]
    groups.append([k for k in packs if group_of(k) in PAIRS])
    for keys in filter(None, groups):
        partners = list(packs) if trade else keys
        n_steps = steps if group_of(keys[0]) in INKS else 3 * steps
        cur = {k: cost(k, packs[k]) for k in partners}
        best, best_sum = {k: list(packs[k]) for k in partners}, sum(cur.values())
        best_free = {i: list(f) for i, f in free.items()}
        tot = best_sum
        shifters = {k: sorted(n for n, x in infos.items() if x.ink in quota(group_of(k)) and
                              sum(infos[b].ink in quota(group_of(k)) for b in x.bases) >= Rules.SHIFT_TARGETS)
                    for k in keys}
        for s in range(n_steps):
            T = t0 * (t1 / t0) ** (s / n_steps)
            a = rng.choice(keys)
            trades = []                       # (slot in a, free list, index in it)
            if shifters[a] and rng.random() < 0.15:
                # A shift card only fits together with its bases, so bring them in at once.
                sh = rng.choice(shifters[a])
                kinds = quota(group_of(a))
                here = set(packs[a])
                avail = {n for i in kinds for n in free[i]}
                bases = sorted(b for b in infos[sh].bases if b in avail or b in here)
                if sh not in avail or len(bases) < Rules.SHIFT_TARGETS:
                    continue
                line = {sh, *rng.sample(bases, Rules.SHIFT_TARGETS)}
                slots = [i for i, n in enumerate(packs[a]) if n not in line]
                rng.shuffle(slots)
                for n in sorted(line - here):
                    i = next((i for i in slots if infos[packs[a][i]].ink == infos[n].ink), None)
                    if i is None:
                        break
                    slots.remove(i)
                    trades.append((i, free[infos[n].ink], free[infos[n].ink].index(n)))
                else:
                    line = None
                if line is not None:          # no room for all of it
                    continue
            else:
                i = rng.randrange(Rules.PACK)
                fl = free[infos[packs[a][i]].ink]
                if fl and rng.random() < 0.7:
                    trades.append((i, fl, rng.randrange(len(fl))))
            if trades:
                new = list(packs[a])
                for i, fl, j in trades:
                    new[i] = fl[j]
                ca = cost(a, new)
                d = ca - cur[a]
                if d <= 0 or rng.random() < math.exp(-d / T):
                    for i, fl, j in trades:
                        fl[j] = packs[a][i]
                    packs[a], cur[a] = new, ca
                    tot += d
            else:
                b = rng.choice(partners)
                j = rng.randrange(Rules.PACK)
                if a == b or infos[packs[b][j]].ink != infos[packs[a][i]].ink:
                    continue
                na = packs[a][:i] + [packs[b][j]] + packs[a][i + 1:]
                nb = packs[b][:j] + [packs[a][i]] + packs[b][j + 1:]
                ca, cb = cost(a, na), cost(b, nb)
                d = ca + cb - cur[a] - cur[b]
                if d <= 0 or rng.random() < math.exp(-d / T):
                    packs[a], packs[b], cur[a], cur[b] = na, nb, ca, cb
                    tot += d
            if tot < best_sum - 1e-9:
                best, best_sum = {k: list(packs[k]) for k in partners}, tot
                best_free = {i: list(f) for i, f in free.items()}
        packs.update(best)
        free = best_free


# --- playing games --------------------------------------------------------------
_W = {}


def _init(db_path, units, policy, iters):
    db = CardDB(db_path)
    _W["u"] = [[db.get(n) for n in u] for u in units]
    _W["p"] = (policy, iters)


def _game(t):
    a, b, seed, first = t
    pol, iters = _W["p"]
    u = _W["u"]
    try:
        won = _play([c for i in a for c in u[i]], [c for i in b for c in u[i]],
                    make_policy(pol, iters, 1000 + seed), make_policy(pol, iters, 2000 + seed),
                    seed, first)
    except Exception as e:              # an engine bug must not end a long run
        # Scored as a win for whoever started: each matchup is played from both seats, so
        # that favours neither deck.
        at = traceback.extract_tb(e.__traceback__)[-1]
        print(f"\n  ENGINE ERROR, game scored neutrally: {e!r} at {at.filename}:{at.lineno} "
              f"(packs {a} vs {b}, seed {seed}, first {first})", file=sys.stderr, flush=True)
        won = int(first)
    return a, b, first, won


def play(units, tasks, args):
    """units: lists of card names; a task is (units A, units B, seed, A goes first).
    With --checkpoint DIR every result is saved, and the same run resumes where it stopped."""
    out, t0, fh = [], time.time(), None
    if getattr(args, "checkpoint", None):
        env = sorted((k, v) for k, v in os.environ.items() if k.startswith("LORCANA_MCTS"))
        sig = hashlib.sha1(json.dumps([units, tasks, args.policy, args.iters, env]).encode()).hexdigest()
        os.makedirs(args.checkpoint, exist_ok=True)
        path = os.path.join(args.checkpoint, sig[:16] + ".txt")
        if os.path.exists(path):                  # one 0/1 per finished game, in task order
            with open(path) as f:
                done = re.match("[01]*", f.read()).group()[:len(tasks)]
            out = [(a, b, first, int(w)) for (a, b, _, first), w in zip(tasks, done)]
            print(f"  resuming: {len(out)} of {len(tasks)} games already played", file=sys.stderr)
        fh = open(path, "a")
    left, had = tasks[len(out):], len(out)
    if left:
        every = max(1, len(tasks) // (20 if args.policy == "mcts" else 4))
        with Pool(args.workers, _init, (DB, units, args.policy, args.iters)) as pool:
            for n, r in enumerate(pool.imap(_game, left, chunksize=1 if args.policy == "mcts" else 16), 1):
                out.append(r)
                if fh:
                    fh.write(str(r[3]))
                    fh.flush()
                if (had + n) % every == 0:
                    el = time.time() - t0
                    print(f"  {had + n}/{len(tasks)} games, {el / 60:.1f} min, about "
                          f"{el / n * (len(left) - n) / 60:.0f} min left", file=sys.stderr, flush=True)
    if fh:
        fh.close()
    return out


def random_tasks(games, seed, packs):
    """Random 3-pack decks; every matchup is played twice, each side starting once."""
    rng = random.Random(seed)
    tasks = []
    for g in range(games // 2):
        six = rng.sample(range(packs), 6)
        for first in (True, False):
            tasks.append((tuple(sorted(six[:3])), tuple(sorted(six[3:])), seed * 1_000_003 + g, first))
    return tasks


def solve(M, v):
    n = len(v)
    M = [r[:] + [v[i]] for i, r in enumerate(M)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        for r in range(i + 1, n):
            f = M[r][i] / M[i][i]
            if f:
                M[r] = [x - f * y for x, y in zip(M[r], M[i])]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i]
    return x


def fit_packs(res, n):
    """Least squares: P(A wins) = 1/2 + sum(A's packs) - sum(B's packs) + seat.
    Returns (effect per pack in win-rate points, their SE, going-first edge)."""
    M = [[1.0] * n for _ in range(n)]       # the constraint: effects sum to zero
    for i in range(n):
        M[i][i] += 1.0                      # keeps a pack that was never drawn solvable
    v = [0.0] * n
    seat = 0.0
    for a, b, first, w in res:
        y = w - 0.5
        seat += y if first else -y
        for i in a:
            v[i] += y
            for j in a: M[i][j] += 1
            for j in b: M[i][j] -= 1
        for i in b:
            v[i] -= y
            for j in b: M[i][j] += 1
            for j in a: M[i][j] -= 1
    eff = solve(M, v)
    se = 0.5 / math.sqrt(len(res) * 6 / n)
    return [100 * e for e in eff], 100 * se, 100 * seat / len(res)


def true_sd(vals, se):
    """Spread of the real values, with the measurement noise taken out."""
    m = sum(vals) / len(vals)
    return math.sqrt(max(0.0, sum((x - m) ** 2 for x in vals) / (len(vals) - 1) - se * se))


def ink_line(keys, eff):
    """Average pack effect per ink, and of the dual-ink packs."""
    def mean(ks):
        v = [e for k, e in zip(keys, eff) if group_of(k) in ks]
        return sum(v) / len(v) if v else 0.0
    return "by ink: " + ", ".join(f"{i} {mean((i,)):+.1f}" for i in INKS) + f", dual-ink packs {mean(PAIRS):+.1f}"


def fit_pairs(res, eff):
    """Leftover win rate of each pair of packs beyond the two packs' own effects."""
    s, n = {}, {}
    for a, b, first, w in res:
        r = w - 0.5 - sum(eff[i] for i in a) / 100 + sum(eff[i] for i in b) / 100
        for d, sg in ((a, 1), (b, -1)):
            for i, j in ((d[0], d[1]), (d[0], d[2]), (d[1], d[2])):
                s[i, j] = s.get((i, j), 0) + sg * r
                n[i, j] = n.get((i, j), 0) + 1
    return {k: (100 * s[k] / n[k], 50 / math.sqrt(n[k])) for k in s}


# --- commands ---------------------------------------------------------------------
def load_cube(path=PACKS):
    with open(path) as f:
        return json.load(f)


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")


def setup(args):
    db = CardDB(DB)
    with open(THEMES) as f:
        themes = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    ratings = {}
    if os.path.exists(RATINGS):
        with open(RATINGS) as f:
            ratings = json.load(f)
    cards = load_pool(db, getattr(args, "pool", None))
    if args.cmd in ("balance", "add-duals") and load_cube(args.cube).get("pool"):    # stay inside the pool it was built from
        allowed = set(load_cube(args.cube)["pool"])
        cards = [c for c in cards if c.name in allowed]
    return themes, card_infos(cards, themes, ratings)


def cmd_rate_cards(args):
    """Win-rate points a card adds over an average card of its ink and cost, and the
    points a random pack of each ink adds ("ink"). A pack's predicted strength is its
    ink's number plus its cards' ratings."""
    _, infos = setup(args)
    by = {(i, b): sorted(x.name for x in infos.values() if x.ink == i and x.bucket == b)
          for i in INKS for b in range(5)}
    rng = random.Random(args.seed)
    wins, seen, done = {}, {}, 0
    while done < args.games:
        n = min(40000, args.games - done) // 2
        units, tasks = [], []
        for g in range(n):
            ids = []
            for _ in range(6):
                ink = rng.choice(INKS)
                units.append([c for b, k in enumerate(Rules.CURVE) for c in rng.sample(by[ink, b], k)])
                ids.append(len(units) - 1)
            for first in (True, False):
                tasks.append((tuple(ids[:3]), tuple(ids[3:]), args.seed * 7_000_003 + done + g, first))
        for a, b, _, w in play(units, tasks, args):
            for side, r in ((a, w - .5), (b, .5 - w)):
                for i in side:
                    for c in units[i]:
                        wins[c] = wins.get(c, 0) + r
                        seen[c] = seen.get(c, 0) + 1
        done += 2 * n
    raw = {c: 100 * wins[c] / seen[c] for c in seen}
    own, ink_base = {}, {}
    for ink in INKS:
        groups = [[c for c in by[ink, b] if c in raw] for b in range(5)]
        means = [sum(raw[c] for c in g) / len(g) for g in groups]
        ink_base[ink] = round(sum(m * k for m, k in zip(means, Rules.CURVE)) / Rules.PACK, 3)
        for g, m in zip(groups, means):
            own.update({c: raw[c] - m for c in g})
    # Shrink each rating toward zero by how much of the spread is noise.
    noise = {c: 2500 / seen[c] for c in seen}
    mean_noise = sum(noise.values()) / len(noise)
    sig = max(0.05, sum(v * v for v in own.values()) / len(own) - mean_noise)
    cards = {c: round(own[c] * sig / (sig + noise[c]), 3) for c in own}
    save_json(RATINGS, {"ink": ink_base, "cards": dict(sorted(cards.items(), key=lambda kv: -kv[1]))})
    print(f"{len(cards)} cards, {done} games. Spread of real card effects: {math.sqrt(sig):.2f} points; "
          f"typical noise {math.sqrt(mean_noise):.2f}. Ink effect of a random pack: {ink_base}")


def cmd_rate_duals(args):
    """The same for dual-ink cards, from games between random 5 + 5 + 5 packs."""
    _, infos = setup(args)
    with open(RATINGS) as f:
        ratings = json.load(f)
    by = {}
    for x in sorted(infos.values(), key=lambda x: x.name):
        by.setdefault(x.ink, []).append(x.name)
    rng = random.Random(args.seed)
    units, tasks, pair = [], [], []
    for g in range(args.games // 2):
        for p in rng.sample(PAIRS, 6):
            pair.append(p)
            # Fill the curve from the single inks, as real packs do.
            pack = rng.sample(by[p], 5)
            want = list(Rules.CURVE)
            for n in pack:
                want[infos[n].bucket] -= 1
            slots = [b for b, k in enumerate(want) for _ in range(max(0, k))]
            rng.shuffle(slots)
            inks = p.split(" + ") * 5
            for b, i in zip(slots, inks):
                pack.append(rng.choice([n for n in by[i] if infos[n].bucket == b and n not in pack]))
            units.append(pack)
        u = len(units)
        for first in (True, False):
            tasks.append(((u - 6, u - 5, u - 4), (u - 3, u - 2, u - 1), args.seed * 9_000_011 + g, first))
    wins, seen = {}, {}
    for a, b, _, w in play(units, tasks, args):
        for side, r in ((a, w - .5), (b, .5 - w)):
            for i in side:
                for c in [pair[i]] + units[i][:5]:
                    wins[c] = wins.get(c, 0) + 100 * r
                    seen[c] = seen.get(c, 0) + 1
    ratings["pair"] = {p: round(wins[p] / seen[p], 3) for p in PAIRS}
    own, noise = {}, {}
    for p in PAIRS:
        raw = {c: wins[c] / seen[c] for c in by[p]}
        m = sum(raw.values()) / len(raw)
        own.update({c: v - m for c, v in raw.items()})
        noise.update({c: 2500 / seen[c] for c in by[p]})
    mean_noise = sum(noise.values()) / len(noise)
    sig = max(0.05, sum(v * v for v in own.values()) / len(own) - mean_noise)
    ratings["cards"].update({c: round(own[c] * sig / (sig + noise[c]), 3) for c in own})
    ratings["cards"] = dict(sorted(ratings["cards"].items(), key=lambda kv: -kv[1]))
    save_json(RATINGS, ratings)
    print(f"{len(own)} dual-ink cards, {args.games} games. Spread of real card effects: {math.sqrt(sig):.2f} "
          f"points; typical noise {math.sqrt(mean_noise):.2f}. Random packs: {ratings['pair']}")


def add_duals(packs, themes, infos, target, rng, steps):
    """Build one pack per ink pair, mostly from cards no other pack uses."""
    for k in [k for k in packs if group_of(k) in PAIRS]:
        del packs[k]
    used = {n for p in packs.values() for n in p}
    pool = {}
    for n in sorted(infos):
        if n not in used:
            pool.setdefault(infos[n].ink, []).append(n)
    for v in pool.values():
        rng.shuffle(v)
    for group in PAIRS:
        for t in themes[group]:
            pack = []
            for kind, k in quota(group).items():
                if len(pool.get(kind, ())) < k:
                    sys.exit(f"{group}: not enough {kind} cards left")
                pack += [pool[kind].pop() for _ in range(k)]
            packs[f"{group} / {t}"] = pack
    mono = {k: set(p) for k, p in packs.items() if group_of(k) in INKS}
    targets = {k: sum(infos[n].rating for n in packs[k]) if k in mono else target for k in packs}
    anneal(packs, infos, targets, rng, steps, 4.0, 0.05, duals_only=True)
    # Then, cold, so that only real improvements touch the single-ink packs.
    anneal(packs, infos, targets, rng, steps, 0.1, 0.02, stay=mono, duals_only=True, trade=True)
    print(f"traded {sum(n not in mono[k] for k in mono for n in packs[k])} cards of the single-ink packs")


def cmd_build(args):
    themes, infos = setup(args)
    rng = random.Random(args.seed)
    packs = {}
    for ink in INKS:
        pool = [n for n, x in infos.items() if x.ink == ink]
        rng.shuffle(pool)
        if len(pool) < 145:
            sys.exit(f"{ink}: only {len(pool)} usable cards, need 145")
        for i, t in enumerate(themes[ink]):
            packs[f"{ink} / {t}"] = pool[15 * i:15 * i + 15]
    anneal(packs, infos, {k: args.target for k in packs}, rng, args.steps, 4.0, 0.05)
    add_duals(packs, themes, infos, args.target, rng, args.steps)
    save_json(args.cube, {"target": args.target, "offsets": {k: 0.0 for k in packs},
                          "pool": sorted(infos) if args.pool else None, "packs": packs})
    return cmd_check(args)


def cmd_add_duals(args):
    themes, infos = setup(args)
    cube = load_cube(args.cube)
    add_duals(cube["packs"], themes, infos, cube["target"], random.Random(args.seed), args.steps)
    cube["offsets"] = {k: cube["offsets"].get(k, 0.0) if group_of(k) in INKS else 0.0 for k in cube["packs"]}
    save_json(args.out or args.cube, cube)
    args.cube = args.out or args.cube
    return cmd_check(args)


def cmd_check(args):
    _, infos = setup(args)
    cube = load_cube(args.cube)
    bad = 0
    names = [n for p in cube["packs"].values() for n in p]
    want = 15 * (8 * len(INKS) + len(PAIRS))
    if len(names) != want or len(set(names)) != want:
        print(f"HARD  {len(names)} cards, {len(set(names))} unique (want {want})")
        bad += 1
    nsoft = nshift = 0
    for k, p in cube["packs"].items():
        gone = [n for n in p if n not in infos or infos[n].ink not in quota(group_of(k))]
        if gone or len(p) != 15:
            print(f"HARD  {k}: {len(p)} cards, not allowed here: {gone}")
            bad += 1
            continue
        hard, soft = problems(p, k, infos)
        nshift += sum(infos[n].shift for n in p)
        for _, m in hard:
            print(f"HARD  {k}: {m}")
        for _, m in soft:
            print(f"soft  {k}: {m}")
        bad += len(hard)
        nsoft += len(soft)
    print(f"{bad} hard problems, {nsoft} soft ones; {nshift} shift cards in the cube.")
    return 1 if bad else 0


def cmd_balance(args):
    """Measure packs, move each one's target against its error, re-solve, repeat."""
    themes, infos = setup(args)
    rng = random.Random(args.seed)
    cube = load_cube(args.cube)
    keys = list(cube["packs"])
    N = len(keys)
    best = None
    for r in range(args.rounds + 1):
        packs = cube["packs"]
        res = play([packs[k] for k in keys], random_tasks(args.games, args.seed + r, N), args)
        eff, se, seat = fit_packs(res, len(keys))
        sd = true_sd(eff, se)
        lo, hi = min(range(N), key=eff.__getitem__), max(range(N), key=eff.__getitem__)
        print(f"round {r}: pack spread (SD) {sd:.2f} points; weakest {keys[lo]} {eff[lo]:+.1f}, "
              f"strongest {keys[hi]} {eff[hi]:+.1f}; SE {se:.1f}; going first {50 + seat:.0f}%\n  {ink_line(keys, eff)}", flush=True)
        if best is None or sd < best[0]:
            best = (sd, json.loads(json.dumps(cube)))
        if r == args.rounds:
            break
        shrink = sd * sd / (sd * sd + se * se) if sd else 0
        # What the card ratings missed (theme synergy, mostly) is the pack's offset.
        mean = sum(sum(infos[n].rating for n in packs[k]) for k in keys) / N
        for i, k in enumerate(keys):
            rating = sum(infos[n].rating for n in packs[k]) - mean
            new = shrink * eff[i] - rating
            old = cube["offsets"][k]
            cube["offsets"][k] = round(new if r == 0 else 0.5 * old + 0.5 * new, 3)
        m = sum(cube["offsets"].values()) / N
        targets = {k: cube["target"] - (cube["offsets"][k] - m) for k in keys}
        stay = {k: set(p) for k, p in packs.items()}
        anneal(packs, infos, targets, rng, args.steps // 3, 0.1, 0.02, 3.0, stay)
        print(f"  changed {sum(n not in stay[k] for k in keys for n in packs[k])} cards", flush=True)
    save_json(args.out or args.cube, best[1])
    print(f"kept the round with SD {best[0]:.2f}. Confirm it with `report` (fresh seeds).")


def cmd_report(args):
    cube = load_cube(args.cube)
    keys = list(cube["packs"])
    units = [cube["packs"][k] for k in keys]
    seed = args.seed + 5000
    res = play(units, random_tasks(args.games, seed, len(keys)), args)
    eff, se, seat = fit_packs(res, len(keys))
    pairs = fit_pairs(res, eff)
    psd = true_sd([v for v, _ in pairs.values()], math.sqrt(sum(s * s for _, s in pairs.values()) / len(pairs)))
    L = [f"{args.games} games ({args.policy}), seeds the balancer never saw", "",
         f"Pack effect on win rate: SD {true_sd(eff, se):.2f} points (each +-{se:.1f})"]
    L += [f"  {eff[i]:+5.1f}  {keys[i]}" for i in sorted(range(len(keys)), key=lambda i: -eff[i])]
    L += ["", ink_line(keys, eff)]
    L += ["", f"Pair synergy beyond the packs themselves: SD {psd:.2f} points. Largest:"]
    for (i, j), (v, s) in sorted(pairs.items(), key=lambda kv: -abs(kv[1][0]))[:8]:
        L.append(f"  {v:+5.1f} +-{s:.1f}  {keys[i]} + {keys[j]}")
    rng = random.Random(seed + 1)
    M, G = args.matchups, args.matchup_games
    tasks = []
    for m in range(M):
        six = rng.sample(range(len(keys)), 6)
        tasks += [(tuple(six[:3]), tuple(six[3:]), (seed + 2) * 1_000_003 + m * 10_007 + g // 2, g % 2 == 0)
                  for g in range(G)]
    r = play(units, tasks, args)
    wr = [100 * sum(x[3] for x in r[m * G:(m + 1) * G]) / G for m in range(M)]
    sd = true_sd(wr, 50 / math.sqrt(G))
    share = math.erf(10 / sd / math.sqrt(2)) if sd else 1.0
    L += ["", f"{M} random matchups, {G} games each: real spread SD {sd:.1f} points, so about "
              f"{100 * share:.0f}% of matchups are between 40/60 and 60/40.",
          f"  raw range {min(wr):.0f}% to {max(wr):.0f}%",
          f"Going first wins {50 + seat:.0f}%."]
    print("\n".join(L))
    if args.out:
        with open(args.out, "w") as f:
            f.write("\n".join(L) + "\n")


def cmd_export(args):
    cube = load_cube(args.cube)
    db = CardDB(DB)
    out = args.out or os.path.join(ROOT, "cube/packs")
    os.makedirs(out, exist_ok=True)
    for k, p in cube["packs"].items():
        fn = re.sub(r"[^a-z0-9]+", "-", k.lower()).strip("-") + ".txt"
        with open(os.path.join(out, fn), "w") as f:
            f.write(f"# {k}\n")
            for n in sorted(p, key=lambda n: (db.get(n).cost, n)):
                f.write(f"1 {n}\n")
    print(f"wrote {len(cube['packs'])} packs to {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, games in (("rate-cards", cmd_rate_cards, 200000), ("rate-duals", cmd_rate_duals, 40000),
                            ("build", cmd_build, 0), ("add-duals", cmd_add_duals, 0),
                            ("check", cmd_check, 0), ("balance", cmd_balance, 40000),
                            ("report", cmd_report, 200000), ("export", cmd_export, 0)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        p.add_argument("--seed", type=int, default=1)
        p.add_argument("--cube", default=PACKS, help="the cube file (default cube/packs.json)")
        if name in ("rate-cards", "rate-duals", "build"):
            p.add_argument("--pool", help="decklist file of the cards you may use (e.g. ones you own)")
        if games:
            p.add_argument("--games", type=int, default=games)
            p.add_argument("--policy", choices=["greedy", "mcts"], default="greedy")
            p.add_argument("--iters", type=int, default=40)
            p.add_argument("--workers", type=int, default=os.cpu_count())
            p.add_argument("--checkpoint", help="folder for finished games, so a stopped run resumes")
        if name in ("build", "add-duals", "balance"):
            p.add_argument("--steps", type=int, default=400000, help="search steps per ink")
        if name == "build":
            p.add_argument("--target", type=float, default=10.0,
                           help="summed card rating every pack aims for")
        if name == "balance":
            p.add_argument("--rounds", type=int, default=5)
        if name == "report":
            p.add_argument("--matchups", type=int, default=100)
            p.add_argument("--matchup-games", type=int, default=400)
        if name in ("add-duals", "balance", "report", "export"):
            p.add_argument("--out")
    args = ap.parse_args()
    sys.exit(args.fn(args) or 0)


if __name__ == "__main__":
    main()
