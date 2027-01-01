"""Applying actions for Game.

Part of the Game class, which lorcana/engine.py assembles from GameCore,
ActionsMixin and ApplyMixin. Methods moved verbatim from engine.py.
"""
from .. import abilities, schema
from ..checkmode import CheckFailure, ENABLED as _CHECK
from ..state import CharInPlay, ItemInPlay, LocInPlay
from .core import _sch3_any_discard_play


class ApplyMixin:
    """Applying an action: apply(), playing cards, singing, questing,
    challenges."""

    # ---------- action application ----------
    # Trailing choice elements an action may carry; Game.apply strips them.
    #   ("decline", ids)     -- optional "you may" abilities declined
    #   ("siphon", "refuse") -- don't pay for an opposing Source of the Vine
    CHOICE_KINDS = ("decline", "siphon")

    def apply(self, action):
        if _CHECK and self._memo is not None:
            raise CheckFailure("apply() called inside a frozen (read-only) "
                               "window; see lorcana/memo.py")
        choices = {}
        while len(action) > 1 and isinstance(action[-1], tuple) and action[-1] \
                and action[-1][0] in self.CHOICE_KINDS:
            choices[action[-1][0]] = action[-1][1]
            action = action[:-1]
        if not choices:
            self._apply(action)
            self.check_lore_win()
            return
        self.declines = frozenset(choices.get("decline", ()))
        self.action_choices = choices
        try:
            self._apply(action)
            self.check_lore_win()
        finally:
            self.declines = frozenset()
            self.action_choices = {}

    def _apply(self, action):
        p = self.active
        pl = self.players[p]
        kind = action[0]

        if kind == "pass":
            self.end_turn()
            return

        if kind == "ink":
            from_discard = len(action) > 2 and action[2] == "discard"
            if from_discard:
                # Moana ANCESTRAL LEGACY: pull the inked card from the discard.
                card = next(c for c in pl.discard if c.name == action[1])
                pl.discard.remove(card)
            else:
                card = self._hand_card(p, action[1])
                pl.hand.remove(card)
            pl.ink_cards.append(card)
            pl.ink_total += 1
            self.card_inked(p)
            # Daisy Duck - Paranormal Investigator STRANGE HAPPENINGS: while
            # she is exerted, cards enter opponents' inkwells exerted
            if not schema.opponent_forces_exerted_ink(self, p):
                pl.ink_ready += 1
            schema.note_ink(self, p)
            self.turn_flags.add("inked")
            self.emit(f"P{p} inks {card.name}" + (" (from discard)" if from_discard else "")
                      + f" ({pl.ink_ready}/{pl.ink_total})")
            return

        if kind == "play":
            card = self._hand_card(p, action[1])
            params = dict(action[2]) if len(action) > 2 and action[2] else {}
            self._play_card(p, card, params)
            return

        if kind == "play_discard":
            card = next(c for c in pl.discard if c.name == action[1])
            pl.discard.remove(card)
            # Remember Me's same-name lock; The Horned King has none
            if ("play_from_discard", p) in self.turn_flags \
                    and not _sch3_any_discard_play(self, p):
                self.turn_flags.add(("remembered", p, card.base_name))
            self.emit(f"P{p} plays {card.name} from discard")
            self._play_card(p, card, {"exerted": True}, from_hand=False)
            return

        if kind == "sing":
            card = self._hand_card(p, action[1])
            singers = [c for c in self.my_chars(p)
                       if not c.exerted and self.is_dry(c)
                       and not self._no_sing(c) and not self._no_solo_sing(c)
                       and abilities.singer_value(self, c) >= card.cost]
            # A singer with an unused sing trigger (MASH-UP, KARAOKE QUEEN,
            # CROWD PLEASER, ...) first; then the lowest Lore, so the best
            # questers stay ready; then the most expensive.
            singer = max(singers, key=lambda c: (
                abilities.sing_trigger_ready(self, c), -self.eff_lore(c),
                c.card.cost))
            singer.exerted = True
            self.emit(f"{singer.card.base_name} sings {card.name}")
            # Play the song FIRST, then resolve sing triggers (MASH-UP,
            # KARAOKE QUEEN). Resolving on_sing first let a MASH-UP-chained
            # song (e.g. Strike A Good Match) discard the still-in-hand sung
            # card, which either crashed _play_card's hand.remove or, with a
            # tolerant remove, duplicated the card into the discard.
            # record who sang, as Sing Together does ("if a character sang
            # this song" -- People Gonna Come Here)
            self.singers = [singer.uid]
            try:
                self._play_card(p, card, {}, free=True, sung=True)
            finally:
                self.singers = []
            if singer.uid in self.chars:
                abilities.on_sing(self, p, singer, card)
                schema.dispatch_sing(self, p, singer, card)
                schema.dispatch_exert(self, singer)
            return

        if kind == "cast":
            # Spells (Set 15): like singing, but by the character's own cost
            card = self._hand_card(p, action[1])
            caster = self.chars[action[2]]
            caster.exerted = True
            self.emit(f"{caster.card.base_name} casts {card.name}")
            self._play_card(p, card, {"cast_by": caster.uid}, free=True)
            if caster.uid in self.chars and self.winner is None:
                schema.dispatch_cast(self, p, caster, card)
                schema.dispatch_exert(self, caster)
            return

        if kind == "sing_together":
            card = self._hand_card(p, action[1])
            need = card.sing_together_cost or card.cost
            # singers with an unused sing trigger first, as in a single Sing
            pool = sorted([c for c in self.my_chars(p) if not c.exerted
                           and self.is_dry(c) and not self._no_sing(c)],
                          key=lambda c: (
                              not abilities.sing_trigger_ready(self, c, True),
                              self.eff_lore(c),
                              -abilities.singer_value(self, c)))
            total, chosen = 0, []
            for c in pool:
                if total >= need:
                    break
                chosen.append(c); total += abilities.singer_value(self, c)
            for c in chosen:
                c.exerted = True
            self.emit(f"Sing Together: {[c.card.base_name for c in chosen]} sing {card.name}")
            # Expose who sang so the song's own effect can act on them (I2I
            # readies them). Cleared afterwards so it never leaks.
            self.singers = [c.uid for c in chosen]
            try:
                self._play_card(p, card, {}, free=True, sung=True)
            finally:
                self.singers = []
            for c in chosen:
                if c.uid in self.chars:
                    abilities.on_sing(self, p, c, card)   # MASH-UP, KARAOKE QUEEN
                if c.uid in self.chars:
                    schema.dispatch_sing(self, p, c, card, together=True)
                    schema.dispatch_exert(self, c)
            return

        if kind == "quest":
            ch = self.chars[action[1]]
            surcharge = abilities.action_ink_surcharge(self, ch)
            if surcharge:
                if self.players[p].ink_ready < surcharge:
                    return
                self.pay_ink(p, surcharge)
                self.emit(f"{ch.card.base_name} pays {surcharge} ink to act (LOW BATTERIES)")
            choice = action[2] if len(action) > 2 else None
            ch.exerted = True
            self.turn_flags.add(("quested", p))      # Inkcaster Skates
            self.turn_flags.add(("quested_uid", ch.uid))   # Isabela - Golden Child
            self.gain_lore(p, self.eff_lore(ch), f"{ch.card.base_name} quests")
            if self.winner is None:
                schema.dispatch_exert(self, ch)
                abilities.on_quest(self, ch, sh_banish=(choice == "sh_banish"),
                                   choice=choice)
            return

        if kind == "challenge":
            atk = self.chars[action[1]]
            surcharge = abilities.action_ink_surcharge(self, atk)
            if surcharge:
                if self.players[p].ink_ready < surcharge:
                    return
                self.pay_ink(p, surcharge)
                self.emit(f"{atk.card.base_name} pays {surcharge} ink to act (LOW BATTERIES)")
            self.turn_flags.add(("challenged", p))
            # distinct tag: the existing one records the player, this records
            # which character challenged, for "only one character can
            # challenge each turn"
            self.turn_flags.add(("challenger_uid", atk.uid))
            self._challenge(atk, action[2], action[3])
            return

        if kind == "boost":
            what, uid = action[1], action[2]
            obj = self.chars[uid] if what == "char" else self.locs[uid]
            n = abilities.boost_cost(obj.card)
            self.pay_ink(p, n)
            card = pl.deck.pop()
            if what == "char":
                obj.boosted.append(card)
            else:
                obj.under.append(card)
            self.turn_flags.add(("boost", uid))
            self.emit(f"P{p} boosts {obj.card.base_name} "
                      f"({len(obj.boosted) if what=='char' else len(obj.under)} under)")
            abilities.on_boost(self, p, obj)
            return

        if kind == "activate":
            abilities.apply_activated(self, p, action)
            return

        if kind == "move":
            ch = self.chars[action[1]]
            loc = self.locs[action[2]]
            choice = action[3] if len(action) > 3 else None
            if not schema.location_free_move_for(self, loc, ch):
                _d = schema.move_discount(self, ch)
                if _d:
                    schema.note_move_discount_used(self, ch)
                _d += schema.location_move_discount(self, ch, loc)
                self.pay_ink(p, max(0, loc.card.move_cost - _d))
            self.last_move_from = ch.location
            if ch.location is not None:      # where it was (legal_actions' free-move guard)
                self.turn_flags.add(("visited", ch.uid, ch.location))
            ch.location = loc.uid
            self.emit(f"{ch.card.base_name} moves to {loc.card.base_name}")
            abilities.on_move(self, ch, loc, zoo_draw=(choice != "zoo_skip"))
            return

        raise ValueError(f"unknown action {action}")

    def _challenge(self, attacker, kind, uid):
        attacker.exerted = True
        _d = self.chars.get(uid) if kind == "char" else None
        # "whenever this character challenges a damaged character" watchers
        # run after the challenge and read this snapshot
        self.last_challenge = (attacker.uid, uid,
                               _d is not None and _d.damage > 0)
        if _d is not None:
            schema.pre_challenge(self, attacker, _d)   # Tiana - RO
        schema.dispatch_exert(self, attacker)          # Tinker Bell - RotGF
        if attacker.uid not in self.chars:
            return
        # "While being challenged" statics (Enchantress TRUE FORM) read this.
        self.challenge_ctx = (attacker.uid, uid)
        try:
            return self._challenge_inner(attacker, kind, uid)
        finally:
            self.challenge_ctx = None

    def _challenge_inner(self, attacker, kind, uid):
        self._in_challenge_damage = True
        try:
            return self._challenge_damage(attacker, kind, uid)
        finally:
            self._in_challenge_damage = False

    def _challenge_damage(self, attacker, kind, uid):
        # Dale SPIKE SUIT: your characters deal challenge damage with their
        # Willpower instead of their Strength (abilities.challenge_damage).
        atk = abilities.challenge_damage(self, attacker) \
            + abilities.challenger_bonus(self, attacker)
        if kind == "loc":
            loc = self.locs.get(uid)
            if loc is None:
                return
            atk += schema.loc_challenge_bonus(self, attacker)
            self.emit(f"{attacker.card.base_name} challenges {loc.card.base_name} for {atk}")
            dmg = max(0, atk - abilities.location_resist(self, loc))
            loc.damage += dmg
            if loc.damage >= self.eff_loc_willpower(loc):
                self.banish_loc(loc)
                schema.dispatch_location_challenged_banished(self, loc)
            return
        defender = self.chars.get(uid)
        if defender is None:
            return
        self.emit(f"{attacker.card.base_name}({atk}) challenges "
                  f"{defender.card.base_name}({abilities.challenge_damage(self, defender)})")
        # KID-TASTROPHE!: no damage is dealt in that challenge
        if abilities.kid_tastrophe(self, attacker, defender):
            self.emit(f"KID-TASTROPHE! banishes {defender.card.base_name}")
            self.banish_char(defender, cause="challenge")
            return
        # Scrooge ON THE MOVE: challenged -> return to hand, no damage dealt.
        if abilities.defender_returns_when_challenged(self, attacker, defender):
            return
        dmg_to_def = abilities.replace_damage(self, defender, atk, True)
        dmg_to_def = max(0, dmg_to_def - self.eff_resist(defender))
        # the attacker is challenging, not being challenged (Hercules - Mighty
        # Leader EVER VIGILANT / EVER VALIANT prevent this damage)
        dmg_to_atk = abilities.replace_damage(self, attacker,
                                              abilities.challenge_damage(self, defender), False)
        dmg_to_atk = max(0, dmg_to_atk - self.eff_resist(attacker))
        # Beast DYNAMIC MANEUVER / Rafiki ANCIENT SKILLS: the attacker takes
        # no damage from this challenge.
        if abilities.attacker_takes_no_challenge_damage(self, attacker, defender):
            dmg_to_atk = 0
        # Schema-driven immunity (Mulan - Standing Her Ground). Applied here
        # rather than in deal_damage: challenge damage is dealt to both sides
        # simultaneously and only then resolved into banishes, so routing it
        # through deal_damage would change the outcome of trades.
        if schema.takes_no_challenge_damage(self, defender) \
                or schema.takes_no_damage(self, defender):
            dmg_to_def = 0
        if schema.takes_no_challenge_damage(self, attacker) \
                or schema.takes_no_damage(self, attacker):
            dmg_to_atk = 0
        defender.damage += dmg_to_def
        attacker.damage += dmg_to_atk
        if dmg_to_def > 0:
            schema.dispatch_damaged(self, defender, dmg_to_def)
        if dmg_to_atk > 0:
            schema.dispatch_damaged(self, attacker, dmg_to_atk)
        if dmg_to_def > 0:
            schema.dispatch_challenge_damage_dealt(self, attacker, defender,
                                                  dmg_to_def)
        def_dies = defender.damage >= self.eff_willpower(defender)
        if def_dies and abilities.heroic_sacrifice(self, defender):
            def_dies = False       # saved before any "banishes" trigger
        atk_dies = attacker.damage >= self.eff_willpower(attacker)
        # EVEN THE SCORE / PUNY PIRATE! fire on the challenge outcome itself,
        # including mutual trades (unlike after_challenge_banish, which only
        # fires for a clean one-sided banish).
        abilities.on_challenge_banish(self, attacker, defender, atk_dies, def_dies)
        if def_dies:
            self.banish_char(defender, cause="challenge")
        if atk_dies:
            self.banish_char(attacker, cause="challenge")
        # CHEAP SHOT (banisher must survive and be at Nomanisan)
        if def_dies and not atk_dies:
            abilities.after_challenge_banish(self, attacker)
        elif atk_dies and not def_dies:
            abilities.after_challenge_banish(self, defender)
        abilities.on_challenge(self, attacker, defender)

    def _hand_card(self, p, name):
        for c in self.players[p].hand:
            if c.name == name:
                return c
        raise ValueError(f"{name} not in hand of P{p}")

    def _play_card(self, p, card, params, free=False, sung=False, from_hand=True):
        """Player p plays `card`. from_hand: take it out of their hand; pass
        False when the caller took it from the deck, discard or inkwell. All
        copies of a card are one Card object, so otherwise another copy in
        hand would be removed and lost.

        Returns what it put into play, for "and it ..." follow-ups, or None
        for an action or if it has already left play. Use this instead of
        looking the card up: that can find an older copy."""
        pl = self.players[p]
        paid = 0
        shift_uid = params.get("shift")
        drops_before = pl.ink_drops
        if params.get("drop_shift"):
            # Baymax - Amped Up: "Shift: Remove 2 ink drops"
            free = True
            self.remove_ink_drops(p, 2)
        if params.get("alt_shift"):
            # Maleficent & Diablo FOOLS!: bottom 5 character cards from discard
            free = True
            schema.pay_alt_shift(self, p, card)
        if params.get("discard_shift"):
            # "Shift: Discard a song card" and kin
            free = True
            schema.pay_discard_shift(self, p, card)
        if not free:
            if shift_uid is not None or params.get("shift_item") is not None:
                paid = self.shift_price(p, card, params)
                # spend "next character you shift" discounts
                self.discounts = [d for d in self.discounts
                                  if not (d["owner"] == p and d.get("filt") == "shift")]
            else:
                paid = self.play_cost(p, card)
                self.consume_discounts(p, card)
                abilities.consume_static(self, p, card)
            if params.get("use_drop") and paid >= 1 and pl.ink_drops >= 1:
                self.remove_ink_drops(p, 1)
                self.pay_ink(p, paid - 1)
            else:
                self.pay_ink(p, paid)
        # "if you removed an ink drop to play this" reads this
        params["_drop_used"] = pl.ink_drops < drops_before
        if from_hand and card in pl.hand:
            pl.hand.remove(card)
        _alt = schema.alt_cost_available(self, p, card)
        if _alt is not None:
            schema.pay_alt_cost(self, p, card, _alt)
        self.cards_played[p] += 1
        if card.is_action:
            # count actions this turn (Belle - Exceptional Writer: "whenever
            # you play a third action"); recorded before the watchers run
            self.turn_flags.add(("played_action_n", p, self.cards_played[p]))
        # "whenever you pay N Ink or less to play a card" (Babyhead). A free
        # play counts as paying 0.
        schema.dispatch_cheap_play(self, p, card, 0 if free else paid)
        self.emit(f"P{p} plays {card.name}" + (" (shift)" if shift_uid else "") +
                  (f" paying {paid}" if not free else " (free)"))

        obj = None
        if card.is_character:
            shifted_from = None
            if params.get("shift_item") is not None:
                # Posey - Vampire Potato: Potato Shift onto an item. The item
                # goes under the new character, which enters play normally.
                it = next((i for i in self.items[p]
                           if i.uid == params["shift_item"]), None)
                if it is not None:
                    self.items[p].remove(it)
                obj = CharInPlay(self.next_uid(), card, p, self.turn, False)
                if it is not None:
                    obj.under.append(it.card)
                    obj.under.extend(it.under)
                self.chars[obj.uid] = obj
                params["shift"] = obj.uid          # it was played via Shift
            elif shift_uid is not None and shift_uid in self.chars:
                base = self.chars[shift_uid]
                shifted_from = base.card
                # Duo Shift: the second character is also absorbed
                other_uid = params.get("duo_other")
                if other_uid is not None and other_uid in self.chars:
                    other = self.chars.pop(other_uid)
                    base.under.append(other.card)
                    base.under.extend(other.under)
                    base.boosted.extend(other.boosted)
                    self.emit(f"Duo Shift absorbs {other.card.base_name}")
                base.under.append(base.card)
                self.set_card(base, card)  # same character: keeps damage/exert/dry/location
                obj = base
                if params.get("temporary"):
                    # Temporary Shift: revert to the previous form at end of turn
                    self.effects.append({"kind": "temp_shift", "target": base.uid,
                                         "amount": 0, "until": "eot"})
            else:
                # "This character enters play exerted" (Priscilla -
                # Efficient Clerk) as well as the optional Bodyguard choice.
                exerted = bool(params.get("exerted")) \
                    or schema.static_enters_exerted(card) \
                    or schema.forced_enter_exerted(self, p, card)
                staff = ("staff_next", p) in self.turn_flags
                if staff:
                    self.turn_flags.discard(("staff_next", p))
                    exerted = True
                obj = CharInPlay(self.next_uid(), card, p, self.turn, exerted)
                if staff:
                    # Powhatan's Staff STEP FORWARD
                    self.effects.append({"kind": "bodyguard", "target": obj.uid,
                                         "amount": 0, "until": p})
                # Characters that arrive already damaged (Zeus - Defiant God).
                obj.damage += schema.static_enters_damage(card) \
                    + schema.opposing_enters_damage(self, p, card)
                self.chars[obj.uid] = obj
        elif card.is_location:
            obj = LocInPlay(self.next_uid(), card, p)
            self.locs[obj.uid] = obj
        elif card.is_item:
            obj = ItemInPlay(self.next_uid(), card, p, self.turn)
            if schema.static_enters_exerted(card) \
                    or schema.forced_enter_exerted(self, p, card):
                obj.exerted = True
                self.emit(f"{card.name} enters play exerted")
            self.items[p].append(obj)
        # actions resolve then discard
        abilities.on_play(self, p, card, obj, params)
        if card.is_character and obj is not None and shifted_from is not None:
            # "When you shift a character on top of this character" (Grandma
            # Wu, Ming Lee - Overprotective Parent, Meilin Lee - Superficially
            # Obedient): the ability of the card that was shifted onto.
            schema.dispatch_shifted_onto(self, p, shifted_from, obj)
        if card.is_action:
            pl.discard.append(card)
            schema.after_action(self, p, card)   # We Could Be Immortals
        # record what type was played this turn (for Pocahontas / Carl triggers).
        # Recorded AFTER on_play so a card's own play-trigger doesn't see itself.
        if card.is_character:
            self.turn_flags.add(("played_char", p))
            if obj is not None:
                self.turn_flags.add(("played_char_uid", obj.uid))
                # per-player count (Nick Wilde - Toy Drive Officer: "if you
                # played 2 or more characters this turn")
                self.turn_flags.add(("played_char_n", p, self.cards_played[p]))
                # "if you played a Hero character this turn" (Super Suit)
                for _cls in card.classifications:
                    self.turn_flags.add(("played_class", p, _cls))
                # "if you've played a character with cost 5 or more" (Ichabod)
                self.turn_flags.add(("played_char_cost", p, card.cost))
        elif card.is_location:
            self.turn_flags.add(("played_loc", p))
        # "whenever you pay N ink or less to play a card" triggers (free counts as 0)
        abilities.on_pay_to_play(self, p, card, paid if not free else 0, obj)
        schema.dispatch_card_played(self, p, card, obj)   # Genie - WT
        if obj is None or obj.uid in self.chars or obj.uid in self.locs \
                or any(i is obj for i in self.items[p]):
            return obj
        return None
