"""A stack leaves play together: when a permanent goes to a hand, inkwell or
deck, every card under it (Shift, Boost, abilities) goes to the same zone
(Comprehensive Rules 5.1.1.7 and 8.10.7). See Game.leave_play.

Run:  python3 test/test_stacks.py
"""
import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
import copy
import random

from lorcana import schema
from lorcana.policies import greedy_policy

db, C, FILLER = cards("infinity")
TOP = "Demona - Betrayer of the Clan"
LOW, B1, B2 = "Tod - Clever Fox", "Dash Parr - Dodgeball Dynamo", "Rafiki - Mystical Fighter"
STACK = sorted([TOP, LOW, B1, B2])


def stacked(g, owner, name=TOP, **kw):
    """`name`, shifted onto LOW and with two facedown Boost cards."""
    ch = put(g, name, owner, **kw)
    ch.under = [C(LOW)]
    ch.boosted = [C(B1), C(B2)]
    return ch


def names(pile):
    return sorted(c.name for c in pile)


def zones(g, q):
    pl = g.players[q]
    return {"hand": pl.hand, "deck": pl.deck, "discard": pl.discard, "inkwell": pl.ink_cards}


def blank():
    g = fresh()
    for pl in g.players:
        pl.deck, pl.hand, pl.discard, pl.ink_cards = [], [], [], []
        pl.ink_total = pl.ink_ready = 0
    return g


# --- Game.leave_play --------------------------------------------------------
for zone, where in (("hand", "hand"), ("inkwell", "inkwell"), ("top", "deck"),
                    ("bottom", "deck"), ("deck", "deck")):
    g = blank(); ch = stacked(g, 1); g.leave_play(ch, zone)
    z = zones(g, 1)
    check(f"leave_play {zone}: the whole stack goes there",
          names(z[where]) == STACK and not any(v for k, v in z.items() if k != where)
          and ch.uid not in g.chars, {k: names(v) for k, v in z.items()})
    if zone == "inkwell":
        check("leave_play inkwell: each card is ink, all exerted",
              g.players[1].ink_total == 4 and g.players[1].ink_ready == 0)
g = blank(); g.players[1].deck = [C("Hades - Looking for a Deal")]
g.leave_play(stacked(g, 1), "top")
check("leave_play top: its own card is on top", g.players[1].deck[-1].name == TOP)
g = blank(); g.players[1].deck = [C("Hades - Looking for a Deal")]
g.leave_play(stacked(g, 1), "bottom")
check("leave_play bottom: under the rest of the deck",
      g.players[1].deck[-1].name == "Hades - Looking for a Deal")
g = blank(); loc = put_loc(g, "Zootopia - Police Headquarters", 0); loc.under = [C(LOW)]
at = put(g, B1, 0); at.location = loc.uid
g.leave_play(loc, "hand")
check("leave_play: a location takes its cards along and characters leave it",
      names(g.players[0].hand) == sorted([LOW, loc.card.name]) and at.location is None)
g = blank(); g.banish_char(stacked(g, 1))
check("banish: the whole stack goes to discard", names(g.players[1].discard) == STACK)

# --- one card per kind of effect: (effect, whose character, where) -----------
CASES = [
    ({"type": "return_to_hand"}, 1, "hand"),
    ({"type": "return_all_opposing"}, 1, "hand"),
    ({"type": "opp_return_one"}, 1, "hand"),
    ({"type": "return_all_exerted"}, 1, "hand"),
    ({"type": "return_own_then"}, 0, "hand"),
    ({"type": "return_own_exerted_for_lore"}, 0, "hand"),
    ({"type": "opponent_scatter"}, 1, "deck"),
    ({"type": "bottom_chosen"}, 1, "deck"),
    ({"type": "opp_bottom_own_then_draw"}, 1, None),
    ({"type": "shuffle_char_draw", "amount": 0}, 1, "deck"),
    ({"type": "ink_chosen"}, 1, "inkwell"),
    ({"type": "ink_all_cheap", "max_cost": 99}, 1, "inkwell"),
    ({"type": "ink_own_chosen"}, 0, "inkwell"),
    ({"type": "each_ink_two_chars"}, 1, "inkwell"),
    ({"type": "each_ink_char"}, 1, "inkwell"),
    ({"type": "sudden_scare"}, 1, "inkwell"),
]
for eff, owner, where in CASES:
    g = blank(); ch = stacked(g, owner, exerted=True)
    schema.apply_effect(g, 0, {}, eff)
    z = zones(g, owner)
    # Kuzco's owner then draws one of the cards back
    got = names(z["deck"] + z["hand"]) if where is None else names(z[where])
    check(f"effect {eff['type']}: the whole stack goes to {where or 'deck, then a draw'}",
          got == STACK and not z["discard"], {k: names(v) for k, v in z.items()})

