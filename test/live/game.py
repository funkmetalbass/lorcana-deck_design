"""Five moments of a bot game, as data for mock_page.html. They are the real
ones from a Dec 31 game (Ruby/Steel Locations): log lines, hands and boards."""
BEAST, SH = "Beast - Snowfield Troublemaker", "Sleepy Hollow - The Bridge"
DASH, JEB = "Dash Parr - Super Fast", "Jebidiah Farnsworth - Cookie"
FLASH, TOUL, LILO = ("Flash - Efficient Clerk", "Toulouse - Rough and Tumble",
                     "Lilo - Bundled Up")
ODASH, RANDALL = "Dash Parr - Dodgeball Dynamo", "Randall Boggs - Envious Coworker"
VIXEY, SILVER = "Vixey - Expert Fisher", "John Silver - Greedy Treasure Seeker"

OPENING = [DASH, JEB, DASH, FLASH, SH, BEAST, TOUL]


def begin(n, who):
    return [f"Turn {n} {who} turn begins", "Ready step: cards readied", "Set step"]


LOG1 = ["You kept your hand", "Opponent mulliganed 3 cards", "Game started!",
        *begin(1, "Your"), f"You added [{DASH}] to ink"]
LOG5 = LOG1 + [
    "You ended your turn", *begin(2, "Opponent's"), "Draw step", "Opponent drew a card",
    f"Opponent added [{JEB}] to ink", f"Opponent played [{ODASH}] (cost 1)",
    "Opponent ended their turn", *begin(3, "Your"), "Draw step", f"You drew [{JEB}]",
    f"You added [{DASH}] to ink", f"You played [{BEAST}] (cost 2)", "You ended your turn",
    *begin(4, "Opponent's"), "Draw step", "Opponent drew a card",
    "Opponent added [Cheshire Cat - Inexplicable] to ink",
    f"Opponent played [{RANDALL}] (cost 2)",
    f"Opponent quested with [{ODASH}] (+1 {{Lore}}, 0 -> 1)", "Opponent ended their turn",
    *begin(5, "Your"), "Draw step", f"You drew [{LILO}]", f"You added [{JEB}] to ink",
    f"You played [{SH}] (cost 3)"]
QUEST = f"You quested with [{BEAST}] (+1 {{Lore}}, 0 -> 1)"
CHAL = f"Opponent challenged [{SH}] with [{RANDALL}]"
LOG7 = LOG5 + [
    {"s": QUEST, "undone": True}, "You ended your turn", *begin(6, "Opponent's"),
    "Draw step", "Opponent drew a card", "Opponent added [Cheshire Cat - Inexplicable] to ink",
    f"Opponent played [{VIXEY}] (cost 3)", f"Opponent chose [{BEAST}] (STEALING IN)",
    f"[{VIXEY}]'s STEALING IN returns [{BEAST}] to hand", f"[{BEAST}] returned to your hand",
    CHAL, CHAL + f" | 3 {{Strength}} dealt 3 dmg to [{SH}] (3/6 {{Willpower}}), "
                 "took 0 dmg (0/1 {Willpower})",
    f"Opponent quested with [{ODASH}] (+1 {{Lore}}, 1 -> 2)", "Opponent ended their turn",
    *begin(7, "Your"), "Draw step", f"You drew [{SILVER}]", f"You added [{TOUL}] to ink",
    f"You played [{BEAST}] (cost 2)", f"You moved [{BEAST}] to [{SH}]"]


def c(name, *badges, exerted=False, **kw):
    return {"name": name, "badges": list(badges), "exerted": exerted, **kw}


def me(lore, ink, hand, deck, play=(), new=None):
    return {"lore": lore, "ink": ink, "hand": hand, "deck": deck, "play": list(play),
            "newInk": new}


OPP5 = me(1, [0, 2], 5, 51, [c(ODASH, exerted=True), c(RANDALL, "+2", "Drying")], "Cheshire Cat")

STATES = [
    {"mulligan": True, "log": [], "me": me(0, [0, 0], OPENING, 53),
     "opp": me(0, [0, 0], 7, 53)},
    {"log": LOG1, "me": me(0, [1, 1], [JEB, DASH, FLASH, SH, BEAST, TOUL], 53, (), "Dash Parr"),
     "opp": me(0, [0, 0], 7, 53)},
    # quested: Beast on its side, next to a location; a card preview is open
    {"log": LOG5 + [QUEST], "preview": SH,
     "me": me(1, [0, 3], [FLASH, TOUL, JEB, LILO], 51,
              [c(SH, location=True), c(BEAST, exerted=True)], "Jebidiah Farnsworth"),
     "opp": OPP5},
    # the quest was taken back
    {"log": LOG5 + [{"s": QUEST, "undone": True}], "questable": 1,
     "me": me(0, [0, 3], [FLASH, TOUL, JEB, LILO], 51,
              [c(SH, location=True), c(BEAST)], "Jebidiah Farnsworth"),
     "opp": OPP5},
    # Beast at a damaged location
    {"log": LOG7,
     "me": me(0, [1, 4], [FLASH, JEB, LILO, SILVER], 50,
              [c(SH, "-3", location=True, here=[c(BEAST, "Drying")])], "Toulouse"),
     "opp": me(2, [0, 3], 4, 50, [c(ODASH, exerted=True), c(RANDALL, "+2", exerted=True),
                                  c(VIXEY, "Drying")], "Cheshire Cat")},
]
