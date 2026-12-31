# rs_locations_carlfix on Joe-ASUS-Zenbook14: running

- Updated: 2026-12-30 23:55:29 EST
- Command: `scripts/run_rs_locations.sh`
- Code: b2abe44
- Last sign of progress: 0 min ago
- Load: 12.09 12.15 12.09; free memory: 22.5 GB
- Processes in the run: 16, 12 of them computing

## Steps
```
=== STEP 0 preflight  workers=12 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-30 09:23:10]
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-30 09:23:10]
=== STEP 2 discover (MCTS 25, 6 games per matchup) [2026-12-30 09:56:44]
=== STEP 3 refine (MCTS 50, 8 games per matchup) [2026-12-30 13:20:42]
=== STEP 4 finish (MCTS 50, 12 games per matchup) [2026-12-30 16:16:52]
=== STEP 5 final (MCTS 150, up to 60 games per matchup) [2026-12-30 20:42:23]
=== STEP 6 cut test on the champion (MCTS 100) [2026-12-30 23:02:32]
```

## Champion
```
4 Beast - Snowfield Troublemaker
4 Dash Parr - Super Fast
4 Diablo - Watchful Raven
4 Flash - Efficient Clerk
4 Get to Safety!
4 Jebidiah Farnsworth - Cookie
4 John Silver - Greedy Treasure Seeker
4 Khan Stadium - State of the Art
4 Lilo - Bundled Up
4 Raya - Determined Explorer
4 Remote Inklands - Desert Ruins
4 Sleepy Hollow - The Bridge
4 Winterspell
3 Fat Cat's Club - Seedy Headquarters
3 Zootopia - Police Headquarters
2 Toulouse - Rough and Tumble
```

## final.md

# Field results (mcts 150 iters, 60 games per matchup, seats alternate; early stopping)

On the play = the deck went first; on the draw = it went second. Each is half of a matchup's games, so it is rougher than the win rate (at 60 games per matchup, about ±18 points for one matchup).

Early stopping: looks at 20, 30, 40, 50 games per matchup, z = 2.87 (alpha 0.05, Bonferroni over 6 deck(s) x 4 look(s)); 2 deck(s) dropped.

## s4_champion
mean 40.9% (on the play 53.0%, on the draw 28.9%) | worst 8.3% vs amber-amethyst_midrange | 13 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 8.3% ⚠ | 4%–18% | 16.7% | 0.0% | 60 |
| amethyst-ruby_midrange | 16.7% ⚠ | 9%–28% | 20.0% | 13.3% | 60 |
| amber-emerald_aggro | 20.0% ⚠ | 12%–32% | 36.7% | 3.3% | 60 |
| amber-sapphire_detectives | 20.0% ⚠ | 12%–32% | 33.3% | 6.7% | 60 |
| amethyst-steel_shere-khan | 20.0% ⚠ | 12%–32% | 23.3% | 16.7% | 60 |
| emerald-steel_evasive | 20.0% ⚠ | 12%–32% | 30.0% | 10.0% | 60 |
| emerald-steel_midrange | 23.3% ⚠ | 14%–35% | 36.7% | 10.0% | 60 |
| amethyst-steel_midrange | 26.7% ⚠ | 17%–39% | 40.0% | 13.3% | 60 |
| amber-steel_aggro | 30.0% ⚠ | 20%–43% | 43.3% | 16.7% | 60 |
| amber-steel_lilo-stitch-song | 48.3% ⚠ | 36%–61% | 66.7% | 30.0% | 60 |
| emerald-sapphire_mickey-and-minnie | 50.0% ⚠ | 38%–62% | 80.0% | 20.0% | 60 |
| ruby-steel_locations | 50.0% ⚠ | 38%–62% | 60.0% | 40.0% | 60 |
| amethyst-emerald_retro | 51.7% ⚠ | 39%–64% | 60.0% | 43.3% | 60 |
| amber-amethyst_merida | 55.0% | 42%–67% | 76.7% | 33.3% | 60 |
| amber-sapphire_princesses | 61.7% | 49%–73% | 86.7% | 36.7% | 60 |
| amber-emerald_circle | 63.3% | 51%–74% | 66.7% | 60.0% | 60 |
| amber-ruby_actions | 80.0% | 68%–88% | 83.3% | 76.7% | 60 |
| emerald-ruby_actions | 91.7% | 82%–96% | 93.3% | 90.0% | 60 |