# --- cards implemented by hand ------------------------------------------------
for name, where in (("Mother Knows Best", "hand"), ("Put That Thing Back", "hand"),
                    ("Tigger - Bouncing All the Way", "hand"),
                    ("Milo Thatch - Getting His Hands Dirty", "hand"),
                    ("Let It Go", "inkwell"), ("Hades - Infernal Schemer", "inkwell"),
                    ("Under the Sea", "deck")):
    if C(name) is None:
        fail(f"no card {name}")
        continue
    g = blank()
    # Under the Sea wants 2 Strength or less, Tigger cost 3 or less
    top = LOW if name in ("Under the Sea", "Tigger - Bouncing All the Way") else TOP
    ch = stacked(g, 1, top)
    register(g, name)
    g.players[0].hand = [C(LOW)]            # Milo discards one
    g._play_card(0, C(name), {}, free=True)
    z = zones(g, 1)
    check(f"{name}: the whole stack goes to {where}",
          names(z[where]) == sorted([top, LOW, B1, B2]) and not z["discard"],
          {k: names(v) for k, v in z.items()})

# --- Duo Shift: both stacks end up under the new character --------------------
DUO = next(n for n, r in raw_cards().items() if "Duo Shift" in str(r))
halves = [h.strip() for h in DUO.split(" - ")[0].split("&")]
bases = [next(n for n, r in raw_cards().items() if n.split(" - ")[0] == h
              and r["CardType"] == "Character") for h in halves]
g = blank(); a, b = (put(g, n, 0) for n in bases)
a.boosted, b.boosted = [C(B1)], [C(B2)]
g.players[0].hand = [C(DUO)]; register(g, DUO)
g._play_card(0, C(DUO), {"shift": a.uid, "duo_other": b.uid}, free=True)
check("Duo Shift: Boost cards of both characters stay under the new one",
      names(a.under) == sorted(bases) and names(a.boosted) == sorted([B1, B2])
      and not g.players[0].discard, (names(a.under), names(a.boosted)))

# --- no card is lost or duplicated, over random games -------------------------
raw = raw_cards()
INKS = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]


def count(g, q):
    pl = g.players[q]
    return (len(pl.deck) + len(pl.hand) + len(pl.discard) + len(pl.ink_cards)
            + sum(1 + schema.cards_under(x)
                  for x in g.my_chars(q) + g.my_locs(q) + list(g.items[q])))


def rand_deck(rng):
    """60 cards of two inks; half of them Shift, Boost or leave-play cards."""
    inks = set(rng.sample(INKS, 2))
    pool = [n for n, r in raw.items() if set(r["InkType"].split(";")) <= inks and C(n)]
    text = {n: str(raw[n].get("Description", "")) for n in pool}
    keen = [n for n in pool if any(w in text[n] for w in (
        "Shift", "Boost", "to their player's hand", "to your hand", "inkwell",
        "bottom of their", "into their deck"))]
    pick = rng.sample(keen, 8) + rng.sample(pool, 7)
    # Each copy is its own object. Decks normally share one Card object between
    # copies, and then a free play from the deck or discard also removes a copy
    # of the same card from hand (Game._play_card), a separate known gap.
    return [copy.copy(C(n)) for n in pick for _ in range(4)]


def play_out(seeds):
    bad = []
    for seed in seeds:
        rng = random.Random(seed)
        d = [rand_deck(rng), rand_deck(rng)]
        g = Game(*d, seed=seed); g.start()
        for step in range(1500):
            if g.winner is not None:
                break
            act = greedy_policy(g, rng, 0.3)
            g.apply(act)
            got = [count(g, q) for q in (0, 1)]
            inks = [len(pl.ink_cards) == pl.ink_total for pl in g.players]
            if got != [60, 60] or not all(inks):
                bad.append((seed, step, act, got, inks))
                break
    return bad


if __name__ == "__main__":
    n = int(_sys.argv[1]) if len(_sys.argv) > 1 else 200
    bad = play_out(range(n))
    check(f"{n} random games: no card is lost or duplicated", not bad, bad[:5])
    done()
