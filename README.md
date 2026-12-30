# rs_locations_smoke on Joe-ASUS-Zenbook14: FINISHED

- Updated: 2026-12-29 22:08:44 EST
- Command: `scripts/run_rs_locations.sh`
- Code: fdf436f

## Steps
```
=== STEP 0 preflight  workers=13 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-29 22:04:28]
=== STEP 1 baseline (MCTS 10, 2 games per matchup) [2026-12-29 22:04:29]
=== STEP 2 discover (MCTS 4, 2 games per matchup) [2026-12-29 22:04:44]
=== STEP 3 refine (MCTS 4, 2 games per matchup) [2026-12-29 22:05:55]
=== STEP 4 finish (MCTS 4, 2 games per matchup) [2026-12-29 22:06:42]
=== STEP 5 final (MCTS 10, up to 2 games per matchup) [2026-12-29 22:07:36]
=== STEP 6 cut test on the champion (MCTS 5) [2026-12-29 22:08:06]
=== DONE. champion: /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_smoke/champion.txt   report: /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_smoke/final.md [2026-12-29 22:08:42]
```

## Champion
```
4 Beast - Snowfield Troublemaker
4 Castle Wyvern - Above the Clouds
4 Diablo - Watchful Raven
4 Inner Strength
4 Jebidiah Farnsworth - Cookie
4 Khan Stadium - State of the Art
4 Lilo - Bundled Up
4 Raya - Determined Explorer
4 Remote Inklands - Desert Ruins
4 Rivera Family Photo
4 Strength of a Raging Fire
4 Zootopia - Police Headquarters
3 Fat Cat's Club - Seedy Headquarters
3 John Silver - Greedy Treasure Seeker
3 Randall Boggs - Envious Coworker
3 The Game's Afoot!
```

## final.md

# Field results (mcts 10 iters, 2 games per matchup, seats alternate; early stopping)

On the play = the deck went first; on the draw = it went second. Each is half of a matchup's games, so it is rougher than the win rate (at 2 games per matchup, about ±98 points for one matchup).

Early stopping: no look below 2 games per matchup; every game was played.

## ruby-steel_locations_plus
mean 30.6% (on the play 44.4%, on the draw 16.7%) | worst 0.0% vs amber-amethyst_merida | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_merida | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-ruby_actions | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_detectives | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_princesses | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-steel_aggro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-ruby_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-steel_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-ruby_actions | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-sapphire_mickey-and-minnie | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-emerald_aggro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-emerald_circle | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amethyst-emerald_retro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-steel_shere-khan | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| emerald-steel_evasive | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| emerald-steel_midrange | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| ruby-steel_locations | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-amethyst_midrange | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |
| amber-steel_lilo-stitch-song | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |

## s4_champion
mean 30.6% (on the play 44.4%, on the draw 16.7%) | worst 0.0% vs amber-amethyst_midrange | 17 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-emerald_aggro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-ruby_actions | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_detectives | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_princesses | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-ruby_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-sapphire_mickey-and-minnie | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_evasive | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-amethyst_merida | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-emerald_circle | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-steel_aggro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-steel_lilo-stitch-song | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-emerald_retro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-steel_midrange | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-steel_shere-khan | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| emerald-ruby_actions | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| emerald-steel_midrange | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| ruby-steel_locations | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |

## s4_top_1
mean 19.4% (on the play 11.1%, on the draw 27.8%) | worst 0.0% vs amber-amethyst_merida | 17 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_merida | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_detectives | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_princesses | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-steel_aggro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-steel_lilo-stitch-song | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-emerald_retro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-ruby_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-steel_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-steel_shere-khan | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-sapphire_mickey-and-minnie | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_evasive | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-amethyst_midrange | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-emerald_aggro | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-emerald_circle | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-ruby_actions | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| ruby-steel_locations | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| emerald-ruby_actions | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |

## ruby-steel_locations
mean 36.1% (on the play 33.3%, on the draw 38.9%) | worst 0.0% vs amber-amethyst_merida | 15 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_merida | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-amethyst_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-steel_aggro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-emerald_retro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-steel_shere-khan | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-sapphire_mickey-and-minnie | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_evasive | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-emerald_aggro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-emerald_circle | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-ruby_actions | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-sapphire_detectives | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-sapphire_princesses | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-ruby_midrange | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amethyst-steel_midrange | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-steel_lilo-stitch-song | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |
| emerald-ruby_actions | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |
| ruby-steel_locations | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |

