# rs_locations_carlfix on Joe-ASUS-Zenbook14: running

- Updated: 2026-12-30 19:24:46 EST
- Command: `scripts/run_rs_locations.sh`
- Code: b2abe44
- Last sign of progress: 10 min ago
- Load: 12.09 12.10 12.09; free memory: 22.5 GB
- Processes in the run: 19, 12 of them computing

## Steps
```
=== STEP 0 preflight  workers=12 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-30 09:23:10]
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-30 09:23:10]
=== STEP 2 discover (MCTS 25, 6 games per matchup) [2026-12-30 09:56:44]
=== STEP 3 refine (MCTS 50, 8 games per matchup) [2026-12-30 13:20:42]
=== STEP 4 finish (MCTS 50, 12 games per matchup) [2026-12-30 16:16:52]
```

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

(deckbuild took 10570s)
UNION: /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/s3.ck: 24 decks -> 35 unique cards -> /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/pool_finish.txt
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/s3_top_1.txt  score=0.346  win rate 47.9% (on the play 59.7%, on the draw 36.1%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/s3_top_2.txt  score=0.297  win rate 46.5% (on the play 51.4%, on the draw 41.7%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/s3_top_3.txt  score=0.253  win rate 41.7% (on the play 55.6%, on the draw 27.8%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/s3_top_4.txt  score=0.229  win rate 41.0% (on the play 44.4%, on the draw 37.5%)
/home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/s3_top_best.txt  best ever in one generation: score=0.372  win rate 49.3% (on the play 61.1%, on the draw 37.5%)
finish pool: 35 cards
=== STEP 4 finish (MCTS 50, 12 games per matchup) [2026-12-30 16:16:52]
Evolving a 60-card deck from /home/funkmetalbass/git_projects/lorcana-deck_design/runs/rs_locations_carlfix/pool_finish.txt
  field: /home/funkmetalbass/git_projects/lorcana-deck_design/meta_decks/set14meta_amber-amethyst_merida.txt, /home/funkmetalbass/git_projects/lorcana-deck_design/meta_decks/set14meta_amber-amethyst_midrange.txt, /home/funkmetalbass/git_projects/lorcana-deck_design/meta_decks/set14meta_amber-emerald
  8 generations x 16 population, 12 games/matchup on 12 workers
Pool: 35 unique legal cards (capacity 140 >= 60 required)
CONFIG  t=2026-12-30 16:16:52  pool_cards=35  field_decks=18  field=set14meta_amber-amethyst_merida.txt;set14meta_amber-amethyst_midrange.txt;set14meta_amber-emerald_aggro.txt;set14meta_amber-emerald_circle.txt;set14meta_amber-ruby_actions.txt;set14meta_amber-sapphire_detectives.txt;set14meta_amber-
seed deck s3_top_1.txt: enters the search unchanged
seed deck s3_top_2.txt: enters the search unchanged
seed deck s3_top_3.txt: enters the search unchanged
seed deck s3_top_4.txt: enters the search unchanged
seed deck s3_top_best.txt: enters the search unchanged
  gen  0/8  best score 19, wins 39% (play 51%, draw 27%)  |  average score -7, wins 25%  (pop 16, 12 games/matchup)
  gen  1/8  best score 29, wins 44% (play 59%, draw 29%)  |  average score 15, wins 37%  (pop 16, 12 games/matchup)
  gen  2/8  best score 23, wins 42% (play 50%, draw 33%)  |  average score 11, wins 35%  (pop 16, 12 games/matchup)
  gen  3/8  best score 31, wins 46% (play 58%, draw 34%)  |  average score 13, wins 36%  (pop 16, 12 games/matchup)
  gen  4/8  best score 24, wins 42% (play 55%, draw 29%)  |  average score 13, wins 36%  (pop 16, 12 games/matchu
```
