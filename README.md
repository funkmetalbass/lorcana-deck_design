# rs_locations on Joe-ASUS-Zenbook14: running

- Updated: 2026-12-29 22:46:50 EST
- Command: `scripts/run_rs_locations.sh`
- Code: fdf436f

## Steps
```
=== STEP 0 preflight  workers=13 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-29 22:16:46]
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-29 22:16:47]
```

## Last output
```
=== STEP 0 preflight  workers=13 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-29 22:16:46]
pool: pools/ruby-steel_locations_meta14.txt (35 cards)
OK   /home/funkmetalbass/git_projects/lorcana-deck_design/seeds/ruby-steel_locations_plus.txt: 60 cards, 10 uninkable, Ruby/Steel
0 unimplemented
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-29 22:16:47]
2 deck(s) x 18 opponents x 40 games = 1440 games (1440 to play), policy=mcts/150, workers=13
the studied decks are played by a weaker pilot: pilot=mistake:0.1
early stopping: rounds of 10 games per matchup; looks at 20, 30; z = 1.96
  games 0-9: 2 deck(s) active, 360 played (360 this run)  501s elapsed
  games 10-19: 2 deck(s) active, 360 played (720 this run)  976s elapsed
  games 20-29: 2 deck(s) active, 360 played (1080 this run)  1462s elapsed
```