## s4_top_best
mean 36.7% (on the play 46.5%, on the draw 26.9%) | worst 8.3% vs amber-amethyst_midrange | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 8.3% ⚠ | 4%–18% | 16.7% | 0.0% | 60 |
| amethyst-ruby_midrange | 16.7% ⚠ | 9%–28% | 10.0% | 23.3% | 60 |
| emerald-steel_evasive | 21.7% ⚠ | 13%–34% | 36.7% | 6.7% | 60 |
| amethyst-steel_shere-khan | 23.3% ⚠ | 14%–35% | 33.3% | 13.3% | 60 |
| amethyst-steel_midrange | 25.0% ⚠ | 16%–37% | 36.7% | 13.3% | 60 |
| emerald-sapphire_mickey-and-minnie | 25.0% ⚠ | 16%–37% | 36.7% | 13.3% | 60 |
| emerald-steel_midrange | 25.0% ⚠ | 16%–37% | 36.7% | 13.3% | 60 |
| amber-steel_aggro | 30.0% ⚠ | 20%–43% | 50.0% | 10.0% | 60 |
| amber-emerald_aggro | 31.7% ⚠ | 21%–44% | 46.7% | 16.7% | 60 |
| amber-sapphire_detectives | 31.7% ⚠ | 21%–44% | 53.3% | 10.0% | 60 |
| amber-amethyst_merida | 40.0% ⚠ | 29%–53% | 50.0% | 30.0% | 60 |
| amethyst-emerald_retro | 41.7% ⚠ | 30%–54% | 56.7% | 26.7% | 60 |
| amber-steel_lilo-stitch-song | 48.3% ⚠ | 36%–61% | 60.0% | 36.7% | 60 |
| amber-sapphire_princesses | 50.0% ⚠ | 38%–62% | 56.7% | 43.3% | 60 |
| amber-emerald_circle | 53.3% ⚠ | 41%–65% | 53.3% | 53.3% | 60 |
| ruby-steel_locations | 53.3% ⚠ | 41%–65% | 73.3% | 33.3% | 60 |
| amber-ruby_actions | 58.3% | 46%–70% | 53.3% | 63.3% | 60 |
| emerald-ruby_actions | 76.7% | 65%–86% | 76.7% | 76.7% | 60 |

## s4_top_1
mean 38.2% (on the play 47.8%, on the draw 28.7%) | worst 18.3% vs amber-amethyst_midrange | 15 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 18.3% ⚠ | 11%–30% | 26.7% | 10.0% | 60 |
| amber-sapphire_detectives | 18.3% ⚠ | 11%–30% | 26.7% | 10.0% | 60 |
| amethyst-steel_shere-khan | 20.0% ⚠ | 12%–32% | 26.7% | 13.3% | 60 |
| amethyst-ruby_midrange | 21.7% ⚠ | 13%–34% | 16.7% | 26.7% | 60 |
| emerald-steel_evasive | 23.3% ⚠ | 14%–35% | 40.0% | 6.7% | 60 |
| amber-emerald_aggro | 25.0% ⚠ | 16%–37% | 46.7% | 3.3% | 60 |
| emerald-steel_midrange | 25.0% ⚠ | 16%–37% | 30.0% | 20.0% | 60 |
| amethyst-steel_midrange | 28.3% ⚠ | 19%–41% | 36.7% | 20.0% | 60 |
| amber-steel_aggro | 35.0% ⚠ | 24%–48% | 53.3% | 16.7% | 60 |
| amber-amethyst_merida | 38.3% ⚠ | 27%–51% | 56.7% | 20.0% | 60 |
| amber-steel_lilo-stitch-song | 38.3% ⚠ | 27%–51% | 46.7% | 30.0% | 60 |
| amethyst-emerald_retro | 41.7% ⚠ | 30%–54% | 53.3% | 30.0% | 60 |
| ruby-steel_locations | 41.7% ⚠ | 30%–54% | 56.7% | 26.7% | 60 |
| emerald-sapphire_mickey-and-minnie | 48.3% ⚠ | 36%–61% | 66.7% | 30.0% | 60 |
| amber-sapphire_princesses | 53.3% ⚠ | 41%–65% | 66.7% | 40.0% | 60 |
| amber-emerald_circle | 58.3% | 46%–70% | 56.7% | 60.0% | 60 |
| amber-ruby_actions | 66.7% | 54%–77% | 66.7% | 66.7% | 60 |
| emerald-ruby_actions | 86.7% | 76%–93% | 86.7% | 86.7% | 60 |

