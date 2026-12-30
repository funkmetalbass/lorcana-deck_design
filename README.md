# rs_locations on Joe-ASUS-Zenbook14: STOPPED by hand or shutdown

- Updated: 2026-12-30 06:46:44 EST
- Command: `scripts/run_rs_locations.sh`
- Code: fdf436f

## Steps
```
=== STEP 0 preflight  workers=13 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-29 22:16:46]
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-29 22:16:47]
=== STEP 2 discover (MCTS 25, 6 games per matchup) [2026-12-29 22:49:14]
=== STEP 3 refine (MCTS 50, 8 games per matchup) [2026-12-30 02:02:51]
```

## baseline.md

# Field results (mcts 150 iters, 40 games per matchup, seats alternate; early stopping)

On the play = the deck went first; on the draw = it went second. Each is half of a matchup's games, so it is rougher than the win rate (at 40 games per matchup, about ±22 points for one matchup).

Early stopping: looks at 20, 30 games per matchup, z = 1.96 (alpha 0.05, Bonferroni over 1 deck(s) x 2 look(s)); 0 deck(s) dropped.

## ruby-steel_locations_plus
mean 29.6% (on the play 38.3%, on the draw 20.8%) | worst 7.5% vs emerald-steel_midrange | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| emerald-steel_midrange | 7.5% ⚠ | 3%–20% | 10.0% | 5.0% | 40 |
| amethyst-steel_shere-khan | 10.0% ⚠ | 4%–23% | 15.0% | 5.0% | 40 |
| emerald-steel_evasive | 10.0% ⚠ | 4%–23% | 10.0% | 10.0% | 40 |
| amber-amethyst_midrange | 12.5% ⚠ | 5%–26% | 15.0% | 10.0% | 40 |
| amber-emerald_aggro | 15.0% ⚠ | 7%–29% | 20.0% | 10.0% | 40 |
| emerald-sapphire_mickey-and-minnie | 17.5% ⚠ | 9%–32% | 30.0% | 5.0% | 40 |
| amethyst-ruby_midrange | 20.0% ⚠ | 10%–35% | 25.0% | 15.0% | 40 |
| amber-sapphire_detectives | 22.5% ⚠ | 12%–38% | 40.0% | 5.0% | 40 |
| amber-steel_aggro | 27.5% ⚠ | 16%–43% | 30.0% | 25.0% | 40 |
| amethyst-steel_midrange | 27.5% ⚠ | 16%–43% | 40.0% | 15.0% | 40 |
| amber-steel_lilo-stitch-song | 30.0% ⚠ | 18%–45% | 45.0% | 15.0% | 40 |
| ruby-steel_locations | 32.5% ⚠ | 20%–48% | 45.0% | 20.0% | 40 |
| amber-amethyst_merida | 37.5% ⚠ | 24%–53% | 60.0% | 15.0% | 40 |
| amethyst-emerald_retro | 37.5% ⚠ | 24%–53% | 60.0% | 15.0% | 40 |
| amber-emerald_circle | 42.5% ⚠ | 29%–58% | 45.0% | 40.0% | 40 |
| amber-sapphire_princesses | 42.5% ⚠ | 29%–58% | 50.0% | 35.0% | 40 |
| amber-ruby_actions | 60.0% | 45%–74% | 60.0% | 60.0% | 40 |
| emerald-ruby_actions | 80.0% | 65%–90% | 90.0% | 70.0% | 40 |

## ruby-steel_locations
mean 31.5% (on the play 41.7%, on the draw 21.4%) | worst 12.5% vs amber-amethyst_midrange | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 12.5% ⚠ | 5%–26% | 20.0% | 5.0% | 40 |
| amber-emerald_aggro | 12.5% ⚠ | 5%–26% | 20.0% | 5.0% | 40 |
| emerald-steel_midrange | 12.5% ⚠ | 5%–26% | 20.0% | 5.0% | 40 |
| amber-sapphire_detectives | 15.0% ⚠ | 7%–29% | 20.0% | 10.0% | 40 |
| amber-steel_aggro | 17.5% ⚠ | 9%–32% | 30.0% | 5.0% | 40 |
| emerald-steel_evasive | 17.5% ⚠ | 9%–32% | 35.0% | 0.0% | 40 |
| amethyst-ruby_midrange | 20.0% ⚠ | 10%–35% | 30.0% | 10.0% | 40 |
| amethyst-steel_midrange | 20.0% ⚠ | 10%–35% | 35.0% | 5.0% | 40 |
| amber-steel_lilo-stitch-song | 25.0% ⚠ | 14%–40% | 25.0% | 25.0% | 40 |
| amethyst-steel_shere-khan | 30.0% ⚠ | 18%–45% | 50.0% | 10.0% | 40 |
| amber-amethyst_merida | 35.0% ⚠ | 22%–50% | 50.0% | 20.0% | 40 |
| amethyst-emerald_retro | 35.0% ⚠ | 22%–50% | 50.0% | 20.0% | 40 |
| emerald-sapphire_mickey-and-minnie | 35.0% ⚠ | 22%–50% | 55.0% | 15.0% | 40 |
| ruby-steel_locations | 37.5% ⚠ | 24%–53% | 45.0% | 30.0% | 40 |
| amber-sapphire_princesses | 45.0% ⚠ | 31%–60% | 60.0% | 30.0% | 40 |
| amber-emerald_circle | 50.0% ⚠ | 35%–65% | 40.0% | 60.0% | 40 |
| amber-ruby_actions | 65.0% | 50%–78% | 75.0% | 55.0% | 40 |
| emerald-ruby_actions | 82.5% | 68%–91% | 90.0% | 75.0% | 40 |

## Summary (paired seeds; robust = mean - 1 x mean shortfall below 55%)
| deck | robust | mean | on the play | on the draw | worst | below target |
|---|---|---|---|---|---|---|
| ruby-steel_locations | 0.060 | 31.5% | 41.7% | 21.4% | 12.5% | 16 |
| ruby-steel_locations_plus | 0.025 | 29.6% | 38.3% | 20.8% | 7.5% | 16 |

## Last output
```
  3 Castle Wyvern - Above the Clouds  [Steel 2]
  3 Khan Stadium - State of the Art  [Ruby 1]
  3 Roxanne - Concert Lover  [Ruby 2]
  3 Zootopia - Police Headquarters  [Steel 1]

  total: 60 cards, inks: ['Ruby', 'Steel']
  songs: 0 (floor 0)
  1-cost permanents: 14 (floor 0)
  uninkable: 12 (max 12)
  curve: 1:14  2:26  3:12  4:4  5:4

CAVEATS
  * This is a local optimum tuned to THIS field. A deck that beats these
    opponents may fold to a different one. Re-run with a wider field.
  * Confirm the champion with `gauntlet` before trusting it, and use
    `analyze` to check its curve and loss patterns.

Champion decklist written to /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations/s2_ga.txt

(deckbuild took 11616s)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations/s2_top_1.txt  score=0.374  win rate 50.9% (on the play 53.7%, on the draw 48.1%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations/s2_top_2.txt  score=0.316  win rate 46.3% (on the play 53.7%, on the draw 38.9%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations/s2_top_3.txt  score=0.288  win rate 45.4% (on the play 48.1%, on the draw 42.6%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations/s2_top_best.txt  best ever in one generation: score=0.419  win rate 53.7% (on the play 55.6%, on the draw 51.9%)
=== STEP 3 refine (MCTS 50, 8 games per matchup) [2026-12-30 02:02:51]
```
