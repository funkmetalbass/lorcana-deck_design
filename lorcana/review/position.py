"""Snapshot -> engine Game. You are always seat 0, the opponent seat 1.

What can't be read from the log is sampled, once per "world":
  - cards in your hand you never revealed: drawn from your deck's remainder
  - the opponent's hand: drawn from their unseen cards (the search resamples
    it again on every iteration anyway, see mcts.determinize), never from
    what the log shows they drew
  - face-down cards (under a Boost character, inked by an effect)
  - both deck orders

A side's deck is its decklist when one is known. Otherwise it is the cards
that side showed this game, padded back up to 60 cards with more copies of
the same cards, so draws in the search look like their deck.

Not carried over: lasting effects ("this turn", "until your next turn") and
anything the log never mentions.
"""
import random
from collections import Counter

from ..engine import Game, CharInPlay, ItemInPlay, LocInPlay
from .. import schema
from .tracker import UNKNOWN

DECK_SIZE = 60


class DeckModel:
    """What a side's unseen cards are drawn from: its decklist when known,
    else the cards it showed this game (`seen`, name -> copies)."""

    def __init__(self, decklist=None, seen=None, source=""):
        self.decklist = list(decklist) if decklist else None
        self.seen = Counter(seen or {})
        self.source = source


OpponentModel = DeckModel   # the name used before decklists became optional


def _card(db, name):
    return db.get(name) if name and name != UNKNOWN else None


def _cards(db, names, warn, who):
    out = []
    for n in names:
        c = _card(db, n)
        if c is None:
            if n and n != UNKNOWN:
                warn(f"{who}: '{n}' is not in the card list; left out")
            continue
        out.append(c)
    return out


def _unseen(model, known, db, rng, warn, who):
    """The cards of this side not in `known` (a name Counter), as a shuffled
    list of Card: what its hidden hand, face-down cards and deck come from."""
    if model.decklist:
        cards = [c if hasattr(c, "name") else db.get(c) for c in model.decklist]
        cards = [c for c in cards if c is not None]
        left = Counter(c.name for c in cards)
        byname = {c.name: c for c in cards}
        lower = {n.lower(): n for n in left}
        for n, k in known.items():
            key = n if n in left else lower.get(n.lower())
            if key is None:
                warn(f"{who}: '{n}' was seen in the log but isn't in the decklist")
                continue
            if left[key] < k:
                warn(f"{who}: the log shows {k} x '{key}' outside the deck; "
                     f"the decklist has {left[key]}")
            left[key] = max(0, left[key] - k)
        pool = [byname[n] for n, k in sorted(left.items()) for _ in range(k)]
    else:
        base = +(model.seen - known)
        pool = _cards(db, [n for n, k in sorted(base.items()) for _ in range(k)],
                      warn, who)
        target = max(len(pool), DECK_SIZE - sum(known.values()))
        names = sorted(model.seen)
        weights = [model.seen[n] for n in names]
        while len(pool) < target and names:
            c = _card(db, rng.choices(names, weights)[0])
            if c is None:
                break
            pool.append(c)
    rng.shuffle(pool)
    return pool


def _take(pool, k, fallback, rng):
    out = []
    for _ in range(k):
        out.append(pool.pop() if pool else rng.choice(fallback))
    return out


def deck_names(model):
    if model.decklist:
        return [c.name if hasattr(c, "name") else c for c in model.decklist]
    return [n for n, k in model.seen.items() for _ in range(k)]