## s4_top_2
mean 37.9% (on the play 46.7%, on the draw 29.1%) | worst 11.7% vs amber-amethyst_midrange | 14 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 11.7% ⚠ | 6%–22% | 16.7% | 6.7% | 60 |
| amber-sapphire_detectives | 15.0% ⚠ | 8%–26% | 20.0% | 10.0% | 60 |
| amber-emerald_aggro | 18.3% ⚠ | 11%–30% | 36.7% | 0.0% | 60 |
| amethyst-steel_shere-khan | 18.3% ⚠ | 11%–30% | 33.3% | 3.3% | 60 |
| amethyst-ruby_midrange | 20.0% ⚠ | 12%–32% | 16.7% | 23.3% | 60 |
| emerald-steel_midrange | 23.3% ⚠ | 14%–35% | 36.7% | 10.0% | 60 |
| amethyst-steel_midrange | 26.7% ⚠ | 17%–39% | 33.3% | 20.0% | 60 |
| emerald-steel_evasive | 30.0% ⚠ | 20%–43% | 43.3% | 16.7% | 60 |
| amber-steel_aggro | 33.3% ⚠ | 23%–46% | 43.3% | 23.3% | 60 |
| emerald-sapphire_mickey-and-minnie | 35.0% ⚠ | 24%–48% | 46.7% | 23.3% | 60 |
| amber-amethyst_merida | 38.3% ⚠ | 27%–51% | 53.3% | 23.3% | 60 |
| amber-steel_lilo-stitch-song | 41.7% ⚠ | 30%–54% | 56.7% | 26.7% | 60 |
| ruby-steel_locations | 41.7% ⚠ | 30%–54% | 53.3% | 30.0% | 60 |
| amber-sapphire_princesses | 50.0% ⚠ | 38%–62% | 63.3% | 36.7% | 60 |
| amethyst-emerald_retro | 56.7% | 44%–68% | 66.7% | 46.7% | 60 |
| amber-emerald_circle | 63.3% | 51%–74% | 63.3% | 63.3% | 60 |
| amber-ruby_actions | 63.3% | 51%–74% | 63.3% | 63.3% | 60 |
| emerald-ruby_actions | 95.0% | 86%–98% | 93.3% | 96.7% | 60 |

