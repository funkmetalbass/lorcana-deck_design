"""Single-observer Information Set MCTS (ISMCTS) with determinization.

Each iteration: clone the real state, shuffle everything the deciding player
cannot see (opponent hand+deck as one pool, own deck), then run UCT selection
over a tree whose edges are actions. Rollouts use the greedy policy.

Discounting (see DISCOUNT below)
-------------------------------
Values are decayed toward neutral (0.5) as game time passes, so a faster win
outranks a slower one. The unit of decay is ELAPSED HALF-TURNS (`game.turn`),
never the number of tree edges descended: a single Lorcana turn is commonly
5-10 actions, so discounting per-edge would penalize an in-tree terminal ~10x
harder than a rollout terminal reached at the same point in game time. That
inconsistency systematically undervalued multi-turn lines (shift setups, song
enablers, boost payoffs), which are exactly the lines the tree has to search
deep to find. Both backup paths now call `_discount(raw, plies)` with plies
measured the same way.
"""
import collections, math, os, random
from .policies import greedy_policy

ROLLOUT_TURN_CAP = 25   # half-turns beyond current before heuristic eval

# Short-rollout experiment (branch short-rollout, Dec 26). Every MCTS policy
# can stop its rollouts after fewer half-turns and score the position with a
# different evaluator. The defaults reproduce the original search exactly.
#   rollout_cap  half-turns a rollout may run before it is scored
#                (None = ROLLOUT_TURN_CAP). 2 = finish the current turn and
#                the opponent's next one, then score at the start of a turn.
#   evaluator    "basic" (evaluate) or "plan" (evaluate_plan), or a function
#                (game, perspective) -> value in [0, 1].
# LORCANA_MCTS_ROLLOUT_CAP and LORCANA_MCTS_EVAL set the defaults for every
# policy made by mcts_policy_factory, so pool workers and the CLI tools pick
# them up without new flags. Unset, nothing changes.
_ENV_CAP = os.environ.get("LORCANA_MCTS_ROLLOUT_CAP", "").strip()
DEFAULT_ROLLOUT_CAP = int(_ENV_CAP) if _ENV_CAP else None
DEFAULT_EVALUATOR = os.environ.get("LORCANA_MCTS_EVAL", "").strip() or "basic"
UCB_C = 0.9
DISCOUNT = 0.97         # per HALF-TURN value decay toward neutral

# Exploration noise in the rollout policy. Kept at the historical 0.15 so this
# change stays isolated and measurable; lower it once greedy is combo-aware
# (see combos.py) if you want rollouts to demonstrate combo lines more often.
ROLLOUT_EPSILON = 0.15


class Node:
    __slots__ = ("children", "n", "player")

    def __init__(self, player):
        self.children = {}   # action -> [visits, total_value, availability, Node]
        self.n = 0
        self.player = player


def determinize(game, viewer, rng):
    """Resample what `viewer` can't see. A deck's top card that is public
    (Roz - Always Watching: "each opponent plays with the top card of their
    deck faceup") stays where it is -- both players know it."""
    g = game.clone()
    for opp in g.opponents(viewer):
        po = g.players[opp]
        top_o = po.deck.pop() if po.deck and schema.top_card_faceup(g, opp) else None
        pool = po.hand + po.deck
        rng.shuffle(pool)
        hand_n = len(po.hand)
        po.hand = pool[:hand_n]
        po.deck = pool[hand_n:]
        if top_o is not None:
            po.deck.append(top_o)
    pv = g.players[viewer]
    top_v = pv.deck.pop() if pv.deck and schema.top_card_faceup(g, viewer) else None
    rng.shuffle(pv.deck)
    if top_v is not None:
        pv.deck.append(top_v)
    return g


def evaluate(game, perspective):
    """Terminal or heuristic value in [0,1] for `perspective`."""
    if game.winner is not None:
        return 1.0 if game.winner == perspective else 0.0
    if game.n > 2:
        return _evaluate_multi(game, perspective)
    me, op = game.players[perspective], game.players[1 - perspective]
    score = 3.0 * (me.lore - op.lore)
    for ch in game.chars.values():
        v = 2.0 * game.eff_lore(ch) + 0.5 * (game.eff_strength(ch) + game.eff_willpower(ch) - ch.damage)
        score += v if ch.owner == perspective else -v
    for loc in game.locs.values():
        v = 3.0 * game.loc_lore(loc) + 0.3 * (loc.card.willpower - loc.damage)
        score += v if loc.owner == perspective else -v
    score += 0.4 * (len(me.hand) - len(op.hand))
    score += 0.3 * (me.ink_total - op.ink_total)
    return 1.0 / (1.0 + math.exp(-score / 12.0))


