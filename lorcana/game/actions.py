"""Legal action generation for Game.

Part of the Game class, which lorcana/engine.py assembles from GameCore,
ActionsMixin and ApplyMixin. Methods moved verbatim from engine.py.
"""
from .. import abilities, schema
from ..memo import frozen
from .core import _sch3_any_discard_play


class ActionsMixin:
    """Legal action generation: legal_actions(), challenge_targets() and
    the "you may" decline variants."""

    # ---------- action generation ----------
    def legal_actions(self, may_variants=True):
        """Every legal action for the active player. Runs in a frozen
        (read-only) window so derived stats are computed once.

        may_variants=False leaves out the variants that decline a "you may"
        ability or refuse a Siphon payment (see _add_may_variants); the
        greedy policy never picks those outside its random branch."""
        with frozen(self):
            acts = self._legal_actions()
            return self._add_may_variants(acts) if may_variants else acts

    def _legal_actions(self):
        p = self.active
        pl = self.players[p]
        acts = [("pass",)]
        seen_names = set()
        # ink (once per turn)
        if "inked" not in self.turn_flags \
                or schema.can_ink_again(self, p):
            _any_inkable = schema.all_cards_inkable(self, p)
            for card in pl.hand:
                if (card.inkable or _any_inkable) \
                        and ("ink", card.name) not in seen_names:
                    acts.append(("ink", card.name))
                    seen_names.add(("ink", card.name))
            # Moana - Curious Explorer ANCESTRAL LEGACY: you may ink inkable
            # cards from your discard as well (still just one ink per turn).
            if abilities.can_ink_from_discard(self, p):
                disc_seen = set()
                for card in pl.discard:
                    if card.inkable and card.name not in disc_seen:
                        acts.append(("ink", card.name, "discard"))
                        disc_seen.add(card.name)
        # plays
        for card in pl.hand:
            if schema.blocks_opponent_play(self, p, card):
                continue
            # Remember Me: no characters sharing a name with one played from
            # the discard this way this turn.
            if card.is_character and ("remembered", p, card.base_name) \
                    in self.turn_flags:
                continue
            key = ("play", card.name)
            if key in seen_names:
                continue
            seen_names.add(key)
            if not schema.play_requirement_met(self, p, card):
                continue      # Clawhauser EVERYONE'S BUDDY
            cost = self.play_cost(p, card)
            for params in abilities.play_param_options(self, p, card):
                pd = dict(params)
                if pd.get("drop_shift"):
                    # Baymax - Amped Up: Shift by removing 2 ink drops
                    if pl.ink_drops >= 2:
                        acts.append(("play", card.name, params))
                    continue
                if pd.get("alt_shift") or pd.get("discard_shift"):
                    acts.append(("play", card.name, params))   # free
                    continue
                if "shift" in pd or "shift_item" in pd:
                    base = self.shift_price(p, card, pd)
                else:
                    base = cost
                if pl.ink_ready >= base:
                    acts.append(("play", card.name, params))
                    # "If you removed an ink drop to play this": when ready
                    # inkwell ink alone could pay, offer paying with a drop
                    # on purpose so search can weigh the upgrade.
                    if "shift" not in pd and base >= 1 and pl.ink_drops >= 1 \
                            and pl.ink_well >= base \
                            and schema.drop_bonus_card(card):
                        acts.append(("play", card.name,
                                     tuple(params) + (("use_drop", True),)))
        # Remember Me: "for the rest of this turn, you may play characters
        # from your discard" (they enter play exerted; no Shift from discard).
        if ("play_from_discard", p) in self.turn_flags \
                or _sch3_any_discard_play(self, p):
            disc_seen = set()
            for card in pl.discard:
                if not card.is_character or card.name in disc_seen:
                    continue
                disc_seen.add(card.name)
                if ("remembered", p, card.base_name) in self.turn_flags:
                    continue
                if schema.blocks_opponent_play(self, p, card):
                    continue
                # Price it as it will be paid: with the card already out of
                # the discard (an alternate cost that bottoms a discard card,
                # like Hand-in-the-Box, must not count the card itself).
                # The probe changes the state, so the memo is off meanwhile.
                _i = pl.discard.index(card)
                _was_left = pl.discard_left
                _memo, self._memo = self._memo, None
                pl.discard.pop(_i)
                try:
                    _cost = self.play_cost(p, card)
                finally:
                    pl.discard.insert(_i, card)
                    pl.discard_left = _was_left   # a probe, not a real move
                    self._memo = _memo
                if pl.ink_ready >= _cost:
                    acts.append(("play_discard", card.name))
        # sing / sing together (generic, Phase 1: Singer N counts as cost N;
        # Sing Together threshold comes from the printed keyword)
        for card in pl.hand:
            if not card.is_song:
                continue
            if schema.blocks_opponent_play(self, p, card):
                continue      # Toulouse: songs are actions
            singers = [c for c in self.my_chars(p)
                       if not c.exerted and self.is_dry(c)
                       and not self._no_sing(c) and not self._no_solo_sing(c)
                       and abilities.singer_value(self, c) >= card.cost]
            if singers and ("sing", card.name) not in seen_names:
                acts.append(("sing", card.name))
                seen_names.add(("sing", card.name))
            st_cost = card.sing_together_cost
            if st_cost is not None:
                pool = [c for c in self.my_chars(p) if not c.exerted
                        and self.is_dry(c) and not self._no_sing(c)]
                if sum(abilities.singer_value(self, c) for c in pool) >= st_cost \
                        and ("singt", card.name) not in seen_names:
                    acts.append(("sing_together", card.name))
                    seen_names.add(("singt", card.name))
        # cast a spell for free by exerting a character (Set 15)
        for card in pl.hand:
            if not card.is_spell or ("cast", card.name) in seen_names \
                    or schema.blocks_opponent_play(self, p, card):
                continue
            seen_names.add(("cast", card.name))
            for c in abilities.spell_casters(self, p, card):
                acts.append(("cast", card.name, c.uid))
        # quests. Reckless characters can't quest (generic, Phase 1). A character
        # questing at Sleepy Hollow MAY banish it for 2 lore + Evasive -> expose
        # both choices as separate actions.
        # Build the no_quest target set once instead of rescanning self.effects
        # once per character.
        no_quest = {e["target"] for e in self.effects if e["kind"] == "no_quest"}
        for ch in self.my_chars(p):
            if schema.blocks_quest_challenge(self, ch):
                continue
            if schema.blocks_quest_by_classification(self, ch):
                continue
            if not ch.exerted \
                    and (self.is_dry(ch) or schema.can_quest_wet(self, ch)) \
                    and not schema.blocks_quest_only(self, ch) \
                    and not abilities.has_reckless(self, ch) \
                    and ("no_quest", ch.uid) not in self.turn_flags \
                    and ch.uid not in no_quest \
                    and pl.ink_ready >= abilities.action_ink_surcharge(self, ch):
                loc = self.locs.get(ch.location)
                if loc and loc.card.name == "Sleepy Hollow - The Bridge":
                    acts.append(("quest", ch.uid, "sh_keep"))
                    acts.append(("quest", ch.uid, "sh_banish"))
                elif ch.card.name == "Rapunzel & Flynn Rider - Unlikely Pair":
                    # CLEVER SWAP: expose each distinct current hand card as a
                    # discard choice, plus "discard the card just drawn".
                    for nm in abilities.clever_swap_options(self, p):
                        acts.append(("quest", ch.uid, ("swap", nm)))
                else:
                    acts.append(("quest", ch.uid))
        # challenges

        reckless_must_challenge = False
        for ch in self.my_chars(p):
            if ch.exerted or (not self.is_dry(ch) and not self.has_rush(ch)):
                continue
            if abilities.cant_challenge(self, ch):
                continue
            if pl.ink_ready < abilities.action_ink_surcharge(self, ch):
                continue
            targets = self.challenge_targets(ch)
            if targets and abilities.has_reckless(self, ch):
                reckless_must_challenge = True
            for kind, uid in targets:
                acts.append(("challenge", ch.uid, kind, uid))
        # Reckless: must challenge each turn if able -> you may not end the turn
        # while a ready Reckless character has a legal challenge.
        if reckless_must_challenge:
            acts = [a for a in acts if a[0] != "pass"]
        # Adventurous (CR 8.16.3): you can't end your turn while an
        # Adventurous character is ready and able to quest.
        elif any(a[0] == "quest" and a[1] in self.chars
                 and abilities.has_adventurous(self, self.chars[a[1]])
                 for a in acts):
            acts = [a for a in acts if a[0] != "pass"]
        # Boost N: once during your turn, pay N ink to put the top card of your
        # deck facedown under this character/location. (generic, from printed text)
        for ch in self.my_chars(p):
            n = abilities.boost_cost(ch.card)
            if n is not None and pl.ink_ready >= n and pl.deck \
                    and ("boost", ch.uid) not in self.turn_flags:
                acts.append(("boost", "char", ch.uid))
        for loc in self.my_locs(p):
            n = abilities.boost_cost(loc.card)
            if n is not None and pl.ink_ready >= n and pl.deck \
                    and ("boost", loc.uid) not in self.turn_flags:
                acts.append(("boost", "loc", loc.uid))
        # activated abilities exposed as decisions (e.g. Aladdin's granted
        # ONLY THE BOLD "exert -- gain 1 lore" on Reckless characters)
        for a in abilities.activated_actions(self, p):
            acts.append(a)
        # moves (pay move cost); a character may not move to its current location.
        # Moving to Zootopia MAY trigger draw-then-discard (once/turn) -> expose
        # both choices when the trigger is still available and drawing is possible.
        for ch in self.my_chars(p):
            for loc in self.my_locs(p):
                if not abilities.can_move_to_locations(self, ch):
                    break                       # Max Goof - Rockin' Teen
                _free = schema.location_free_move_for(self, loc, ch)
                _cost = 0 if _free else loc.card.move_cost
                if _cost:
                    _cost = max(0, _cost - schema.move_discount(self, ch)
                                - schema.location_move_discount(self, ch, loc))
                # A free move only to a location this character hasn't been
                # at this turn: with two move-cost-0 locations (Carl's House)
                # a character could otherwise move back and forth forever,
                # and the AI would never end its turn. Paid moves are
                # unlimited, since ink runs out. (Dec 30)
                if _cost == 0 and ("visited", ch.uid, loc.uid) in self.turn_flags:
                    continue
                if ch.location != loc.uid and _cost is not None \
                        and pl.ink_ready >= _cost:
                    if loc.card.name == "Zootopia - Police Headquarters" \
                            and ("zoo", loc.uid) not in self.turn_flags \
                            and pl.deck:
                        acts.append(("move", ch.uid, loc.uid, "zoo_draw"))
                        acts.append(("move", ch.uid, loc.uid, "zoo_skip"))
                    else:
                        acts.append(("move", ch.uid, loc.uid))
        return acts

    def challenge_targets(self, attacker):
        if (any(e["kind"] == "no_challenge" and e["target"] == attacker.uid
               for e in self.effects) if self.effects else False):
            return []
        if schema.blocks_quest_challenge(self, attacker):
            return []
        p = attacker.owner
        # "Each turn, only one character can challenge" applies to both
        # players and is counted per turn.
        cap = schema.challenge_limit(self, p)
        if cap is not None:
            # turn_flags holds tuples of varying length, so match on shape
            used = {f[1] for f in self.turn_flags
                    if len(f) == 2 and f[0] == "challenger_uid"}
            if len(used) >= cap and attacker.uid not in used:
                return []
        char_targets = []
        for dc in self.opp_chars(p):
            if schema.cannot_be_challenged(self, dc):
                continue
            if schema.blocks_challenge(self, attacker, dc):
                continue
            if not dc.exerted and not abilities.can_challenge_ready(self, attacker, dc):
                continue
            if self.has_evasive(dc) and not self.can_challenge_evasive(attacker):
                continue
            char_targets.append(dc)
        forced = schema.must_be_chosen(self, p)
        if forced is not None and forced in char_targets:
            char_targets = [forced]
        # Bodyguard restriction (characters only). With several opponents it
        # applies per opposing player: to challenge one of that player's
        # characters you must pick one of their Bodyguards if able.
        if self.n == 2:
            bg = [c for c in char_targets if self.has_bodyguard(c)]
            if bg:
                char_targets = bg
        else:
            bg_owners = {c.owner for c in char_targets if self.has_bodyguard(c)}
            char_targets = [c for c in char_targets
                            if c.owner not in bg_owners or self.has_bodyguard(c)]
        out = [("char", c.uid) for c in char_targets]
        for loc in self.opp_locs(p):
            if (any(e["kind"] == "no_challenge" and e["target"] == loc.uid for e in self.effects) if self.effects else False):
                continue
            # A location may itself gain Evasive (Game Preserve - Protected
            # Land), which restricts who can challenge it.
            if schema.static_location_keyword(self, loc, "evasive") \
                    and not self.can_challenge_evasive(attacker):
                continue
            # Club Door COOL CATS ONLY: locations can't be challenged by
            # characters with cost 2 or less
            if schema.location_protected_from(self, loc, attacker):
                continue
            if schema.location_unchallengeable(self, loc):   # The Wall
                continue
            out.append(("loc", loc.uid))
        return out

    def _add_may_variants(self, acts):
        """For every action that would trigger an optional ("you may")
        schema ability, add variants that decline it, so the choice is part
        of the action space and MCTS searches it rather than a heuristic
        deciding. The undecorated action accepts everything."""
        p = self.active
        pl = self.players[p]
        extra = []

        def subsets(ids):
            ids = sorted(set(ids))
            if len(ids) <= 3:
                out = []
                for mask in range(1, 1 << len(ids)):
                    out.append(tuple(i for k, i in enumerate(ids) if mask >> k & 1))
                return out
            return [(i,) for i in ids] + [tuple(ids)]

        for a in acts:
            ids = ()
            if a[0] == "play":
                card = next((c for c in pl.hand if c.name == a[1]), None)
                if card is not None:
                    ids = schema.optional_play_ids(self, p, card)
            elif a[0] == "play_discard":
                card = next((c for c in pl.discard if c.name == a[1]), None)
                if card is not None:
                    ids = schema.optional_play_ids(self, p, card)
            elif a[0] == "quest":
                ch = self.chars.get(a[1])
                if ch is not None:
                    ids = schema.optional_quest_ids(self, ch)
            elif a[0] == "pass":
                ids = schema.optional_turn_end_ids(self, p)
            for sub in (subsets(ids) if ids else ()):
                extra.append(tuple(a) + (("decline", sub),))
        acts.extend(extra)
        # Source of the Vine SIPHON: the questing player chooses whether to
        # pay 1 Ink. The plain quest pays (when affordable); the variant
        # refuses and gives the opponent the lore.
        if pl.ink_ready >= 1 and schema.opponent_has_siphon(self, p):
            acts.extend([tuple(a) + (("siphon", "refuse"),)
                         for a in acts if a[0] == "quest"])
        return acts
