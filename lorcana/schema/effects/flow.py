"""Effects that run other effects: choose one, sequences, if/then, repeats,
once per singer, turn flags.
"""
from ..tables import effect
from ..core import (
    _card_matches, _char_matches, _src, apply_effect, check_condition,
    discard_from_under,
)
from ..dispatch import dispatch_under_to_discard


@effect("sequence")
def _eff_sequence(g, p, ctx, eff):
    """Apply several effects as one indivisible resolution. Used for
    activated abilities whose text is more than one sentence, so the whole
    ability stays a single action with a single cost."""
    for inner in eff.get("effects") or []:
        apply_effect(g, p, ctx, inner)
        if g.winner is not None:
            return


@effect("then_if_moved")
def _eff_then_if_moved(g, p, ctx, eff):
    """Run an inner effect only if the preceding discard_to_bottom moved its
    full amount."""
    if ctx.get("_moved_full"):
        apply_effect(g, p, ctx, eff["then"])


@effect("choose_one")
def _eff_choose_one(g, p, ctx, eff):
    """Modal "choose one" (Baloo ROLL WITH IT, Tod - Playful Kit).

    Options are resolved by a fixed heuristic rather than by search: take the
    first option whose effect can actually do something, preferring the one
    that does not hand the opponent value. Symmetric options (each player
    draws / each player discards) are decided on hand sizes.
    """
    opts = eff.get("options") or []
    if not opts:
        return
    # "choose both instead" (Buzz Lightyear - Providing Cover): when the
    # upgrade condition holds this stops being a choice at all.
    if eff.get("both_if") is not None \
            and check_condition(g, p, ctx, eff["both_if"]):
        for o in opts:
            if check_condition(g, p, ctx, o.get("condition")):
                apply_effect(g, p, ctx, o)
                if g.winner is not None:
                    return
        g.emit("schema: chooses both modes")
        return
    # An option whose own condition fails is not a legal choice
    # (Firefly Swarm's second mode needs 2+ cards discarded this turn).
    opts = [o for o in opts
            if check_condition(g, p, ctx, o.get("condition"))]
    if not opts:
        return
    # Drop options that could not do anything: a targeted mode whose filter
    # matches no opposing character is a wasted choice, and picking it would
    # make the card look weaker than it is.
    def _actionable(o):
        if o.get("type") not in ("banish_chosen", "exert_chosen",
                                 "deal_damage"):
            return True
        return abilities._best_opp_char(
            g, p, cond=lambda gg, c: _char_matches(gg, c, o.get("filter")),
            notify=False) is not None
    live = [o for o in opts if _actionable(o)]
    if live:
        opts = live
    # If the player declared a mode when choosing the action, honour it --
    # that is the whole point of putting the choice in the action space.
    mode = (ctx.get("params") or {}).get("mode")
    if mode is not None:
        allopts = eff.get("options") or []
        if 0 <= mode < len(allopts):
            chosen = allopts[mode]
            if check_condition(g, p, ctx, chosen.get("condition")):
                g.emit(f"schema: chooses mode {mode} ({chosen.get('type')})")
                apply_effect(g, p, ctx, chosen)
                return
    pick = None
    for o in opts:
        t = o.get("type")
        _q = g.target_opponent(p)
        if t == "each_player_draw" and len(g.players[p].hand) \
                <= len(g.players[_q].hand):
            pick = o
            break
        if t == "opponent_discard" and len(g.players[_q].hand) > 0 \
                and len(g.players[_q].hand) >= len(g.players[p].hand):
            pick = o
            break
    if pick is None:
        pick = opts[0]
    g.emit(f"schema: chooses {pick.get('type')}")
    apply_effect(g, p, ctx, pick)


