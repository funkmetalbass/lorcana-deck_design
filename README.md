# rs_locations_carlfix on Joe-ASUS-Zenbook14: STOPPED by hand or shutdown

- Updated: 2026-12-30 08:55:35 EST
- Command: `scripts/run_rs_locations.sh`
- Code: f17178d
- Last sign of progress: 0 min ago
- Load: 1.66 1.68 1.52; free memory: 22.4 GB
- Processes in the run: 0, 0 of them computing

## Watchdog
```
[run_and_push 2026-12-30 08:55:34] stopping
```

## Steps
```
=== STEP 0 preflight  workers=12 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-30 07:34:04]
=== STEP 0 preflight  workers=12 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-30 07:36:46]
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-30 07:36:46]
```

## Last output
```
=== STEP 0 preflight  workers=12 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-30 07:34:04]
pool: pools/ruby-steel_locations_meta14.txt (35 cards)
FAIL /home/funkmetalbass/git_projects/lorcana-deck_design/seeds/ruby-steel_locations_plus.txt: 60 cards, 10 uninkable, Ruby/Steel
      needs >= 2 Winterspell, has 0
=== STEP 0 preflight  workers=12 field=18 decks rollout=2:learned pilot=mistake:0.1 [2026-12-30 07:36:46]
pool: pools/ruby-steel_locations_meta14.txt (35 cards)
OK   /home/funkmetalbass/git_projects/lorcana-deck_design/seeds/ruby-steel_locations_plus.txt: 60 cards, 8 uninkable, Ruby/Steel
0 unimplemented
=== STEP 1 baseline (MCTS 150, 40 games per matchup) [2026-12-30 07:36:46]
2 deck(s) x 18 opponents x 40 games = 1440 games (1440 to play), policy=mcts/150, workers=12
the studied decks are played by a weaker pilot: pilot=mistake:0.1
early stopping: rounds of 10 games per matchup; looks at 20, 30; z = 1.96
  games 0-9: 2 deck(s) active, 360 played (360 this run)  504s elapsed
/home/funkmetalbass/miniforge3/lib/python3.14/multiprocessing/resource_tracker.py:475: UserWarning: resource_tracker: There appear to be 6 leaked semaphore objects to clean up at shutdown: {'/mp-7yxviur9', '/mp-m2h12w4o', '/mp-frkfc_ms', '/mp-enbowhiw', '/mp-az384vde', '/mp-4e50k07k'}
  warnings.warn(
```
