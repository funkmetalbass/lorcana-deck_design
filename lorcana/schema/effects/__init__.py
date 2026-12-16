"""Effect types, one module per family.

Every effect is an @effect("type") function taking (g, p, ctx, eff);
apply_effect (schema/core.py) looks the type up and runs it.

Where an effect lives, by its type name:
  1. ending in to_inkwell / into_inkwell: inkwell.py (the destination wins);
  2. moving or putting damage (move_damage..., put_damage...): damage.py;
  3. otherwise the family of the first action word, skipping words that only
     say who or how (each, own, opp, self, chosen, gain, lose, free, no, ...):
     "heal_then_draw_per" is a heal (damage.py), "discard_to_damage" a
     discard (deck_hand.py), "gain_ink_drop" ink (inkwell.py);
  4. types named after the one card they implement, with no action word,
     live in named.py.

  deck_hand.py    draw, discard, mill, look, reveal, tutor, shuffle, scry,
                  the top and bottom of the deck, the hand
  damage.py       deal, put, move or remove damage; heal; banish
  ready_exert.py  ready, exert, locks, entering play exerted
  lore.py         gain, lose or drain lore
  inkwell.py      put cards into an inkwell, ink, ink drops
  zones.py        return to hand, move characters, put cards under, attach
  play.py         play cards (often for free), costs, shift, sing
  stats.py        stat and keyword changes, grants, protection, quest /
                  challenge / sing restrictions
  flow.py         effects that run other effects: choose one, sequences,
                  if/then, repeats, per-singer, turn flags
  named.py        one-card effect types named after their card
  common.py       helpers several families use

schema/__init__.py imports every module here, which registers the effects.
"""