@effect("conditional_discard")
def _eff_conditional_discard(g, p, ctx, eff):
    """Discard a card only when the condition holds (Launchpad: discard
    *unless* you control Darkwing Duck)."""
    if not check_condition(g, p, ctx, eff.get("condition")):
        return
    pl = g.players[p]
    if not pl.hand:
        return
    card = abilities._worst_hand_card(g, p)
    if card is None:
        return
    pl.hand.remove(card)
    g.discard_card(p, card)
    g.emit(f"schema: discards {card.name}")


@effect("conditional")
def _eff_conditional(g, p, ctx, eff):
    """Run an effect only if a condition holds at this point of the
    resolution (second sentences like 'If you have ..., draw 2')."""
    if check_condition(g, p, ctx, eff.get("if")):
        apply_effect(g, p, ctx, eff.get("then") or {})


@effect("if")
def _if(g, p, ctx, eff):
    """Run 'then' only if 'condition' holds now (The Lamp's two halves)."""
    if check_condition(g, p, ctx, eff.get("condition")):
        if eff.get("then"):
            apply_effect(g, p, ctx, eff["then"])
    elif eff.get("else"):
        apply_effect(g, p, ctx, eff["else"])


@effect("set_turn_flag")
def _set_turn_flag(g, p, ctx, eff):
    """Remember something about this source for the rest of the turn; read
    by the turn_flag condition (Noi - Acrobatic Baby)."""
    me = _src(ctx)
    g.turn_flags.add(("lflag", eff.get("flag"), getattr(me, "uid", None)))


@effect("noop")
def _noop(g, p, ctx, eff):
    """Hidden information the engine doesn't model (The Fates - Only One
    Eye: look at the top card of each opponent's deck)."""
    return


@effect("rfd_then_if")
def _rfd_then_if(g, p, ctx, eff):
    """Return a matching card from your discard to your hand; if it also
    matches 'if_filter', run 'then' (Wreck-It Ralph - Admiral Underpants:
    a Princess -> gain 2 lore). Prefers a card that triggers the bonus."""
    pl = g.players[p]
    pool = [c for c in pl.discard if _card_matches(c, eff.get("filter"))]
    if not pool:
        return
    bonus = eff.get("if_filter")
    c = max(pool, key=lambda c: (bool(bonus and _card_matches(c, bonus)), c.cost))
    pl.discard.remove(c)
    pl.hand.append(c)
    if bonus and _card_matches(c, bonus) and eff.get("then"):
        apply_effect(g, p, ctx, eff["then"])


@effect("repeat")
def _repeat(g, p, ctx, eff):
    """Run 'effect' once per counted thing (Maleficent - Formidable Queen:
    for each of your characters named Maleficent)."""
    filt = eff.get("per_own")
    n = sum(1 for c in g.my_chars(p) if _char_matches(g, c, filt)) \
        if filt is not None else eff.get("times", 1)
    if not eff.get("effect"):
        return
    for _ in range(n):
        apply_effect(g, p, ctx, eff["effect"])
        if g.winner is not None:
            return


@effect("per_singer")
def _per_singer(g, p, ctx, eff):
    """For each character that sang this song, run 'effect' (Fantastical and
    Magical: draw a card and gain 1 lore)."""
    n = len(getattr(g, "singers", []) or [])
    for _ in range(n):
        apply_effect(g, p, ctx, eff["effect"])


@effect("discard_under_then")
def _eff_discard_under_then(g, p, ctx, eff):
    """You may put a card from under this character into your discard; if you
    do, run "then" (Tinker Bell - Return of the Giant Fairy GIANT SWIPE)."""
    me = _src(ctx)
    if me is not None and discard_from_under(g, me) is not None:
        apply_effect(g, p, ctx, eff["then"])
        dispatch_under_to_discard(g, p)


@effect("win_game")
def _eff_win_game(g, p, ctx, eff):
    """You win the game (Hades - Dark Usurper)."""
    g.emit(f"{ctx['card'].base_name}: P{p} wins the game")
    g.winner = p


# Bound at the bottom: these modules import schema themselves.
from ... import abilities  # noqa: E402
