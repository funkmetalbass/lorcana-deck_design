"""Snapshot -> engine Game. You are always seat 0, the opponent seat 1.

What can't be read from the log is sampled, once per "world":
  - cards in your hand you never revealed: drawn from your deck's remainder
  - the opponent's hand: drawn from what's left of their decklist (the
    search resamples it again on every iteration anyway, see mcts.determinize)
  - both deck orders

Not carried over: lasting effects ("this turn", "until your next turn"),
characters at locations, ink drops, and anything the log never mentions.
"""
import random
from collections import Counter

from ..engine import Game, CharInPlay, ItemInPlay, LocInPlay
from .. import schema


class OpponentModel:
    """What the opponent's unseen cards are drawn from: their decklist when
    known, else the cards they showed this game."""

    def __init__(self, decklist=None, seen=None, source=""):
        self.decklist = list(decklist) if decklist else None
        self.seen = Counter(seen or {})
        self.source = source


def _cards(db, names, warn, who):
    out = []
    for n in names:
        c = db.get(n)
        if c is None:
            warn(f"{who}: '{n}' is not in the card list; left out")
            continue
        out.append(c)
    return out


def _remainder(deck_cards, known_counter, warn, who):
    """deck minus the known cards, as a list of Card."""
    left = Counter(c.name for c in deck_cards)
    byname = {c.name: c for c in deck_cards}
    lower = {c.name.lower(): c.name for c in deck_cards}
    for n, k in known_counter.items():
        key = n if n in left else lower.get(n.lower())
        if key is None:
            warn(f"{who}: '{n}' was seen in the log but isn't in the decklist")
            continue
        if left[key] < k:
            warn(f"{who}: the log shows {k} x '{key}' outside the deck, "
                 f"the decklist has {left[key] + 0}")
        left[key] = max(0, left[key] - k)
    return [byname[n] for n, k in sorted(left.items()) for _ in range(k)]


def build_world(snap, db, my_deck, opp_model, seed, warn=lambda m: None):
    """One concrete Game for `snap`, hidden cards sampled with `seed`."""
    rng = random.Random(seed)
    opp_deck_names = (opp_model.decklist if opp_model.decklist
                      else [n for n, k in opp_model.seen.items() for _ in range(k)])
    opp_cards_all = _cards(db, [c.name if hasattr(c, "name") else c
                                for c in opp_deck_names], warn, "opponent")
    g = Game(list(my_deck), opp_cards_all or list(my_deck), seed=seed)

    names_in_game = set()
    for side in (snap.me, snap.opp):
        for c in side.permanents():
            names_in_game.add(c.name)
            names_in_game.update(c.under)
        names_in_game.update(side.discard)
        names_in_game.update(n for n in side.hand_names() if n)
    if g._lg_active is not None:
        schema.register_names(g, sorted(names_in_game))

    g.turn = snap.turn
    g.active = 0
    g.winner = None

    for seat, side in ((0, snap.me), (1, snap.opp)):
        pl = g.players[seat]
        pl.lore = side.lore
        pl.ink_total = len(side.ink)
        pl.ink_well = max(0, len(side.ink) - (side.spent if seat == 0 else 0))
        pl.ink_drops = 0
        pl.discard = _cards(db, side.discard, warn, side.label)
        for perm in side.permanents():
            card = db.get(perm.name)
            if card is None:
                warn(f"{side.label}: '{perm.name}' in play isn't in the card list")
                continue
            under = _cards(db, perm.under, warn, side.label)
            if perm.kind == "Item" or card.card_type == "Item":
                it = ItemInPlay(g.next_uid(), card, seat, perm.turn_played)
                it.exerted = perm.exerted
                it.under = under
                g.items[seat].append(it)
            elif perm.kind == "Location" or card.card_type == "Location":
                loc = LocInPlay(g.next_uid(), card, seat)
                loc.damage = perm.damage
                g.locs[loc.uid] = loc
            else:
                ch = CharInPlay(g.next_uid(), card, seat, perm.turn_played, perm.exerted)
                ch.damage = perm.damage
                ch.under = under
                g.chars[ch.uid] = ch

    # your hand and deck
    me = g.players[0]
    known_hand = [n for n in snap.me.hand_names() if n]
    n_unknown = len(snap.me.hand) - len(known_hand)
    rest = _remainder(my_deck, snap.me.known_out_of_deck(), warn, "you")
    rng.shuffle(rest)
    me.hand = _cards(db, known_hand, warn, "you") + rest[:n_unknown]
    me.deck = rest[n_unknown:]
    me.ink_cards = _cards(db, [n for n in snap.me.ink if n], warn, "you")

    # opponent's hand and deck: everything not public, shuffled together
    op = g.players[1]
    public = Counter()
    for c in snap.opp.permanents():
        public[c.name] += 1
        public.update(c.under)
    public.update(snap.opp.discard)
    public.update(n for n in snap.opp.ink if n)
    if opp_model.decklist:
        pool = _remainder(opp_cards_all, public, lambda m: None, "opponent")
    else:
        pool = list(opp_cards_all)
    rng.shuffle(pool)
    hand_n = len(snap.opp.hand)
    if len(pool) < hand_n:
        pool += [rng.choice(opp_cards_all or my_deck) for _ in range(hand_n - len(pool))]
    op.hand = pool[:hand_n]
    op.deck = pool[hand_n:]
    op.ink_cards = _cards(db, [n for n in snap.opp.ink if n], lambda m: None, "opp")

    if snap.when == "end":
        if snap.me.inked_this_turn:
            g.turn_flags.add("inked")
        g.cards_played = [snap.me.played_this_turn, 0]
    return g


def build_worlds(snap, db, my_deck, opp_model, k, seed, warn=lambda m: None):
    return [build_world(snap, db, my_deck, opp_model, seed * 1000 + i, warn)
            for i in range(k)]