def _plan_side(game, q, active):
    """Extra value for seat q that evaluate() can't see: what q can do on its
    next turn. Cheap: one pass over q's hand and board."""
    pl = game.players[q]
    # q may still ink once before it next acts: on its next turn, or this
    # turn if it is the side to move and hasn't inked yet. (Before Dec 26 the
    # side to move never got the +1, though most positions are scored at the
    # start of its turn, before it inks.)
    can_ink = q != active or "inked" not in game.turn_flags
    ink_next = pl.ink_total + (1 if can_ink else 0)
    s = 0.0
    castable = 0
    base_names = None
    singers = None
    for c in pl.hand:
        if game.play_cost(q, c) <= ink_next:
            castable += 1
        if c.is_character:
            targets = combos.shift_target_names(c)
            if targets and c.shift_ink is not None and c.shift_ink <= ink_next:
                if base_names is None:
                    base_names = {ch.card.base_name for ch in game.my_chars(q)}
                if targets & base_names:
                    # a shift ready to land: half the shifted body's value
                    s += 0.5 * (2.0 * (c.lore or 0)
                                + 0.5 * ((c.strength or 0) + (c.willpower or 0)))
        elif c.is_song:
            if singers is None:
                singers = [abilities.singer_value(game, ch) for ch in game.my_chars(q)]
            if any(v >= c.cost for v in singers):
                s += 0.5
    s += 0.3 * min(castable, 3)
    if q == active:
        # the side to move quests first: its ready characters' lore is
        # (nearly) banked
        s += sum(game.eff_lore(ch) for ch in game.my_chars(q)
                 if not ch.exerted and game.is_dry(ch))
    return s


def evaluate_plan(game, perspective):
    """evaluate() plus next-turn potential: castable cards, shifts whose base
    is in play, songs with a singer, and the side to move's ready quests.
    Meant for short rollouts, which stop before plans pay off. 2 players only
    (falls back to evaluate() otherwise)."""
    if game.winner is not None or game.n > 2:
        return evaluate(game, perspective)
    me, op = game.players[perspective], game.players[1 - perspective]
    score = 3.0 * (me.lore - op.lore)
    for ch in game.chars.values():
        v = 2.0 * game.eff_lore(ch) + 0.5 * (game.eff_strength(ch) + game.eff_willpower(ch) - ch.damage)
        score += v if ch.owner == perspective else -v
    for loc in game.locs.values():
        v = 3.0 * game.loc_lore(loc) + 0.3 * (loc.card.willpower - loc.damage)
        score += v if loc.owner == perspective else -v
    score += 0.4 * (len(me.hand) - len(op.hand))
    score += 0.3 * (me.ink_total - op.ink_total)
    score += _plan_side(game, perspective, game.active) \
        - _plan_side(game, 1 - perspective, game.active)
    return 1.0 / (1.0 + math.exp(-score / 12.0))


EVALUATORS = {"basic": evaluate, "plan": evaluate_plan}

# "learned" / "learned:PATH": a linear model over lorcana/eval_features.py,
# fitted by tools/eval_fit.py. Without a path it reads
# LORCANA_MCTS_EVAL_WEIGHTS, else lorcana/eval_weights.json.
DEFAULT_WEIGHTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "eval_weights.json")
_LEARNED = {}


def load_learned(path):
    """The evaluator for a weights file written by tools/eval_fit.py."""
    path = os.path.abspath(path)
    if path in _LEARNED:
        return _LEARNED[path]
    import json
    with open(path) as fh:
        spec = json.load(fh)
    if spec.get("version") != F.FEATURES_VERSION:
        raise ValueError(f"{path}: weights for feature version "
                         f"{spec.get('version')}, this code has {F.FEATURES_VERSION}")
    unknown = set(spec["weights"]) - set(F.FEATURES)
    if unknown:
        raise ValueError(f"{path}: unknown features {sorted(unknown)}")
    w = [float(spec["weights"].get(n, 0.0)) for n in F.FEATURES]
    used = [i for i, v in enumerate(w) if v]

    def evaluate_learned(game, perspective):
        if game.winner is not None or game.n > 2:
            return evaluate(game, perspective)
        x = F.position(game, perspective)
        z = sum(w[i] * x[i] for i in used)
        if z < -40:
            return 0.0
        return 1.0 / (1.0 + math.exp(-z))

    evaluate_learned.path = path
    _LEARNED[path] = evaluate_learned
    return evaluate_learned


