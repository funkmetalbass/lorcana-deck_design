# Three-pack cube (Jan 1, 2027)

**Format:** 945 different cards in 63 packs of 15: 48 single-ink packs (8 per ink) and 15 dual-ink packs, one per ink pair. Each player takes 3 packs fully at random (same ink allowed) and plays the 45 cards.

**Status:** all 63 packs built and balanced with the greedy AI on `main` fbf056d. Files were sent as a zip and are not pushed. Next: the MCTS run on the user's 12-core computer.

## Rules
- **User's decisions:** packs are fully random; a shift card needs 2+ shift targets in its own pack; a dual-ink pack has 5 cards of each ink plus 5 dual-ink cards, and follows every other rule too.
- **User's suggestion, adopted after testing:** 1+ action, 1+ item and 1+ location per pack.
- **Claude's additions:** a shift target must cost less than the shift card (any ink, but in the same pack); at most 3 uninkable per pack; no dual-ink cards in single-ink packs; no cards whose text needs another card by name.
- **Soft goals:** curve 4/4/3/2/2 (cost 1-2, 3, 4, 5, 6+), 8-12 characters, 2+ interaction, 1+ draw, 3+ payoffs, 9+ on-theme cards, 3+ partners for a card that needs songs, Pirates and so on.

## Dual-ink themes
Amber + Amethyst Madrigal Music, Amber + Emerald Scrappy Crowd, Amber + Ruby Racers, Amber + Sapphire Puppies, Amber + Steel Unbreakable, Amethyst + Emerald Hand Games, Amethyst + Ruby Villainous Bargains, Amethyst + Sapphire Deep Freeze, Amethyst + Steel Phantom Court, Emerald + Ruby Wonderland, Emerald + Sapphire Floodborn Inventors, Emerald + Steel Pirates, Ruby + Sapphire Scrapyard, Ruby + Steel Battle Charge, Sapphire + Steel Loyal Allies.

## Findings (greedy AI)
- Without the type rule, 38% of random decks had no location and 8% no item. With it, on-theme cards per pack went from 9.4 to 9.3.
- Random packs by ink, in win-rate points per pack: Ruby +2.7, Steel +1.3, Amethyst +0.8, Emerald 0, Amber -0.1, Sapphire -4.7. The AI may simply play Sapphire badly.
- Balanced 63-pack cube, fresh games: pack SD 1.2 points (+3.5 to -4.5); dual-ink packs average -0.6. 60 random matchups have a real spread of 4.8 points, so about 96% are between 40/60 and 60/40. Cross-pack synergy was too small to detect.
- Weakest: Madrigal Music (-4.5), Scrappy Crowd (-4.1). Strongest: Amethyst Card Draw (+3.5).
- Thin themes: Ruby Toys and Amber Toys (5 of 15 on theme), Emerald + Steel Pirates (6), Racers (7).

## Engine bug found and fixed (in the zip, not pushed)
Heihei - Expanded Consciousness crashed the game when an inkwell watcher took a card from hand while it was inking the hand (`_ink_hand` in `lorcana/schema/effects/inkwell.py`). All 931 golden games are unchanged; the registry snapshot was re-recorded.

## Files
`tools/cube_packs.py` (rate-cards, rate-duals, build, add-duals, balance, report, check, export), `cube/themes.json`, `cube/card_ratings.json`, `cube/packs.json`, `cube/packs/*.txt`, `scripts/run_cube.sh` (MCTS, resumable, about 9 h on 12 cores; `FROM=runs/cube/packs.json` starts from a finished 48-pack run), `test/test_cube_packs.py`.
