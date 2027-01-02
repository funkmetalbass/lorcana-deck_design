"""A frame from the recorder extension -> a Board: both sides as shown.

A frame says what is on the page and where (extension/duels-recorder/
page_reader.js). The layout gives it meaning:

  - the two "Lore" labels fix the rows; halfway between them is the line
    between the boards
  - an exerted card lies on its side (wider than tall); a location is drawn
    that way always, so it is never "exerted"
  - "-3" on a card is its damage, "Drying" means it was played this turn
  - a character drawn over a location is at that location

  - the hand card you have picked up stands higher than the rest

Checked against a recorded 22-turn game in the desktop layout. The tablet
layout (no log on the page) is read too, but is less tested. Not handled:
cards under a character (a bare number on the card), ink drops.
"""
import re
from dataclasses import dataclass, field

FACE_DOWN = "Card back"
INK_BACK = "Ink card"


@dataclass
class Permanent:
    name: str
    exerted: bool = False
    damage: int = 0
    drying: bool = False
    at: str = None          # name of the location it is at


@dataclass
class BoardSide:
    lore: int = None
    ink_ready: int = 0
    ink_total: int = 0
    hand_size: int = 0
    hand: list = field(default_factory=list)      # names; yours only
    deck: int = None
    discard: int = None     # cards in the discard pile, when its count shows
    play: list = field(default_factory=list)      # Permanents


@dataclass
class Board:
    me: BoardSide
    opp: BoardSide
    layout: str = "desktop"
    unknown: list = field(default_factory=list)   # names not in the card list


def _mid(b):
    return b["x"] + b["w"] / 2, b["y"] + b["h"] / 2


def _inside(ch, loc):
    """Share of the character's picture that lies over the location's."""
    w = min(ch["x"] + ch["w"], loc["x"] + loc["w"]) - max(ch["x"], loc["x"])
    h = min(ch["y"] + ch["h"], loc["y"] + loc["h"]) - max(ch["y"], loc["y"])
    return w * h / max(1, ch["w"] * ch["h"]) if w > 0 and h > 0 else 0.0


def read(frame, card_type):
    """The Board in `frame`, or None when it shows no table (loading, end
    screen). card_type(name) -> 'Character' / 'Location' / ... or None."""
    if len(frame.get("lore") or []) != 2:
        return None
    top, bottom = sorted(frame["lore"], key=lambda b: b["y"])
    desktop = frame.get("log") is not None
    board = Board(BoardSide(lore=bottom["n"]), BoardSide(lore=top["n"]),
                  "desktop" if desktop else "tablet")
    lore_x = _mid(top)[0]
    y_top, y_bottom = _mid(top)[1], _mid(bottom)[1]
    middle = (y_top + y_bottom) / 2
    side = lambda y: board.opp if y < middle else board.me

    ink_y = {}
    decks = {}
    for t in frame.get("texts", []):
        x, y = _mid(t)
        m = re.fullmatch(r"(\d+)/(\d+)", t["s"])
        if m:
            s = side(y)
            s.ink_ready, s.ink_total = int(m.group(1)), int(m.group(2))
            ink_y[id(s)] = y
        elif re.fullmatch(r"\d+", t["s"]) and x > 0.85 * frame["view"]["w"]:
            # The deck count sits at the outer edge; the desktop's "Quest all"
            # count is nearer the middle.
            s = side(y)
            old = decks.get(id(s))
            if old is None or abs(y - middle) > abs(old - middle):
                decks[id(s)] = y
                s.deck = int(t["s"])

        elif re.fullmatch(r"\d+", t["s"]) and desktop and abs(x - lore_x) <= 65 \
                and abs(y - middle) > abs(y_bottom - middle) + 35:
            side(y).discard = int(t["s"])

    in_play = []
    for c in frame.get("cards", []):
        x, y = _mid(c)
        s = side(y)
        row = y_top if s is board.opp else y_bottom
        out = abs(y - middle) - abs(row - middle)    # > 0: beyond the lore label
        if desktop:
            half = max(35, 0.09 * (y_bottom - y_top))
            zone = "ink" if abs(out) <= half else "edge" if out > 0 else "play"
            # a hand card you pick up rises into the ink row; it is twice the size
            if zone == "ink" and max(c["w"], c["h"]) > 0.28 * (y_bottom - y_top):
                zone = "edge"
        else:
            edge = abs(ink_y.get(id(s), row) - middle)
            zone = "edge" if abs(y - middle) > 0.68 * edge else "play"
        if zone == "ink" or c["name"] == INK_BACK:
            continue
        if zone == "edge":
            if c["name"] == FACE_DOWN:
                if s is board.opp:
                    s.hand_size += 1
            elif abs(x - lore_x) > 65 and s is board.me:   # else: a discard pile
                s.hand_size += 1
                s.hand.append(c["name"])
            continue
        if c["name"] == FACE_DOWN:
            continue
        kind = card_type(c["name"])
        if kind is None:
            board.unknown.append(c["name"])
        damage = [int(b[1:]) for b in c.get("badges", []) if re.fullmatch(r"-\d+", b)]
        p = Permanent(c["name"],
                      exerted=kind != "Location" and c["w"] > c["h"],
                      damage=max(damage, default=0),
                      drying="Drying" in c.get("badges", []))
        s.play.append(p)
        in_play.append((s, c, kind, p))
    for s, c, kind, p in in_play:
        if kind == "Location":
            continue
        over = [(_inside(c, d), q.name) for t, d, k, q in in_play
                if t is s and k == "Location"]
        if over and max(over)[0] > 0.25:
            p.at = max(over)[1]
    return board
