"""A stack leaves play together: when a permanent goes to a hand, inkwell or
deck, every card under it (Shift, Boost, abilities) goes to the same zone
(Comprehensive Rules 5.1.1.7 and 8.10.7). See Game.leave_play.

Also: every copy of a card is the same Card object, so an effect that plays or
picks one copy must not touch the others. See from_hand in Game._play_card.

Run:  python3 test/test_stacks.py
"""
import os as _os, sys as _sys
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, _ROOT)   # import lorcana from the repo root
_os.chdir(_ROOT)             # card_lists/, meta_decks/, run.py are root-relative
from helpers import *  # noqa: F401,F403  (shared harness: test/helpers.py)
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


def count(g, q):
    pl = g.players[q]
    return (len(pl.deck) + len(pl.hand) + len(pl.discard) + len(pl.ink_cards)
            + sum(1 + schema.cards_under(x)
                  for x in g.my_chars(q) + g.my_locs(q) + list(g.items[q])))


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

# --- a free play from deck, discard or inkwell leaves the copy in hand alone --
CH, IT, LC = "Stitch - New Dog", "Dinglehopper", "Zootopia - Police Headquarters"
CHAR = {"card_type": "character"}


FREE = [   # effect, the card, where it is
    ({"type": "reveal_top_play_or_discard"}, CH, "deck"),
    ({"type": "shuffle_reveal_play", "filter": CHAR}, CH, "deck"),
    ({"type": "reveal_and_play"}, CH, "deck"),
    ({"type": "reveal_play_exerted"}, CH, "deck"),
    ({"type": "reveal_top_play_free", "filter": CHAR}, CH, "deck"),
    ({"type": "look_take_item_maybe_play"}, IT, "deck"),
    ({"type": "look_play_rest_discard", "filter": CHAR, "count": 1}, CH, "deck"),
    ({"type": "closet_door"}, LC, "deck"),
    ({"type": "lets_get_dangerous"}, CH, "deck"),
    ({"type": "play_from_discard"}, CH, "discard"),
    ({"type": "play_location_free"}, LC, "discard"),
    ({"type": "play_self_from_discard", "free": True}, CH, "discard"),
    ({"type": "play_self_from_discard_exerted"}, CH, "discard"),
    ({"type": "on_milled_play_self"}, IT, "discard"),
    ({"type": "play_from_inkwell", "filter": CHAR}, CH, "inkwell"),
]


def in_play(g, q):
    return names(x for x in [o.card for o in g.my_chars(q) + g.my_locs(q) + list(g.items[q])])


for eff, name, zone in FREE:
    g = blank(); pl = g.players[0]; register(g, name); ink(g, 0, 9)
    pl.hand = [C(name)]
    if zone == "deck":
        pl.deck = [C(name)] * 3             # every card on top is a copy
    elif zone == "discard":
        pl.discard = [C(name)]
    else:
        pl.ink_cards = [C(name)] * 9
    schema.apply_effect(g, 0, {"card": C(name)}, eff)
    check(f"effect {eff['type']}: played from {zone}, the copy in hand stays",
          in_play(g, 0) == [C(name).name] and C(name) in pl.hand
          and count(g, 0) == {"deck": 4, "discard": 2, "inkwell": 10}[zone],
          (in_play(g, 0), names(pl.hand), count(g, 0)))
g = blank(); g.players[0].hand = [C(CH)] * 2; register(g, CH)
g._play_card(0, C(CH), {}, free=True)
check("a play from hand takes exactly one copy", len(g.players[0].hand) == 1)

# --- "and it ..." after a play means the new copy, not one already in play -----
FRESH = [   # effect, the card, the zone it is played from
    ({"type": "play_item_free_hand_or_discard"}, IT, "hand"),
    ({"type": "look_take_item_maybe_play"}, IT, "deck"),
    ({"type": "reveal_top_play_free", "filter": CHAR, "exerted": True}, CH, "deck"),
]
for eff, name, zone in FRESH:
    g = blank(); register(g, name)
    getattr(g.players[0], zone).append(C(name))
    place = put_item if C(name).is_item else put
    old = place(g, name, 0)
    schema.apply_effect(g, 0, {}, eff)
    both = g.my_chars(0) + list(g.items[0])
    new = [o for o in both if o is not old]
    check(f"effect {eff['type']}: the new copy is exerted, the old one isn't",
          len(new) == 1 and new[0].exerted and not old.exerted)
g = blank(); old = put(g, CH, 0); register(g, CH); g.players[0].hand = [C(CH)]
schema.apply_effect(g, 0, {}, {"type": "mystical_summon"})
new = next(c for c in g.my_chars(0) if c is not old)
check("Mystical Inkcaster: Rush and the banish go to the new copy",
      {(e["kind"], e["target"]) for e in g.effects}
      == {("rush", new.uid), ("banish_at_eot", new.uid)}, g.effects)
g = blank(); old = put_loc(g, LC, 0); register(g, LC); g.players[0].hand = [C(LC)]
ch = put(g, CH, 0); g.singers = [ch.uid]
schema.apply_effect(g, 0, {}, {"type": "play_location_free"})
check("People Gonna Come Here: the singer moves to the new copy",
      ch.location is not None and ch.location != old.uid)

# --- Buzz Lightyear - On the Way sees another copy of himself played ----------
BUZZ = "Buzz Lightyear - On the Way"


def buzz_damage(others):
    """Play a Buzz for free with `others` in play; the damage they deal."""
    g = blank(); o = put(g, "Headless Manhorse - Manny", 1); o.damage = 1
    for _ in range(others):
        put(g, BUZZ, 0)
    register(g, BUZZ); g.players[0].hand = [C(BUZZ)]
    g._play_card(0, C(BUZZ), {}, free=True)
    return o.damage - 1


got = [buzz_damage(n) for n in (0, 1, 2)]
check("Buzz: each copy already in play triggers, the new one doesn't", got == [0, 1, 2], got)

# --- picking one of several copies keeps the others ---------------------------
for eff in ({"type": "look4_one_top"}, {"type": "closet_door"},
            {"type": "look_play_rest_discard", "filter": CHAR, "rest": "bottom"}):
    g = blank(); g.players[0].deck = [C(CH)] * 4; register(g, CH)
    schema.apply_effect(g, 0, {}, eff)
    check(f"effect {eff['type']}: four copies looked at, none lost", count(g, 0) == 4, count(g, 0))

# --- no card is lost or duplicated, over random games -------------------------
raw = raw_cards()
INKS = ["Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel"]


def rand_deck(rng):
    """60 cards of two inks; half of them Shift, Boost, leave-play or
    free-play cards."""
    inks = set(rng.sample(INKS, 2))
    pool = [n for n, r in raw.items() if set(r["InkType"].split(";")) <= inks and C(n)]
    text = {n: str(raw[n].get("Description", "")) for n in pool}
    keen = [n for n in pool if any(w in text[n] for w in (
        "Shift", "Boost", "to their player's hand", "to your hand", "inkwell",
        "bottom of their", "into their deck", "for free"))]
    pick = rng.sample(keen, 8) + rng.sample(pool, 7)
    return [C(n) for n in pick for _ in range(4)]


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
