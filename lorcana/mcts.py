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
import math, random
from .policies import greedy_policy

ROLLOUT_TURN_CAP = 25   # half-turns beyond current before heuristic eval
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


def rollout(game, perspective, rng):
    """Play out with the greedy policy; discount the result by elapsed
    half-turns so that faster wins (and slower losses) are preferred. This lets
    the search distinguish a lethal line from one that merely wins eventually."""
    start_turn = game.turn
    # caps and discounts count 2-player half-turns; scale by seats so a
    # 4-player rollout covers the same number of rounds
    cap_turn = game.turn + ROLLOUT_TURN_CAP * max(2, game.n) // 2
    while game.winner is None and game.turn < cap_turn:
        a = greedy_policy(game, rng, epsilon=ROLLOUT_EPSILON)
        game.apply(a)
    v = evaluate(game, perspective)
    return _discount(v, (game.turn - start_turn) * 2 // max(2, game.n))


def search(game, iterations=400, rng=None, perspective=None):
    """Returns (best_action, ranked list of (action, visits, mean value))."""
    rng = rng or random.Random()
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
            val = rollout(g, viewer, rng)
        else:
            val = _discount(evaluate(g, viewer), (g.turn - root_turn) * 2 // max(2, g.n))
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


def mcts_policy_factory(iterations=300, seed=None):
    rng = random.Random(seed)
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
        best, _ = search(game, iterations=iterations, rng=rng)
        return best
    return policy
from . import schema  # noqa: E402