## ruby-steel_locations_plus
mean 29.4% (on the play 42.2%, on the draw 16.7%) | worst 0.0% vs amethyst-ruby_midrange | 16 matchup(s) below 55%
dropped after 20 games/matchup: R - R_leader = -0.169 ± 0.053 vs s4_champion

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amethyst-ruby_midrange | 0.0% ⚠ | -0%–16% | 0.0% | 0.0% | 20 |
| emerald-steel_evasive | 5.0% ⚠ | 1%–24% | 10.0% | 0.0% | 20 |
| emerald-steel_midrange | 5.0% ⚠ | 1%–24% | 10.0% | 0.0% | 20 |
| amber-amethyst_midrange | 15.0% ⚠ | 5%–36% | 30.0% | 0.0% | 20 |
| amber-sapphire_detectives | 15.0% ⚠ | 5%–36% | 20.0% | 10.0% | 20 |
| amber-emerald_aggro | 20.0% ⚠ | 8%–42% | 30.0% | 10.0% | 20 |
| amber-steel_aggro | 20.0% ⚠ | 8%–42% | 40.0% | 0.0% | 20 |
| amethyst-steel_midrange | 20.0% ⚠ | 8%–42% | 40.0% | 0.0% | 20 |
| emerald-sapphire_mickey-and-minnie | 25.0% ⚠ | 11%–47% | 40.0% | 10.0% | 20 |
| ruby-steel_locations | 25.0% ⚠ | 11%–47% | 30.0% | 20.0% | 20 |
| amber-steel_lilo-stitch-song | 30.0% ⚠ | 15%–52% | 40.0% | 20.0% | 20 |
| amethyst-steel_shere-khan | 30.0% ⚠ | 15%–52% | 40.0% | 20.0% | 20 |
| amber-amethyst_merida | 40.0% ⚠ | 22%–61% | 60.0% | 20.0% | 20 |
| amber-sapphire_princesses | 45.0% ⚠ | 26%–66% | 80.0% | 10.0% | 20 |
| amber-ruby_actions | 50.0% ⚠ | 30%–70% | 70.0% | 30.0% | 20 |
| amethyst-emerald_retro | 50.0% ⚠ | 30%–70% | 70.0% | 30.0% | 20 |
| amber-emerald_circle | 60.0% | 39%–78% | 70.0% | 50.0% | 20 |
| emerald-ruby_actions | 75.0% | 53%–89% | 80.0% | 70.0% | 20 |

## s3_top_1
mean 36.1% (on the play 47.6%, on the draw 24.6%) | worst 11.7% vs amber-amethyst_midrange | 15 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-amethyst_midrange | 11.7% ⚠ | 6%–22% | 13.3% | 10.0% | 60 |
| emerald-steel_evasive | 11.7% ⚠ | 6%–22% | 20.0% | 3.3% | 60 |
| amethyst-steel_shere-khan | 15.0% ⚠ | 8%–26% | 20.0% | 10.0% | 60 |
| emerald-steel_midrange | 20.0% ⚠ | 12%–32% | 26.7% | 13.3% | 60 |
| amethyst-ruby_midrange | 21.7% ⚠ | 13%–34% | 30.0% | 13.3% | 60 |
| amber-emerald_aggro | 23.3% ⚠ | 14%–35% | 33.3% | 13.3% | 60 |
| amber-sapphire_detectives | 23.3% ⚠ | 14%–35% | 40.0% | 6.7% | 60 |
| amethyst-steel_midrange | 26.7% ⚠ | 17%–39% | 43.3% | 10.0% | 60 |
| amber-steel_aggro | 30.0% ⚠ | 20%–43% | 43.3% | 16.7% | 60 |
| emerald-sapphire_mickey-and-minnie | 31.7% ⚠ | 21%–44% | 63.3% | 0.0% | 60 |
| amber-steel_lilo-stitch-song | 36.7% ⚠ | 26%–49% | 56.7% | 16.7% | 60 |
| amber-amethyst_merida | 45.0% ⚠ | 33%–58% | 60.0% | 30.0% | 60 |
| amber-sapphire_princesses | 46.7% ⚠ | 35%–59% | 53.3% | 40.0% | 60 |
| ruby-steel_locations | 48.3% ⚠ | 36%–61% | 66.7% | 30.0% | 60 |
| amethyst-emerald_retro | 50.0% ⚠ | 38%–62% | 66.7% | 33.3% | 60 |
| amber-emerald_circle | 56.7% | 44%–68% | 66.7% | 46.7% | 60 |
| amber-ruby_actions | 63.3% | 51%–74% | 63.3% | 63.3% | 60 |
| emerald-ruby_actions | 88.3% | 78%–94% | 90.0% | 86.7% | 60 |

