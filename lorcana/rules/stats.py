"""Derived stats and keyword checks: Strength, Willpower, Lore, Resist,
challenge damage, Evasive / Alert / Rush / Bodyguard / Ward / Reckless /
Support and friends, Singer value, location stats.

Moved from abilities.py, which re-exports every name here (callers use
abilities.strength, g.eff_strength and so on). The @memoized ones are
computed once per decision while the game is read-only (lorcana/memo.py).
"""
from ..memo import memoized


@memoized
def strength(g, ch):
    s = ch.card.strength or 0
    s += schema.static_self_stat(g, ch, "str")
    s += schema.team_static_stat(g, ch, "str")
    s += schema.location_aura_stat(g, ch, "str")
    s += schema.colocated_aura_stat(g, ch, "str")
    name = ch.card.name
    # COUNTING COINS: +1 str/+1 will for each card under him
    if name == "Scrooge McDuck - Ghostly Ebenezer":
        s += len(ch.boosted)
    # SUPERHUMAN STRENGTH: +3 while there's a card under him
    elif name == "Hercules - Spectral Demigod" and ch.boosted:
        s += 3
    # Mr. Incredible ALWAYS UNITED: +2 str for each OTHER character you have
    if name == "Mr. Incredible - Super Strong":
        s += 2 * max(0, len(g.my_chars(ch.owner)) - 1)
    if name == "Alien - True Believer":
        s += sum(1 for c in g.my_chars(ch.owner)
                 if c.uid != ch.uid and c.card.is_toy)
    # Lumiere: your OTHER characters +1 str
    for c in g.my_chars(ch.owner):
        if c.card.name == "Lumiere - Fiery Friend" and c.uid != ch.uid:
            s += 1
    # Snow Fort THE HIGH GROUND: your characters get +1 Strength.
    for it in g.items[ch.owner]:
        if it.card.name == "Snow Fort":
            s += 1
            break
    # temp effects
    for e in g.effects:
        if e["kind"] == "str" and e["target"] == ch.uid:
            s += e["amount"]
    # opposing auras (Cruella De Vil - Style Icon INSULTING REMARK)
    s += schema.opposing_aura_stat(g, ch, "str")
    # FOREVER STRONG (Elisa Maza - Transformed Gargoyle): Strength may not be
    # reduced below the printed value. Applied last so it clamps every source
    # of reduction, but never caps a bonus.
    if s < (ch.card.strength or 0) and schema.strength_floor(g, ch):
        s = ch.card.strength or 0
    return s


@memoized
def willpower(g, ch):
    w = ch.card.willpower or 0
    w += schema.static_self_stat(g, ch, "will")
    w += schema.location_aura_stat(g, ch, "will")
    # team-granted Willpower (Mickey Mouse - Amber Champion LEADING THE WAY)
    w += schema.team_static_stat(g, ch, "will")
    if ch.location is not None:
        loc = g.locs.get(ch.location)
        if loc and loc.card.name == "Hundred Acre Wood - Hunny Campsite":
            w += 1
    if ch.card.name == "Scrooge McDuck - Ghostly Ebenezer":
        w += len(ch.boosted)
    # Woody Jungle Guide: your OTHER Toy characters +1 willpower
    for c in g.my_chars(ch.owner):
        if c.card.name == "Woody - Jungle Guide" and c.uid != ch.uid and ch.card.is_toy:
            w += 1
    return w