def build_world(snap, db, my_model, opp_model, seed, warn=lambda m: None):
    """One concrete Game for `snap`, hidden cards sampled with `seed`.
    my_model / opp_model are DeckModels (a plain card list works for either)."""
    rng = random.Random(seed)
    if not isinstance(my_model, DeckModel):
        my_model = DeckModel(my_model)
    if not isinstance(opp_model, DeckModel):
        opp_model = DeckModel(opp_model)
    my_cards = _cards(db, deck_names(my_model), lambda m: None, "you")
    opp_cards = _cards(db, deck_names(opp_model), lambda m: None, "opponent")
    g = Game(my_cards, opp_cards or my_cards, seed=seed)

    names_in_game = set()
    for side in (snap.me, snap.opp):
        for c in side.permanents():
            names_in_game.add(c.name)
            names_in_game.update(n for n in c.under if n != UNKNOWN)
        names_in_game.update(side.discard)
        names_in_game.update(n for n in side.hand_names() if n)
    if g._lg_active is not None:
        schema.register_names(g, sorted(names_in_game))

    g.turn = snap.turn
    g.active = 0
    g.first = 0 if snap.turn % 2 else 1     # you are seat 0, whoever went first
    g.winner = None

    # what each side's hidden cards come from
    my_known = snap.me.known_out_of_deck()
    opp_public = Counter()
    for c in snap.opp.permanents():
        opp_public[c.name] += 1
        opp_public.update(n for n in c.under if n != UNKNOWN)
    opp_public.update(snap.opp.discard)
    opp_public.update(n for n in snap.opp.ink if n)
    pools = [_unseen(my_model, my_known, db, rng, warn, "you"),
             _unseen(opp_model, opp_public, db, rng, lambda m: None, "opponent")]
    fallback = [my_cards or opp_cards, opp_cards or my_cards]

    for seat, side in ((0, snap.me), (1, snap.opp)):
        pl = g.players[seat]
        pool = pools[seat]
        loc_uid = {}
        placed = []
        pl.lore = side.lore
        pl.ink_total = len(side.ink)
        pl.ink_well = max(0, len(side.ink) - (side.spent if seat == 0 else 0))
        pl.ink_drops = getattr(side, "drops", 0)
        pl.discard = _cards(db, side.discard, warn, side.label)
        for perm in side.permanents():
            card = db.get(perm.name)
            if card is None:
                warn(f"{side.label}: '{perm.name}' in play isn't in the card list")
                continue
            under = []
            for n in perm.under:
                if n == UNKNOWN:
                    under += _take(pool, 1, fallback[seat], rng)
                else:
                    under += _cards(db, [n], warn, side.label)
            if perm.kind == "Item" or card.card_type == "Item":
                it = ItemInPlay(g.next_uid(), card, seat, perm.turn_played)
                it.exerted = perm.exerted
                it.under = under
                g.items[seat].append(it)
            elif perm.kind == "Location" or card.card_type == "Location":
                loc = LocInPlay(g.next_uid(), card, seat)
                loc.damage = perm.damage
                loc_uid[perm.cid] = loc.uid
                g.locs[loc.uid] = loc
                if getattr(perm, "drew", 0) == snap.turn:    # Zootopia, once a turn
                    g.turn_flags.add(("zoo", loc.uid))
            else:
                ch = CharInPlay(g.next_uid(), card, seat, perm.turn_played, perm.exerted)
                ch.damage = perm.damage
                ch.under = under
                g.chars[ch.uid] = ch
                placed.append((ch, perm.at))
        for ch, at in placed:
            ch.location = loc_uid.get(at)
        n_hidden_ink = sum(1 for n in side.ink if not n)
        pl.ink_cards = (_cards(db, [n for n in side.ink if n], lambda m: None, side.label)
                        + _take(pool, n_hidden_ink, fallback[seat], rng))

    # your hand: what the log shows, the rest sampled
    me = g.players[0]
    known_hand = [n for n in snap.me.hand_names() if n]
    n_unknown = len(snap.me.hand) - len(known_hand)
    me.hand = _cards(db, known_hand, warn, "you") + _take(pools[0], n_unknown,
                                                          fallback[0], rng)
    me.deck = pools[0]

    # the opponent's hand is always sampled: the engine mustn't see it
    op = g.players[1]
    op.hand = _take(pools[1], len(snap.opp.hand), fallback[1], rng)
    op.deck = pools[1]

    if snap.when in ("mid", "end"):
        if snap.me.inked_this_turn:
            g.turn_flags.add("inked")
        g.cards_played = [snap.me.played_this_turn, 0]
    return g


def build_worlds(snap, db, my_model, opp_model, k, seed, warn=lambda m: None):
    return [build_world(snap, db, my_model, opp_model, seed * 1000 + i, warn)
            for i in range(k)]