## ruby-steel_locations
mean 32.4% (on the play 42.2%, on the draw 22.6%) | worst 6.7% vs amber-emerald_aggro | 16 matchup(s) below 55%
dropped after 30 games/matchup: R - R_leader = -0.148 ± 0.045 vs s4_champion

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-emerald_aggro | 6.7% ⚠ | 2%–21% | 13.3% | 0.0% | 30 |
| emerald-steel_midrange | 10.0% ⚠ | 3%–26% | 13.3% | 6.7% | 30 |
| emerald-steel_evasive | 13.3% ⚠ | 5%–30% | 20.0% | 6.7% | 30 |
| amber-sapphire_detectives | 16.7% ⚠ | 7%–34% | 20.0% | 13.3% | 30 |
| amethyst-steel_shere-khan | 20.0% ⚠ | 10%–37% | 40.0% | 0.0% | 30 |
| amber-amethyst_midrange | 23.3% ⚠ | 12%–41% | 40.0% | 6.7% | 30 |
| amethyst-steel_midrange | 23.3% ⚠ | 12%–41% | 40.0% | 6.7% | 30 |
| emerald-sapphire_mickey-and-minnie | 23.3% ⚠ | 12%–41% | 40.0% | 6.7% | 30 |
| amber-steel_aggro | 26.7% ⚠ | 14%–44% | 40.0% | 13.3% | 30 |
| amethyst-ruby_midrange | 30.0% ⚠ | 17%–48% | 40.0% | 20.0% | 30 |
| amber-amethyst_merida | 33.3% ⚠ | 19%–51% | 53.3% | 13.3% | 30 |
| amber-sapphire_princesses | 33.3% ⚠ | 19%–51% | 46.7% | 20.0% | 30 |
| ruby-steel_locations | 33.3% ⚠ | 19%–51% | 46.7% | 20.0% | 30 |
| amber-steel_lilo-stitch-song | 36.7% ⚠ | 22%–54% | 40.0% | 33.3% | 30 |
| amber-emerald_circle | 46.7% ⚠ | 30%–64% | 46.7% | 46.7% | 30 |
| amethyst-emerald_retro | 50.0% ⚠ | 33%–67% | 66.7% | 33.3% | 30 |
| amber-ruby_actions | 73.3% | 56%–86% | 66.7% | 80.0% | 30 |
| emerald-ruby_actions | 83.3% | 66%–93% | 86.7% | 80.0% | 30 |

## Summary (paired seeds; robust = mean - 1 x mean shortfall below 55%)
| deck | robust | mean | on the play | on the draw | worst | below target |
|---|---|---|---|---|---|---|
| s4_champion | 0.226 | 40.9% | 53.0% | 28.9% | 8.3% | 13 |
| s4_top_1 | 0.189 | 38.2% | 47.8% | 28.7% | 18.3% | 15 |
| s4_top_2 | 0.175 | 37.9% | 46.7% | 29.1% | 11.7% | 14 |
| s4_top_best | 0.169 | 36.7% | 46.5% | 26.9% | 8.3% | 16 |
| s3_top_1 | 0.148 | 36.1% | 47.6% | 24.6% | 11.7% | 15 |
| ruby-steel_locations (dropped at n=30) | 0.072 | 32.4% | 42.2% | 22.6% | 6.7% | 16 |
| ruby-steel_locations_plus (dropped at n=20) | 0.025 | 29.4% | 42.2% | 16.7% | 0.0% | 16 |

Best (robust score): s4_champion -> /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/champion.txt

## baseline.md

# Field results (mcts 150 iters, 40 games per matchup, seats alternate; early stopping)

On the play = the deck went first; on the draw = it went second. Each is half of a matchup's games, so it is rougher than the win rate (at 40 games per matchup, about ±22 points for one matchup).