@memoized
def lore(g, ch):
    l = ch.card.lore
    name = ch.card.name
    if name == "The Queen - Devious Disguise":
        if g.max_opp(ch.owner, "lore") > g.players[ch.owner].lore:
            l += 2
    if name == "John Silver - Greedy Treasure Seeker":
        l += len(g.my_locs(ch.owner))
    if name == "Elsa - Ice Artisan" and ch.location is not None:
        l += 3
    # Lilo CREATIVE INSPIRATION: +1 lore while you have a Stitch in play
    if name == "Lilo - Snow Artist" and any(
            c.card.base_name == "Stitch" for c in g.my_chars(ch.owner)):
        l += 1
    # Campsite HUNNY QUEST: Hunny characters get +1 lore while here
    if ch.location is not None:
        loc = g.locs.get(ch.location)
        if loc and loc.card.name == "Hundred Acre Wood - Hunny Campsite" \
                and is_hunny(g, ch):
            l += 1
    # STICK TOGETHER: while you have 2+ OTHER Hunny characters, +2 lore
    if name == "Winnie the Pooh - Hunny Archmage" and _hunny_count(g, ch.owner, ch.uid) >= 2:
        l += 2
    # Nala DETERMINED DIVERSION: +1 Lore while she has no damage.
    if name == "Nala - Undaunted Lioness" and ch.damage == 0:
        l += 1
    # MAGICAL MIX (Winnie the Pooh & Piglet - Hunny Mages): +1 Lore for each
    # different ink type of characters you have in play. (Previously added to
    # Strength, and under a stale card name, so it never applied.)
    if name == "Winnie the Pooh & Piglet - Hunny Mages":
        inks = set()
        for c in g.my_chars(ch.owner):
            for i in str(c.card.ink_type).split(";"):
                i = i.strip()
                if i:
                    inks.add(i)
        l += len(inks)
    # Megara I'LL BE FINE: +1 Lore while there's a card under her.
    if name == "Megara - Secret Keeper" and ch.boosted:
        l += 1
    # Anna - Braving the Storm I WAS BORN READY: +1 Lore while you have
    # another Hero character in play.
    if name == "Anna - Braving the Storm":
        if any("Hero" in c.card.classifications and c.uid != ch.uid
               for c in g.my_chars(ch.owner)):
            l += 1
    # Alice - Growing Girl WHAT DID I DO?: +4 Lore while 10+ Strength.
    if name == "Alice - Growing Girl" and g.eff_strength(ch) >= 10:
        l += 4
    # schema-driven static self-lore (e.g. "While you have X, +N Lore")
    l += schema.static_self_lore(g, ch)
    # team-granted Lore (Donald Duck - Ruby Champion POWERFUL REWARD). This
    # was wired into strength() and willpower() but not lore().
    l += schema.team_static_stat(g, ch, "lore")
    # opposing auras (Don Karnage - Debonair Pirate SO SUAVE)
    l += schema.opposing_aura_stat(g, ch, "lore")
    # location auras on Lore (Andy's Room ANDY'S FAVORITE)
    l += schema.location_aura_stat(g, ch, "lore")
    for e in g.effects:
        if e["kind"] == "lore" and e["target"] == ch.uid:
            l += e["amount"]
    return max(0, l)


@memoized
def resist(g, ch):
    r = schema.static_self_resist(g, ch)
    r += schema.location_aura_stat(g, ch, "resist")   # Maui's Place of Exile
    r += schema.team_static_keyword_amount(g, ch, "resist") or 0
    r += schema.static_self_keyword_amount(g, ch, "resist") or 0
    r += schema.self_resist_per(g, ch)
    kwv = ch.card.kw("Resist")
    if isinstance(kwv, int):
        r += kwv  # printed Resist +N (generic, Phase 1)
    # Angel UNTOUCHABLE: Resist +2 while you have no cards in hand
    if ch.card.name == "Angel - Experiment 624" and not g.players[ch.owner].hand:
        r += 2
    # effect-granted Resist (We'll Save Our Village)
    for e in g.effects:
        if e["kind"] == "resist" and e["target"] == ch.uid:
            r += e["amount"]
    # Nala DETERMINED DIVERSION: Resist +1 while she has no damage.
    if ch.card.name == "Nala - Undaunted Lioness" and ch.damage == 0:
        r += 1
    # Snow Fort BARRICADE: during opponents' turns, your characters get
    # Resist +1.
    if g.active != ch.owner:
        for it in g.items[ch.owner]:
            if it.card.name == "Snow Fort":
                r += 1
                break
    # Mrs. Incredible PULL BACK: your characters gain Resist +1
    for c in g.my_chars(ch.owner):
        if c.card.name == "Mrs. Incredible - Determined Rescuer":
            r += 1
            break
    # Judy LATERAL THINKING: your Detectives get Resist +2 during your turn
    if g.active == ch.owner and has_classification(g, ch, "Detective"):
        for c in g.my_chars(ch.owner):
            if c.card.name == "Judy Hopps - Lead Detective":
                r += 2
                break
    # Owl HUNNY ALLIANCE: Resist +2 while you have another Hunny character
    if ch.card.name == "Owl - Hunny Ranger" and _hunny_count(g, ch.owner, ch.uid) >= 1:
        r += 2
    # Gopher FORTIFYING MEAL: during an OPPONENT'S turn, while Gopher is
    # exerted, your OTHER Hunny characters gain Resist +1
    if is_hunny(g, ch) and g.active != ch.owner:
        for c in g.my_chars(ch.owner):
            if c.card.name == "Gopher - Hunny Cook" and c.exerted and c.uid != ch.uid:
                r += 1
    if ch.card.name == "John Silver - Greedy Treasure Seeker":
        r += len(g.my_locs(ch.owner))
    loc = g.locs.get(ch.location)
    if loc and loc.card.name == "Castle Wyvern - Above the Clouds":
        r += 1
    return r