## Summary (paired seeds; robust = mean - 1 x mean shortfall below 55%)
| deck | robust | mean | on the play | on the draw | worst | below target |
|---|---|---|---|---|---|---|
| ruby-steel_locations | 0.097 | 36.1% | 33.3% | 38.9% | 0.0% | 15 |
| s4_champion | 0.036 | 30.6% | 44.4% | 16.7% | 0.0% | 17 |
| ruby-steel_locations_plus | 0.011 | 30.6% | 44.4% | 16.7% | 0.0% | 16 |
| s4_top_1 | -0.186 | 19.4% | 11.1% | 27.8% | 0.0% | 17 |

Best (robust score): s4_champion -> /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_smoke/champion.txt

## baseline.md

# Field results (mcts 10 iters, 2 games per matchup, seats alternate; early stopping)

On the play = the deck went first; on the draw = it went second. Each is half of a matchup's games, so it is rougher than the win rate (at 2 games per matchup, about ±98 points for one matchup).

Early stopping: no look below 2 games per matchup; every game was played.

## ruby-steel_locations_plus
mean 30.6% (on the play 44.4%, on the draw 16.7%) | worst 0.0% vs amber-amethyst_merida | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_merida | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-ruby_actions | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_detectives | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-sapphire_princesses | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-steel_aggro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-ruby_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-steel_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-ruby_actions | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-sapphire_mickey-and-minnie | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-emerald_aggro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-emerald_circle | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amethyst-emerald_retro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-steel_shere-khan | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| emerald-steel_evasive | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| emerald-steel_midrange | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| ruby-steel_locations | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-amethyst_midrange | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |
| amber-steel_lilo-stitch-song | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |

## ruby-steel_locations
mean 36.1% (on the play 33.3%, on the draw 38.9%) | worst 0.0% vs amber-amethyst_merida | 15 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_merida | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-amethyst_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-steel_aggro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-emerald_retro | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amethyst-steel_shere-khan | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-sapphire_mickey-and-minnie | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_evasive | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| emerald-steel_midrange | 0.0% ⚠ | 0%–66% | 0.0% | 0.0% | 2 |
| amber-emerald_aggro | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-emerald_circle | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-ruby_actions | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amber-sapphire_detectives | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-sapphire_princesses | 50.0% ⚠ | 9%–91% | 100.0% | 0.0% | 2 |
| amethyst-ruby_midrange | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amethyst-steel_midrange | 50.0% ⚠ | 9%–91% | 0.0% | 100.0% | 2 |
| amber-steel_lilo-stitch-song | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |
| emerald-ruby_actions | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |
| ruby-steel_locations | 100.0% | 34%–100% | 100.0% | 100.0% | 2 |

## Summary (paired seeds; robust = mean - 1 x mean shortfall below 55%)
| deck | robust | mean | on the play | on the draw | worst | below target |
|---|---|---|---|---|---|---|
| ruby-steel_locations | 0.097 | 36.1% | 33.3% | 38.9% | 0.0% | 15 |
| ruby-steel_locations_plus | 0.011 | 30.6% | 44.4% | 16.7% | 0.0% | 16 |

## Last output
```
NOTE: a 'universal cut' helps on average and doesn't badly hurt any single
matchup. Confirm the top candidates with a larger --games run before
committing, and remember cuts are tested one at a time (interactions
between two cuts are not captured).

(report written to /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_smoke/cuts.txt)

(gauntlet took 23s on 13 workers)
=== DONE. champion: /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_smoke/champion.txt   report: /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_smoke/final.md [2026-12-29 22:08:42]
4 Beast - Snowfield Troublemaker
4 Castle Wyvern - Above the Clouds
4 Diablo - Watchful Raven
4 Inner Strength
4 Jebidiah Farnsworth - Cookie
4 Khan Stadium - State of the Art
4 Lilo - Bundled Up
4 Raya - Determined Explorer
4 Remote Inklands - Desert Ruins
4 Rivera Family Photo
4 Strength of a Raging Fire
4 Zootopia - Police Headquarters
3 Fat Cat's Club - Seedy Headquarters
3 John Silver - Greedy Treasure Seeker
3 Randall Boggs - Envious Coworker
3 The Game's Afoot!
```