Early stopping: looks at 20, 30 games per matchup, z = 1.96 (alpha 0.05, Bonferroni over 1 deck(s) x 2 look(s)); 0 deck(s) dropped.

## ruby-steel_locations_plus
mean 29.3% (on the play 38.9%, on the draw 19.7%) | worst 5.0% vs amethyst-ruby_midrange | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amethyst-ruby_midrange | 5.0% ⚠ | 1%–17% | 5.0% | 5.0% | 40 |
| emerald-steel_evasive | 5.0% ⚠ | 1%–17% | 5.0% | 5.0% | 40 |
| emerald-steel_midrange | 7.5% ⚠ | 3%–20% | 5.0% | 10.0% | 40 |
| amber-sapphire_detectives | 15.0% ⚠ | 7%–29% | 25.0% | 5.0% | 40 |
| amber-amethyst_midrange | 17.5% ⚠ | 9%–32% | 30.0% | 5.0% | 40 |
| amber-emerald_aggro | 17.5% ⚠ | 9%–32% | 30.0% | 5.0% | 40 |
| amber-steel_aggro | 20.0% ⚠ | 10%–35% | 35.0% | 5.0% | 40 |
| amethyst-steel_midrange | 20.0% ⚠ | 10%–35% | 35.0% | 5.0% | 40 |
| amethyst-steel_shere-khan | 20.0% ⚠ | 10%–35% | 30.0% | 10.0% | 40 |
| emerald-sapphire_mickey-and-minnie | 22.5% ⚠ | 12%–38% | 35.0% | 10.0% | 40 |
| amber-amethyst_merida | 30.0% ⚠ | 18%–45% | 45.0% | 15.0% | 40 |
| ruby-steel_locations | 30.0% ⚠ | 18%–45% | 35.0% | 25.0% | 40 |
| amber-steel_lilo-stitch-song | 32.5% ⚠ | 20%–48% | 45.0% | 20.0% | 40 |
| amethyst-emerald_retro | 40.0% ⚠ | 26%–55% | 55.0% | 25.0% | 40 |
| amber-emerald_circle | 50.0% ⚠ | 35%–65% | 55.0% | 45.0% | 40 |
| amber-sapphire_princesses | 50.0% ⚠ | 35%–65% | 70.0% | 30.0% | 40 |
| amber-ruby_actions | 65.0% | 50%–78% | 75.0% | 55.0% | 40 |
| emerald-ruby_actions | 80.0% | 65%–90% | 85.0% | 75.0% | 40 |

## ruby-steel_locations
mean 32.2% (on the play 42.8%, on the draw 21.7%) | worst 7.5% vs amber-emerald_aggro | 16 matchup(s) below 55%

| opponent | win rate | 95% CI | on the play | on the draw | n |
|---|---|---|---|---|---|
| amber-emerald_aggro | 7.5% ⚠ | 3%–20% | 15.0% | 0.0% | 40 |
| emerald-steel_midrange | 7.5% ⚠ | 3%–20% | 10.0% | 5.0% | 40 |
| emerald-steel_evasive | 15.0% ⚠ | 7%–29% | 25.0% | 5.0% | 40 |
| amber-amethyst_midrange | 20.0% ⚠ | 10%–35% | 35.0% | 5.0% | 40 |
| amber-sapphire_detectives | 20.0% ⚠ | 10%–35% | 30.0% | 10.0% | 40 |
| amethyst-steel_shere-khan | 20.0% ⚠ | 10%–35% | 40.0% | 0.0% | 40 |
| amber-steel_aggro | 25.0% ⚠ | 14%–40% | 40.0% | 10.0% | 40 |
| amethyst-steel_midrange | 25.0% ⚠ | 14%–40% | 45.0% | 5.0% | 40 |
| amethyst-ruby_midrange | 27.5% ⚠ | 16%–43% | 35.0% | 20.0% | 40 |
| ruby-steel_locations | 27.5% ⚠ | 16%–43% | 35.0% | 20.0% | 40 |
| emerald-sapphire_mickey-and-minnie | 30.0% ⚠ | 18%–45% | 40.0% | 20.0% | 40 |
| amber-amethyst_merida | 32.5% ⚠ | 20%–48% | 55.0% | 10.0% | 40 |
| amber-steel_lilo-stitch-song | 35.0% ⚠ | 22%–50% | 45.0% | 25.0% | 40 |
| amber-sapphire_princesses | 42.5% ⚠ | 29%–58% | 55.0% | 30.0% | 40 |
| amber-emerald_circle | 45.0% ⚠ | 31%–60% | 45.0% | 45.0% | 40 |
| amethyst-emerald_retro | 47.5% ⚠ | 33%–63% | 60.0% | 35.0% | 40 |
| amber-ruby_actions | 70.0% | 55%–82% | 75.0% | 65.0% | 40 |
| emerald-ruby_actions | 82.5% | 68%–91% | 85.0% | 80.0% | 40 |