def challenge_damage(g, ch):
    """Damage a character deals during a challenge. Normally Strength, but
    Dale's SPIKE SUIT makes your characters deal damage with Willpower."""
    if any(c.card.name == "Dale - Ready for His Shot" for c in g.my_chars(ch.owner)):
        return g.eff_willpower(ch)
    return g.eff_strength(ch)


challenge_power = challenge_damage   # back-compat alias


def attacker_takes_no_challenge_damage(g, attacker, defender):
    """The attacker takes no damage from this challenge."""
    # Beast DYNAMIC MANEUVER: while at a location
    if attacker.card.name == "Beast - Snowfield Troublemaker" \
            and attacker.location is not None:
        return True
    # Rafiki ANCIENT SKILLS: when challenging a Hyena character
    if attacker.card.name == "Rafiki - Mystical Fighter" \
            and has_classification(g, defender, "Hyena"):
        return True
    return False


def can_challenge_ready(g, attacker, defender):
    """May `attacker` challenge the READY `defender`?"""
    # Darkwing EVILDOERS BEWARE!: can challenge ready Villain characters
    if attacker.card.name == "Darkwing Duck - Cool Under Pressure" \
            and has_classification(g, defender, "Villain"):
        return True
    # Maximus - Relentless Stallion NO ESCAPE (conditional static)
    if schema.static_self_keyword(g, attacker, "challenge_ready"):
        return True
    if schema.can_challenge_ready_filtered(g, attacker, defender):
        return True
    # One Last Hope: chosen Hero may challenge ready characters this turn
    return (any(e["kind"] == "challenge_ready" and e["target"] == attacker.uid
               for e in g.effects) if g.effects else False)


@memoized
def challenger_bonus(g, ch):
    b = (schema.team_static_keyword_amount(g, ch, "challenger") or 0) \
        + (schema.static_self_keyword_amount(g, ch, "challenger") or 0)
    kwv = ch.card.kw("Challenger")
    if isinstance(kwv, int):
        b += kwv  # printed Challenger +N (generic, Phase 1)
    for e in g.effects:
        if e["kind"] == "challenger" and e["target"] == ch.uid:
            b += e["amount"]
    loc = g.locs.get(ch.location)
    if loc and loc.card.name == "Castle Wyvern - Above the Clouds":
        b += 1
    return b


def has_classification(g, ch, what):
    """Classification, printed or granted."""
    if what in ch.card.classifications:
        return True
    # The Thunderquack VIGILANTE JUSTICE: all opposing characters gain Villain
    if what == "Villain":
        for it in g.opp_items(ch.owner):
            if it.card.name == "The Thunderquack":
                return True
    return (any(e["kind"] == "classification" and e["target"] == ch.uid
               and e.get("what") == what for e in g.effects) if g.effects else False)


