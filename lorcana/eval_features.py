"""Position features for a learned MCTS evaluator (branch short-rollout).

side_features(g, q) gives one list of numbers for seat q, in the order of
FEATURES. A position is described from a viewer's side as
    x = side_features(g, viewer) - side_features(g, other)
so the description is antisymmetric: swapping the viewer negates it. A linear
model without an intercept, P(viewer wins) = sigmoid(w . x), is then
consistent from both seats by construction.

Every feature must stay cheap: MCTS scores a position once per rollout.
FEATURES_VERSION changes whenever a feature is added, removed or redefined,
so data and weights from another version are refused.
"""
from . import abilities, combos

FEATURES_VERSION = 1

FEATURES = (
    # --- the old evaluate() terms, split up ---------------------------------
    "lore",              # lore so far
    "win_near",          # 1 / (1 + turns to win at the current quest rate)
    "board_lore",        # sum of characters' lore
    "board_body",        # sum of characters' strength + willpower - damage
    "n_chars",           # characters in play
    "loc_lore",          # sum of locations' lore
    "loc_hp",            # sum of locations' willpower - damage
    "hand",              # cards in hand
    "ink",               # cards in the inkwell
    # --- next turn ------------------------------------------------------------
    "can_ink",           # may still ink once before acting again, and has an inkable card
    "inkables",          # inkable cards in hand (at most 3)
    "castable",          # hand cards it can afford next turn (at most 5)
    "castable_cost",     # their total cost (hand quality)
    "shift_ready",       # value of a plain Shift in hand onto a base in play, with the ink
    "songs_singable",    # songs in hand that one of its characters can sing
    "to_move",           # 1 for the side about to act
    "ready_lore_to_move",  # side to move: lore of its ready, dry characters
    # --- threats and protection -------------------------------------------
    "at_risk_lore",      # lore of its exerted characters an opposing one could banish
    "at_risk_n",         # how many such characters
    "evasive_lore",      # lore of its Evasive characters
    "bodyguards",        # characters with Bodyguard
    "wards",             # characters with Ward
    "resist",            # total Resist
    "fragile",           # characters 1 or 2 damage from being banished
    # --- other ------------------------------------------------------------------
    "items",             # items in play
    "at_location",       # characters at a location
    "deck_low",          # cards left in deck, at most 10 (running out loses)
)
N_FEATURES = len(FEATURES)


def side_features(g, q):
    """Features of seat q (2-player games). Values are plain numbers."""
    pl = g.players[q]
    op = 1 - q
    active = g.active
    mine = list(g.my_chars(q))
    theirs = list(g.my_chars(op))

    board_lore = board_body = 0.0
    evasive_lore = bodyguards = wards = resist = fragile = at_loc = 0
    for ch in mine:
        lo = g.eff_lore(ch)
        wp = g.eff_willpower(ch)
        hp = wp - ch.damage
        board_lore += lo
        board_body += g.eff_strength(ch) + hp
        if abilities.has_evasive(g, ch):
            evasive_lore += lo
        if abilities.has_bodyguard(g, ch):
            bodyguards += 1
        if abilities.has_ward(g, ch):
            wards += 1
        resist += g.eff_resist(ch)
        if hp <= 2:
            fragile += 1
        if ch.location is not None:
            at_loc += 1
    loc_lore = loc_hp = 0.0
    for loc in g.my_locs(q):
        loc_lore += g.loc_lore(loc)
        loc_hp += loc.card.willpower - loc.damage

    # turns to win at the current rate (characters quest, locations pay)
    need = max(0, g.lore_to_win - pl.lore)
    rate = board_lore + loc_lore
    win_near = 1.0 / (1.0 + need / max(rate, 0.5))

    # next turn's ink
    can_ink_turn = q != active or "inked" not in g.turn_flags
    inkables = sum(1 for c in pl.hand if c.inkable)
    can_ink = 1 if (can_ink_turn and inkables) else 0
    ink_next = pl.ink_total + can_ink
    castable = castable_cost = 0
    shift_ready = 0.0
    songs = 0
    base_names = None
    singers = None
    for c in pl.hand:
        cost = g.play_cost(q, c)
        if cost <= ink_next:
            castable += 1
            castable_cost += c.cost
        if c.is_character:
            targets = combos.shift_target_names(c)
            if targets and c.shift_ink is not None and c.shift_ink <= ink_next:
                if base_names is None:
                    base_names = {ch.card.base_name for ch in mine}
                if targets & base_names:
                    shift_ready += 0.5 * (2.0 * (c.lore or 0)
                                          + 0.5 * ((c.strength or 0) + (c.willpower or 0)))
        elif c.is_song:
            if singers is None:
                singers = [abilities.singer_value(g, ch) for ch in mine]
            if any(v >= c.cost for v in singers):
                songs += 1

    to_move = 1 if q == active else 0
    ready_lore = 0.0
    if to_move:
        ready_lore = sum(g.eff_lore(ch) for ch in mine
                         if not ch.exerted and g.is_dry(ch))

    # exerted characters an opposing character could banish in a challenge
    at_risk_lore = 0.0
    at_risk_n = 0
    if theirs:
        best = max(g.eff_strength(a) for a in theirs)
        ev = [g.eff_strength(a) for a in theirs
              if abilities.has_evasive(g, a) or abilities.can_challenge_evasive(g, a)]
        best_ev = max(ev) if ev else 0
        for ch in mine:
            if not ch.exerted:
                continue
            hp = g.eff_willpower(ch) - ch.damage + g.eff_resist(ch)
            s = best_ev if abilities.has_evasive(g, ch) else best
            if s >= hp:
                at_risk_n += 1
                at_risk_lore += g.eff_lore(ch)

    return [
        pl.lore, win_near, board_lore, board_body, len(mine), loc_lore, loc_hp,
        len(pl.hand), pl.ink_total,
        can_ink, min(inkables, 3), min(castable, 5), castable_cost, shift_ready,
        songs, to_move, ready_lore,
        at_risk_lore, at_risk_n, evasive_lore, bodyguards, wards, resist, fragile,
        len(g.items[q]), at_loc, min(len(pl.deck), 10),
    ]


def position(g, viewer):
    """The viewer's side minus the other side, feature by feature."""
    a = side_features(g, viewer)
    b = side_features(g, 1 - viewer)
    return [x - y for x, y in zip(a, b)]