## Summary (paired seeds; robust = mean - 1 x mean shortfall below 55%)
| deck | robust | mean | on the play | on the draw | worst | below target |
|---|---|---|---|---|---|---|
| ruby-steel_locations | 0.071 | 32.2% | 42.8% | 21.7% | 7.5% | 16 |
| ruby-steel_locations_plus | 0.017 | 29.3% | 38.9% | 19.7% | 5.0% | 16 |

## Last output
```
| amethyst-emerald_retro | 50.0% ⚠ | 33%–67% | 66.7% | 33.3% | 30 |
| amber-ruby_actions | 73.3% | 56%–86% | 66.7% | 80.0% | 30 |
| emerald-ruby_actions | 83.3% | 66%–93% | 86.7% | 80.0% | 30 |

## Summary (paired seeds; robust = mean - 1 x mean shortfall below 55%)
| deck | robust | mean | on the play | on the draw | worst | below target |
|---|---|---|---|---|---|---|
| s4_champion | 0.226 | 40.9% | 53.0% | 28.9% | 8.3% | 13 |
| s4_top_1 | 0.189 | 38.2% | 47.8% | 28.7% | 18.3% | 15 |
| s4_top_2 | 0.175 | 37.9% | 46.7% | 29.1% | 11.7% | 14 |
| s4_top_best | 0.169 | 36.7% | 46.5% | 26.9% | 8.3% | 16 |
| s3_top_1 | 0.148 | 36.1% | 47.6% | 24.6% | 11.7% | 15 |
| ruby-steel_locations (dropped at n=30) | 0.072 | 32.4% | 42.2% | 22.6% | 6.7% | 16 |
| ruby-steel_locations_plus (dropped at n=20) | 0.025 | 29.4% | 42.2% | 16.7% | 0.0% | 16 |

Best (robust score): s4_champion -> /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/champion.txt

(8409s)
OK   /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/champion.txt: 60 cards, 12 uninkable, Ruby/Steel
=== STEP 6 cut test on the champion (MCTS 100) [2026-12-30 23:02:32]
Selecting candidates via a quick analysis pass (auto mode)...
Auto-selected 6 candidate cuts: ['Toulouse - Rough and Tumble', 'Remote Inklands - Desert Ruins', 'Dash Parr - Super Fast', 'Khan Stadium - State of the Art', 'John Silver - Greedy Treasure Seeker', 'Raya - Determined Explorer']

Running gauntlet: 6 candidate(s) + baseline x 18 opponent(s) x 60 games = 7560 games on 12 workers.
  gauntlet 1/7560 (0%)  0.0m elapsed  60000000000.0 games/min  ETA ~0m     gauntlet 2/7560 (0%)  0.0m elapsed  6405.6 games/min  ETA ~1m     gauntlet 3/7560 (0%)  0.0m elapsed  1082.9 games/min  ETA ~7m     gauntlet 4/7560 (0%)  0.0m elapsed  945.7 games/min  ETA ~8m     gauntlet 5/7560 (0%)  0
```