def is_hunny(g, ch):
    """Hunny classification, printed or granted (Magical Hunny Staff)."""
    return has_classification(g, ch, "Hunny")


def _hunny_count(g, p, exclude_uid=None):
    return sum(1 for c in g.my_chars(p)
               if c.uid != exclude_uid and is_hunny(g, c))


@memoized
def has_evasive(g, ch):
    if schema.loses_keyword(g, ch, "evasive"):     # Captain Hook - MS
        return False
    if schema.colocated_aura_keyword(g, ch, "evasive"):
        return True
    if ch.card.kw("Evasive"):
        return True
    # NOT A FLYING TOY (Buzz Lightyear - Grounded): printed Evasive would
    # still count, but this character can never be *granted* Evasive.
    if schema.static_self_keyword(g, ch, "cant_gain_evasive"):
        return False
    # Roo ELUSIVE EXPERTISE: gains Evasive while you have another Hunny
    if ch.card.name == "Roo - Hunny Rogue" and _hunny_count(g, ch.owner, ch.uid) >= 1:
        return True
    # Peter Pan & Tinker Bell YOU CAN FLY!: your characters gain Evasive
    for c in g.my_chars(ch.owner):
        if c.card.name == "Peter Pan & Tinker Bell - Fast Friends":
            return True
    if schema.static_self_keyword(g, ch, "evasive"):
        return True
    if schema.location_aura_keyword(g, ch, "evasive"):   # The Beanstalk
        return True
    if schema.item_granted_keyword(g, ch, "evasive"):     # The Magic Feather
        return True
    return (any(e["kind"] == "evasive" and e["target"] == ch.uid for e in g.effects) if g.effects else False)


def has_alert(g, ch):
    """Alert: this character can challenge Evasive characters. It does NOT grant
    Evasive to the character itself (they remain challengeable normally)."""
    if ch.card.kw("Alert"):
        return True
    # prose-granted Alert (Angus, Minnie Mouse - Ghost Hunter, ...)
    if (any(e["kind"] == "alert" and e["target"] == ch.uid for e in g.effects) if g.effects else False):
        return True
    if schema.team_static_keyword(g, ch, "alert"):     # Robin Hood KEEN-EYED
        return True
    # Judy Hopps LATERAL THINKING: during your turn, your Detective characters
    # gain Alert and Resist +2
    if g.active == ch.owner and has_classification(g, ch, "Detective"):
        for c in g.my_chars(ch.owner):
            if c.card.name == "Judy Hopps - Lead Detective":
                return True
    return False


@memoized
def can_challenge_evasive(g, ch):
    """An attacker may challenge Evasive defenders if it has Evasive or Alert."""
    return has_evasive(g, ch) or has_alert(g, ch)


def has_rush(g, ch):
    # Flash - Efficient Clerk TAKE... YOUR... TIME: all characters lose Rush
    # and can't gain Rush, printed or granted.
    if schema.global_no_rush(g):
        return False
    if ch.card.kw("Rush"):
        return True
    if schema.static_self_keyword(g, ch, "rush") \
            or schema.team_static_keyword(g, ch, "rush") \
            or schema.location_aura_keyword(g, ch, "rush"):   # Jolly Roger
        return True
    return (any(e["kind"] == "rush" and e["target"] == ch.uid
               for e in g.effects) if g.effects else False)


@memoized
def has_bodyguard(g, ch):
    if ch.card.kw("Bodyguard"):
        return True
    if schema.team_static_keyword(g, ch, "bodyguard") \
            or schema.static_self_keyword(g, ch, "bodyguard"):   # Bashful - AK
        return True
    # timed grant (Powhatan's Staff STEP FORWARD)
    return (any(e["kind"] == "bodyguard" and e["target"] == ch.uid
               for e in g.effects) if g.effects else False)


def _is_emerald(card):
    return "Emerald" in str(card.ink_type)