def _resolve_evaluator(ev):
    if ev is None:
        ev = DEFAULT_EVALUATOR
    if callable(ev):
        return ev
    if ev == "learned" or ev.startswith("learned:"):
        path = ev[len("learned:"):] if ":" in ev else \
            (os.environ.get("LORCANA_MCTS_EVAL_WEIGHTS") or DEFAULT_WEIGHTS)
        return load_learned(path)
    try:
        return EVALUATORS[ev]
    except KeyError:
        raise ValueError(f"unknown MCTS evaluator {ev!r}; choose from "
                         f"{sorted(EVALUATORS)} or learned[:PATH]") from None


def _seat_score(game, q):
    """Heuristic strength of seat q, on the same scale as evaluate()'s
    2-player score, with lore measured against the game's lore target."""
    pl = game.players[q]
    s = 3.0 * pl.lore * 20.0 / game.lore_to_win
    for ch in game.my_chars(q):
        s += 2.0 * game.eff_lore(ch) + 0.5 * (game.eff_strength(ch)
                                              + game.eff_willpower(ch) - ch.damage)
    for loc in game.my_locs(q):
        s += 3.0 * game.loc_lore(loc) + 0.3 * (loc.card.willpower - loc.damage)
    return s + 0.4 * len(pl.hand) + 0.3 * pl.ink_total


def _evaluate_multi(game, perspective):
    """3+ players (paranoid): my score against the strongest living opponent.
    A per-player value vector (max^n search) is the planned replacement."""
    if not game.alive[perspective]:
        return 0.0
    opps = game.opponents(perspective)
    if not opps:
        return 1.0
    score = _seat_score(game, perspective) - max(_seat_score(game, q) for q in opps)
    return 1.0 / (1.0 + math.exp(-score / 12.0))


def _discount(raw, plies):
    """Pull a value toward neutral by `plies` HALF-TURNS of elapsed game time.

    `plies` must be a difference of `game.turn` values, not a count of tree
    edges. A win in 0 plies keeps its full value; each half-turn bleeds a
    little certainty away.
    """
    return 0.5 + (raw - 0.5) * (DISCOUNT ** plies)


