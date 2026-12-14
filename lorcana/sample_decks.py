"""Built-in sample decks, so tests and the CLI defaults need no decklist
files on disk.

Refer to them anywhere a decklist path is accepted as ``sample:A`` or
``sample:B`` (e.g. ``python3 run.py --deck-a sample:A sim``).

  A -- Ruby/Steel Locations (Set 12 era): the "Deck A" the engine and
       tests were originally built around (my_decks/deck-A_ruby_steel_locations
       trimmed from 64 to 60 cards).
  B -- Amber/Emerald Toys (Set 13 era): rebuilt from the cards the Toys
       player used in analysis-emerald_steel/game_logs; exact counts of the
       original list are not recorded, so 4-ofs are an approximation.
"""

DECKS = {
    "A": """\
2 John Silver - Greedy Treasure Seeker
4 Carl Fredricksen - On the Move
4 Beast - Snowfield Troublemaker
4 Jack-Jack Parr - Incredible Potential
4 Pocahontas - Steadfast Traveler
2 Elsa - Concerned Sister
3 Elsa - Ice Artisan
2 Sisu - Daring Visitor
3 Boo - Energetic Child
2 Robin Hood - Capable Fighter
4 Zootopia - Police Headquarters
3 Sleepy Hollow - The Bridge
2 Fat Cat's Club - Seedy Headquarters
3 Agrabah - Marketplace
3 Illuminary Tunnels - Linked Caverns
4 Get to Safety!
3 The Cold Never Bothered Me
2 Touch the Sky
2 Windstorm
2 The Terror That Flaps in the Night
2 Look What You've Done
""",
    "B": """\
4 Woody - Jungle Guide
4 Woody - Helping a Friend
4 Woody - Waiting for a Friend
4 Woody & Buzz Lightyear - Best Buddies
4 Jessie - Lively Cowgirl
4 Rex - Protective Dinosaur
4 Alien - True Believer
4 Bullseye - Loyal Horse
3 Buzz Lightyear - Space Ranger
3 Lenny - Toy Binoculars
3 RC - Remote-Controlled Car
4 Mike Wazowski - Heroic Climber
4 Aurora - Holding Court
4 Grandmother Willow - Ancient Advisor
3 Elinor - Renowned Diplomat
4 You've Got a Friend in Me
""",
}

PREFIX = "sample:"


def is_sample(path):
    return isinstance(path, str) and path.startswith(PREFIX)


def sample_text(path):
    key = path[len(PREFIX):]
    if key not in DECKS:
        raise FileNotFoundError(f"no built-in deck {path!r}; "
                                f"choose from {', '.join(PREFIX + k for k in DECKS)}")
    return DECKS[key]