def has_ward(g, ch):
    # Aurora - Dreaming Guardian PROTECTIVE EMBRACE: your OTHER characters
    # gain Ward.
    for c in g.my_chars(ch.owner):
        if c.card.name == "Aurora - Dreaming Guardian" and c.uid != ch.uid:
            return True
    if schema.static_self_keyword(g, ch, "ward") \
            or schema.team_static_keyword(g, ch, "ward") \
            or schema.location_aura_keyword(g, ch, "ward"):   # Fang - River City
        return True
    return _has_ward_base(g, ch)


def _has_ward_base(g, ch):
    """Ward: opponents can't choose this character with effects (challenges
    and non-targeted mass effects still apply). May also be granted by an
    effect (e.g. Eeyore's HUNNYTACTICS)."""
    if ch.card.kw("Ward"):
        return True
    # Goofy PROVIDE COVER: your other Emerald characters gain Ward
    if _is_emerald(ch.card):
        for g2 in g.my_chars(ch.owner):
            if g2.card.name == "Goofy - Emerald Champion" and g2.uid != ch.uid:
                return True
    return (any(e["kind"] == "ward" and e["target"] == ch.uid for e in g.effects) if g.effects else False)


def action_ink_surcharge(g, ch):
    """Extra ink that must be paid each time this character quests or
    challenges. RC - Remote-Controlled Car LOW BATTERIES: can't quest or
    challenge unless you pay 1 Ink (each time)."""
    if ch.card.name == "RC - Remote-Controlled Car":
        return 1
    return 0


def cant_challenge(g, ch):
    """Characters forbidden from challenging (Chief Powhatan STANDS HIS GROUND),
    or while a global challenge lock is active (Pocahontas - Peacekeeper
    CALMING WORDS)."""
    if ch.card.name == "Chief Powhatan - Protective Leader":
        return True
    # Adventurous (CR 8.16): this character can't challenge.
    if has_adventurous(g, ch):
        return True
    # printed "This character can't challenge" (Percy - Pupsicle) and
    # Containment Unit's lock
    if schema.static_self_keyword(g, ch, "cant_challenge") \
            or schema.contained(g, ch):
        return True
    if (any(e.get("kind") == "challenge_lock" for e in g.effects) if g.effects else False):
        return True
    return schema.opposing_cant_challenge(g, ch)


def has_adventurous(g, ch):
    """Adventurous: can't challenge; must quest each turn if able. Printed
    (Mickey Mouse - Best in Town) or granted through g.effects."""
    if ch.card.kw("Adventurous"):
        return True
    if (any(e["kind"] == "adventurous" and e["target"] == ch.uid
           for e in g.effects) if g.effects else False):
        return True
    # Queen of Hearts - Entitled Ruler: opposing characters with 0 Strength
    return schema.opposing_aura_keyword(g, ch, "adventurous")


@memoized
def has_reckless(g, ch):
    """Reckless: can't quest; must challenge each turn if able.

    Also consults g.effects so prose-granted Reckless works (Potion of Malice
    MINDLESS RAGE). Mirrors has_evasive; without this a grant_keyword entry
    naming "reckless" would be written and then silently ignored.
    """
    if schema.loses_keyword(g, ch, "reckless"):   # Maui - Soaring Demigod
        return False
    if ch.card.kw("Reckless"):
        return True
    if (any(e["kind"] == "reckless" and e["target"] == ch.uid
           for e in g.effects) if g.effects else False):
        return True
    return schema.opposing_aura_keyword(g, ch, "reckless")


@memoized
def singer_value(g, ch):
    """Cost this character counts as when singing. Printed Singer N, a
    conditional Singer from its own static (Mickey Mouse - Amber Champion
    FRIENDLY CHORUS), or a timed grant (Ancestral Guitar FROM THE HEART:
    "gains Singer and counts as having +2 cost to sing songs this turn")."""
    v = ch.card.singer_value
    sv = schema.static_self_keyword_amount(g, ch, "singer")
    if sv:
        v = max(v, sv)
    bonus = (sum(e["amount"] for e in g.effects
                if e["kind"] == "sing_bonus" and e["target"] == ch.uid) if g.effects else 0)
    if bonus:
        v = max(v, ch.card.cost + bonus)
    # Atlantica - Concert Hall: "+2 cost to sing songs while here"
    v += schema.location_aura_stat(g, ch, "sing")
    v += schema.team_static_stat(g, ch, "sing")       # Record Player HIT PARADE
    return v