def rollout(game, perspective, rng, cap=None, evaluator=evaluate):
    """Play out with the greedy policy; discount the result by elapsed
    half-turns so that faster wins (and slower losses) are preferred. This lets
    the search distinguish a lethal line from one that merely wins eventually.

    cap: half-turns before the position is scored (None = ROLLOUT_TURN_CAP)."""
    start_turn = game.turn
    # caps and discounts count 2-player half-turns; scale by seats so a
    # 4-player rollout covers the same number of rounds
    cap_turn = game.turn + (ROLLOUT_TURN_CAP if cap is None else cap) * max(2, game.n) // 2
    turn, n, hist = game.turn, 0, None
    while game.winner is None and game.turn < cap_turn:
        a = greedy_policy(game, rng, epsilon=ROLLOUT_EPSILON)
        q = game.active
        game.apply(a)
        if game.turn != turn:
            turn, n = game.turn, 0
            continue
        n += 1
        if n >= loopguard.ROLLOUT_CAP - 12:       # keep the last few for the report
            if hist is None:
                hist = collections.deque(maxlen=12)
            hist.append((q, a))
            if n >= loopguard.ROLLOUT_CAP:
                loopguard.report("rollout", game, n, hist)
                break
    v = evaluator(game, perspective)
    return _discount(v, (game.turn - start_turn) * 2 // max(2, game.n))


def search(game, iterations=400, rng=None, perspective=None,
           rollout_cap=None, evaluator=None):
    """Returns (best_action, ranked list of (action, visits, mean value)).

    rollout_cap / evaluator: see the module notes at the top (defaults: the
    environment's settings, else the original 25 half-turns and evaluate())."""
    rng = rng or random.Random()
    cap = DEFAULT_ROLLOUT_CAP if rollout_cap is None else rollout_cap
    ev = _resolve_evaluator(evaluator)
    viewer = perspective if perspective is not None else game.active
    root = Node(game.active)
    root_turn = game.turn

    for _ in range(iterations):
        g = determinize(game, viewer, rng)
        node = root
        path = []
        # selection / expansion
        while g.winner is None:
            legal = g.legal_actions()
            for a in legal:
                if a not in node.children:
                    node.children[a] = [0, 0.0, 0, None]
            for a in legal:
                node.children[a][2] += 1  # availability
            untried = [a for a in legal if node.children[a][0] == 0]
            if untried:
                a = rng.choice(untried)
                path.append((node, a))
                g.apply(a)
                entry = node.children[a]
                if entry[3] is None:
                    entry[3] = Node(g.active)
                break
            # UCB over currently legal actions
            best, best_v = None, -1
            for a in legal:
                vis, tot, avail, child = node.children[a]
                q = tot / vis
                if node.player != viewer:
                    q = 1.0 - q
                u = q + UCB_C * math.sqrt(math.log(max(2, avail)) / vis)
                if u > best_v:
                    best, best_v = a, u
            path.append((node, best))
            g.apply(best)
            nxt = node.children[best][3]
            if nxt is None:
                node.children[best][3] = Node(g.active)
                break
            node = nxt
        # rollout + backprop (values stored from viewer's perspective).
        # If selection reached a terminal state, discount it by ELAPSED
        # HALF-TURNS -- the same unit rollout() uses -- so an immediate win
        # outranks a deferred one without over-penalizing deep lines.
        if g.winner is None:
            val = rollout(g, viewer, rng, cap, ev)
        else:
            val = _discount(ev(g, viewer), (g.turn - root_turn) * 2 // max(2, g.n))
        for node_, a_ in path:
            e = node_.children[a_]
            e[0] += 1
            e[1] += val
            node_.n += 1

    ranked = sorted(
        [(a, e[0], (e[1] / e[0]) if e[0] else 0.0) for a, e in root.children.items()],
        key=lambda t: (-t[1], -t[2]))
    best = ranked[0][0] if ranked else ("pass",)
    return best, ranked


def mcts_policy_factory(iterations=300, seed=None, rollout_cap=None, evaluator=None):
    rng = random.Random(seed)
    _resolve_evaluator(evaluator)            # fail at creation on a bad name
    def policy(game, _rng=None):
        # A forced move (one legal action, which in practice means only
        # ("pass",)) has nothing to search, so the search and its rollouts are
        # skipped. The full list is used, "you may" decline variants included:
        # an accept-or-decline choice is not forced. Skipping the search also
        # skips its random draws, so a seeded MCTS game plays out differently
        # than before this was added (Dec 16; see the commit).
        legal = game.legal_actions()
        if len(legal) == 1:
            return legal[0]
        best, _ = search(game, iterations=iterations, rng=rng,
                         rollout_cap=rollout_cap, evaluator=evaluator)
        return best
    return policy


def mistake_policy_factory(iterations=300, seed=None, mistake_rate=0.0,
                           rollout_cap=None, evaluator=None):
    """An MCTS player that sometimes doesn't play its best move (branch
    human-learning): a stand-in for a human pilot, so the deck search can
    favour decks that still win when misplayed.

    It searches exactly like mcts_policy_factory (same seed, same search
    random stream). Then, with probability mistake_rate per decision that has a
    choice, it plays another root action instead of the most visited one.
    The pick is weighted by that action's visit count, so mistakes are moves
    the search found plausible, not random ones. If the search visited no
    alternative, it picks one at random from the other legal actions. Forced
    moves are never mistakes. The coin flips use their own random stream, so
    the search's stream stays aligned with the plain policy's.

    policy.decisions / policy.mistakes count the choices and the mistakes."""
    rng = random.Random(seed)
    mrng = random.Random(f"mistakes:{seed}")
    rate = float(mistake_rate)
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"mistake_rate must be in [0, 1], got {mistake_rate!r}")
    _resolve_evaluator(evaluator)

    def policy(game, _rng=None):
        legal = game.legal_actions()
        if len(legal) == 1:
            return legal[0]
        best, ranked = search(game, iterations=iterations, rng=rng,
                              rollout_cap=rollout_cap, evaluator=evaluator)
        policy.decisions += 1
        if rate and mrng.random() < rate:
            alts = [(a, v) for a, v, _m in ranked if a != best and v > 0]
            if alts:
                total = sum(v for _a, v in alts)
                r = mrng.random() * total
                for a, v in alts:
                    r -= v
                    if r < 0:
                        break
            else:
                others = [a for a in legal if a != best]
                a = mrng.choice(others) if others else best
            if a != best:
                policy.mistakes += 1
            return a
        return best

    policy.decisions = 0
    policy.mistakes = 0
    return policy
from . import abilities, combos, loopguard, schema  # noqa: E402
from . import eval_features as F  # noqa: E402