def has_support(g, ch):
    if ch.card.kw("Support"):
        return True
    # conditional Support from the character's own static
    # (Nick Wilde - Providing Backup I'VE GOT THIS)
    if schema.static_self_keyword(g, ch, "support"):
        return True
    # timed grant (Translation Collar)
    if (any(e["kind"] == "support" and e["target"] == ch.uid for e in g.effects) if g.effects else False):
        return True
    # Alice - Growing Girl GOOD ADVICE: your OTHER characters gain Support.
    for c in g.my_chars(ch.owner):
        if c.card.name == "Alice - Growing Girl" and c.uid != ch.uid:
            return True
    # Minnie Mouse - Sweetheart Princess ROYAL FAVOR: your Mickey Mouse
    # characters gain Support.
    if ch.card.base_name == "Mickey Mouse":
        if any(c.card.name == "Minnie Mouse - Sweetheart Princess"
               for c in g.my_chars(ch.owner)):
            return True
    return any(it.card.name == "Ranger Plane" for it in g.items[ch.owner])


def can_enter_exerted(card):
    # Bodyguard's rules text allows entering play exerted; Mickey's LONG
    # JOURNEY and Gopher's DOWN THE HOLE are named abilities granting the same.
    return (bool(card.kw("Bodyguard"))
            or card.name in ("Mickey Mouse - Expedition Leader",
                             "Gopher - Hunny Cook",
                             "Merida - Wisp Conjurer")
            # "This character may enter play exerted" as data (Hamish,
            # Hubert & Harris STAY QUIET)
            or any(e.get("effect", {}).get("type") == "may_enter_exerted"
                   for e in schema.entries_for(card.name, "static")))


def location_lore(g, loc):
    _schema_bonus = schema.static_location_lore(g, loc)
    l = loc.card.lore
    if loc.card.name == "Illuminary Tunnels - Linked Caverns":
        if any(c.location == loc.uid for c in g.my_chars(loc.owner)):
            l += sum(1 for o in g.my_locs(loc.owner) if o.uid != loc.uid)
    # GOOD BUSINESS: +1 Willpower and +1 Lore for each card under it
    if loc.card.name == "Scrooge's Counting House - Ebenezer's Office":
        l += len(loc.under)
    return l + _schema_bonus


def location_willpower(g, loc):
    w = loc.card.willpower or 0
    if loc.card.name == "Scrooge's Counting House - Ebenezer's Office":
        w += len(loc.under)
    w += schema.item_location_will_aura(g, loc)
    w += schema.team_location_will(g, loc)
    return w


def location_resist(g, loc):
    """Launchpad STAND GUARD: your locations gain Resist +1. Also picks up any
    schema-parsed 'your locations gain Resist +N' abilities generically."""
    r = 0
    for c in g.my_chars(loc.owner):
        if c.card.name == "Launchpad - Hideout Defender":
            r += 1
    for e in g.effects:
        if e["kind"] == "resist" and e["target"] == loc.uid:
            r += e["amount"]
    r += schema.static_location_resist(g, loc)
    return r



_CANT_MOVE = "This character can't move to locations."


def can_move_to_locations(g, ch):
    """False for a character whose printed text says "This character can't
    move to locations." (Max Goof - Rockin' Teen, I JUST WANNA STAY HOME).
    Checked wherever a character could be moved to a location: the move
    action, Touch the Sky's choices, Carl's MOVING PARTNER and every schema
    effect that moves characters (they pick another character instead)."""
    return _CANT_MOVE not in ch.card.text.replace("\u2019", "'")

# schema reads these functions back (a static's condition can read
# Strength), so it is bound here, after every name above exists.
from .. import schema  # noqa: E402
