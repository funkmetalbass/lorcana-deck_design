# Lorcana Deck Design

A rules engine for Disney Lorcana, an ISMCTS AI that plays it, and tools built
on top of the two: diagnose a deck, test cuts against a field, evolve a deck
with a genetic search, train against the AI, and simulate 3-4 player pods and
Format Coconut.

- **Every card is implemented**: all of Sets 1-14 (the Infinity pool), so any
  Core or Infinity deck can be simulated. `run.py coverage` shows how each card
  in your decks is implemented.
- **Pure Python standard library**, Python 3.10 or newer (checked on 3.10-3.14).
  Nothing to install.

## Quick start

Run everything from the repo root.

```bash
python3 run.py sim --games 200                                # greedy vs greedy, sample decks (~4 s)
python3 run.py --deck-a my.txt --deck-b meta_decks/set14meta_amber-steel_aggro.txt \
               sim --a mcts --b greedy --iters 150 --games 20
python3 run.py watch --a mcts --b mcts --iters 150 --seed 3   # one game, full log
python3 run.py play --human A --iters 400                     # the trainer: you vs MCTS
python3 run.py --deck-a my.txt --deck-b opp.txt \
               analyze --study A --a mcts --b mcts --iters 150 --games 200 --out report.txt
python3 run.py --deck-a my.txt gauntlet --field meta_decks/*.txt --games 100 --iters 100
python3 run.py deckbuild --pool pool.txt --field meta_decks/*.txt --inks Ruby,Steel --out best.txt
python3 run.py pod --decks a.txt b.txt c.txt [d.txt]          # 3-4 players, to 20 lore
python3 run.py coconut --decks my_decks/coconut_*.txt         # Format Coconut, 4 players, to 25 lore
python3 run.py --deck-a my.txt --deck-b opp.txt coverage      # how each card is implemented
python3 run.py manifest                                       # every implementation + ASSUMPTIONS
```

**Global options** go *before* the command name (`run.py --deck-a my.txt sim`, not `run.py sim --deck-a my.txt`):
- **`--db`** picks the card list. The default, `card_lists/master_list-infinity.json`, has every set; `card_lists/master_list-core.json` restricts to Core.
- **`--deck-a` / `--deck-b`** take decklist files. They default to the built-in sample decks `sample:A` (Ruby/Steel Locations) and `sample:B` (Amber/Emerald Toys). Those names work anywhere a decklist path does.

A **decklist** is a text file with one `<count> <card name>` line per card, for example `4 Tod - Clever Fox`. Names match the card list, ignoring case.

## Repository layout

```
run.py                     entry point for every command (lorcana/cli/)
lorcana/                   the engine, AI and analysis code (see "How it works")
card_lists/                card lists built from the Lorcast API, and the build pipeline
meta_decks/                the 15 Set 14 Core meta decklists
my_decks/                  your decks and card pools (incl. the four Coconut decks)
opponent_decks/            the default opponent field for the Emerald/Steel and 3-stage scripts
styles/                    fitted play styles (tools/style_fit.py)
pools/, seeds/             card pools and seed decks for the Powerline deck search
scripts/                   long-running deck-search and analysis pipelines (bash)
tools/                     helper scripts: pools, checkpoints, coverage, regression checks
test/                      test suites, their shared harness and decks, golden files (tools/run_tests.py runs it all)
reports/                   saved reports and the benchmark history (bench.csv)
notes/                     loose notes; nothing reads them
lorcana_boardstate*.py     board-state reconstruction from game logs
Dockerfile, deploy.sh      container image for big runs on AWS
```

## Commands

### `sim`, `watch` and `play`
- **`sim`** plays `--games` games between deck A and deck B, alternating who goes first, and reports win rates (overall, on the play and on the draw), lore difference and game length.
- **Policies**, for `--a` and `--b`:
  - `random` and `greedy` are fast baselines.
  - `mcts` is information-set MCTS with determinization; `--iters` sets its strength.
- **`watch`** prints one game's full log.
- **`play` is the trainer.** You pilot one deck (`--human A` or `B`) against MCTS, choosing from a numbered action menu each turn.
  - `hint` runs MCTS from your seat and ranks your moves by visit count, with estimated win chances. `--iters 800` or more gives stronger, slower advice.
  - `board`, `log` and `quit` also work.
  - Play your real deck, ask for `hint` on every non-obvious decision, and note where your pick isn't in its top two. Those are your leaks.
  - Trust the ranking more than the percentages: the win chances are estimates from greedy rollouts.

### `analyze`: why a deck loses
Runs many games with the studied deck (`--study A` or `B`) and reports what to change. **Use `--a mcts --b mcts`**: the greedy policy misplays some plans (it inks away location payoffs, for example), which makes those cards look falsely weak. An MCTS-vs-MCTS game at 150 iterations takes about 2 minutes on one core, so pass `--out` for long runs; progress goes to stderr.

It prints:
1. **Per-card contribution:** for each card, how often it was drawn (`seen%`), played when drawn (`play%`), stuck in hand (`dead%`) or inked (`ink%`), and the win-rate `delta` between games where it was played and games where it was never drawn. Sorted worst first, so cut candidates are at the top.
2. **Tempo and curve:** average ink per turn, when each cost bucket first hits the board, and your opening hands' inkable counts.
3. **Loss patterns:** fast losses (raced) vs grind losses (out of gas), the lore gap, and how often losses come with location flooding or a low-ink opening, plus a plain-language read.

`--suggest` re-simulates with one copy of each flagged card removed and reports the change. Deltas are correlations, not causes: treat the table as a list of hypotheses and confirm them with `--suggest`, `gauntlet` or an edited decklist.

### `gauntlet`: cuts that are good against the whole field
Tests one-card cuts from deck A against every deck in `--field` at once, in parallel. A cut removes one copy and duplicates an existing card, so the deck stays at 60.

```bash
python3 run.py --deck-a my.txt gauntlet \
    --field meta_decks/*.txt \
    --candidates auto \          # auto (analyze's drag flags) | all | --candidates-file list.txt
    --games 100 --iters 100 --a mcts --b mcts \
    --workers 8 \                # default: CPU count; 1 = serial
    --checkpoint run.jsonl --out gauntlet.txt
```

- **Paired seeds.** The baseline deck and each cut deck play the *same* seeds against each opponent, so luck cancels out. That finds real effects with far fewer games.
- **On the play and on the draw.** Deck A goes first in half the games. Every baseline win rate and every cut's mean change is also split by who went first. `analyze`, `deckbuild` and `tools/field_eval.py` report the same split.
- **Mean and worst case.** Each candidate is scored by its average win-rate change across the field and by its worst single matchup.
  - `<- universal cut` means the cut helps on average and doesn't badly hurt any matchup.
  - `(matchup-dependent)` means it helps overall but tanks one pairing: a sideboard decision, not a maindeck cut.
- **Deterministic and parallel.** Results are identical on 1 or 8 workers.
- **Crash-resumable.** `--checkpoint run.jsonl` records each finished game.
  - Re-running the same command resumes where it stopped, with the same result as an uninterrupted run.
  - It refuses to resume a checkpoint made with different decks or settings. `--no-resume` starts fresh.
- **Live partial results.** The `--out` file (or `--partial-out`) is rewritten atomically as games finish, marked `*** PARTIAL RESULTS ***`, with per-cell sample sizes.
- **Early stopping (`--early-stop`, off by default).** Games run in rounds of 10 per opponent. From 20 games on, a cut is dropped once the run is confident that cutting it hurts on average. The test is paired against the baseline's same games, Bonferroni-corrected, with `--es-alpha` 0.05 and `--es-margin` 0. The baseline and every other cut play the full count. `tools/field_eval.py --early-stop` does the same for whole decks, dropping a deck confidently behind the leader on the robust score. A checkpoint resumes in either mode. See `lorcana/analysis/early_stop.py`.

Cuts are tested one at a time, so interactions between two cuts aren't captured. Confirm your top one or two with a bigger `--games` run.

### `deckbuild`: evolve a deck from a pool
A genetic search over legal 60-card decks drawn from `--pool`, a decklist of any size. Each deck is scored by its win rate against `--field`.

```bash
python3 run.py --db card_lists/master_list-core.json deckbuild \
    --pool my_decks/emsteel_pool.txt --field meta_decks/*.txt --inks Emerald,Steel \
    --generations 15 --pop 24 --games 8 --fitness greedy \
    --verify-top 3 --verify-games 40 --verify-iters 100 \
    --workers 8 --checkpoint search.ck --out champion.txt
```

- **Search and verification.** The search uses the fast greedy policy, or `--fitness mcts --fit-iters N`. The top decks are then re-scored with MCTS (`--verify-*`), because greedy undervalues decks that need careful sequencing.
  - `--verify-games 0` skips the re-scoring, for a search whose top decks go on to another stage.
- **Seeds.** Every deck in a generation plays the same games, but each matchup has its own seeds. A seed fixes the deck's shuffle, so before Dec 25, when all matchups shared seeds, 2 games against 15 opponents gave a deck only 2 different draws. Giving each matchup its own cuts the luck in a deck's score by about a third.
- **`--checkpoint`** makes a run resumable. `tools/ck_top.py` writes the top decks from a checkpoint, and `tools/union_from_checkpoint.py` turns a population into the next stage's pool.
- **Deck constraints** (all optional; by default nothing is forced):
  - `--force "NAME:N"` (repeatable): every deck holds at least N copies of NAME, when it's in the pool and in your inks.
  - `--min-songs N`, `--min-one-drops N`: floors on song copies and on 1-cost characters, locations and items.
- **`--seed-deck FILE`** (repeatable) puts a decklist, repaired to the constraints, plus two light mutants of it, into the first generation. If there isn't room (half of `--pop`), mutants are left out before seed decks. The log says how many cards the constraints changed in each one.
- **"No losing matchup" fitness:** `--robust-lambda L` scores a deck as its mean win rate minus L × the average shortfall below `--robust-target` (default 0.55) across the field. The default, 0, is the plain mean. The output calls this number "score" and prints the real win rates next to it.
- **Before Dec 16** `run.py deckbuild` forced 4× Powerline - World's Greatest Rock Star, 4× Max Goof - Chart Topper, 12 songs and 4 one-drops into every search, and these options lived in `tools/deckbuild_plus.py`. That script still works and now just passes its options through. The 3-stage scripts spell the old floors out, so their searches are unchanged.

### `pod` and `coconut`: 3-4 players

| Command | Players | Lore to win | Coconut header | Coconut effects and deck rules |
|---|---|---|---|---|
| `run.py pod` | 3 or 4 decks | 20 | ignored (with a note) | no |
| `run.py coconut` | exactly 4 decks | 25 | required in every deck | yes |

- **Shared options:** `--games`, `--seed`, `--policies` (one per deck), `--iters`, `--no-rotate`, `--watch` and `--allow-unimplemented`. `coconut` also takes `--allow-illegal`.
- **Seat rotation.** By default each seed is played with every deck in every seat. Keep it on: with the greedy AI, seat 0 is much weaker, because the starting player skips their first draw.

**[Format Coconut](https://files.disneylorcana.com/FormatCoconut_Rules.pdf)** is Ravensburger's multiplayer beta.
- **Deck rules:** each deck is built around a Coconut card that gives its player an effect all game. Decks are at least 60 cards in up to 3 inks, one of them the Coconut's.
- **Singleton:** except for up to 4 copies of the Coconut's own card. Nick Wilde also allows 4 Pawpsicle.
- **Card pool:** all sets, with Bend to My Will banned.
- **Deck header:** either a line `Coconut: Tinker Bell - Giant Fairy`, or the block format in `my_decks/` (`COCONUT:`, the name, an optional `COCONUT ABILITIES:` paragraph, then `DECK:`).
- **Coconut data** is in `lorcana/coconuts.json`: the 18 beta Coconuts plus Maui - Half-Shark and The Madrigal Family - Every Generation. A dual-ink Coconut counts both inks toward the limit, and the deck needs at least one of them.
- **Effects:** only Tinker Bell - Giant Fairy's is implemented so far. Whenever one of your other abilities or actions damages an opposing character, it takes 1 more damage, as a separate hit. The other Coconuts play without their effect, and `coconut` says so.

**Engine rules with 3 or more players:**
- **Turn order:** turns pass to the left, and the starting player skips their first draw.
- **Running out of cards:** a player who ends their turn with an empty deck leaves the game, with all their cards and effects. The last player left wins.
- **Challenges:** you can challenge any opponent's exerted characters, and Bodyguard applies per opponent.
- **"Opposing" and "each opponent"** effects hit every opponent.
- **"Chosen opponent"** effects target the lore leader; that's a heuristic, since the AI doesn't make the choice yet.
- **"If an opponent has more lore"** is true if any opponent does.
- **2-player games keep their original rules and code paths.**
- **MCTS plays "paranoid" with 3 or more players:** it treats every opponent as working against it.

### `coverage` and `manifest`
- **`coverage`** lists each card in decks A and B with its implementation source (python, schema-manual, schema-auto, keywords or vanilla), and flags anything unimplemented. Most commands refuse to run with unimplemented cards unless you pass `--allow-unimplemented`.
- **`manifest`** prints every implemented card's interpretation, plus the ASSUMPTIONS list of heuristic choices. It's the fastest way to catch a misread card before trusting win rates.

## Deck-search pipelines (`scripts/`)

These are long, unattended runs. They work out the repo root from their own location, so start them from any folder. Outputs go to `runs/` (or `analysis-*/`), which git ignores.

| Script | What it does | Smoke test |
|---|---|---|
| `run_powerline_meta14.sh` | Seven steps: a Powerline deck (2+ copies) vs the Set 14 meta, from preflight and baseline through three MCTS genetic searches to a final check and cut tests (`pools/`, `seeds/`). The final check also plays your own list and every `seeds/powerline_<inks>_champ-*.txt`. Steps 1, 5 and 6 stop clearly losing decks and cuts early (`EARLY_STOP=0` plays every game) | `SMOKE=1 FIELD_GLOB="meta_decks/<3 decks>"` |
| `run_3stage_emruby.sh`, `run_3stage_emsteel.sh` | Four-stage `deckbuild` funnel for Emerald/Ruby or Emerald/Steel. Each stage's surviving population becomes the next stage's pool (`my_decks/em*_pool_N.txt`) | `SMOKE=1` (a few minutes; pools stay in the run folder) |
| `test_emerald_steel.sh` | `analyze` an Emerald/Steel deck against every deck in `opponent_decks/`, matchups in parallel (`--workers`, `--games`, `--iters`, `--deck`, `--opp-dir`) | `--games 1 --iters 2` |
| `test_emerald_steel_v2.sh`, `_v3.sh` | The same for the v2 and v3 decks, one matchup at a time | `GAMES=1 ITERS=2` |

Settings come from environment variables (`PY`, `WORKERS`, `RUN`, `FIELD_GLOB`, `SMOKE`, and others); see each script's header. Despite their names, the `test_emerald_steel*` scripts are analysis runs, not tests.

## Game logs: `lorcana_boardstate.py`
`lorcana_boardstate.py` rebuilds each player's lore, ink, hand size, board (with damage) and discard after every turn of a finished game log. `lorcana_boardstate_partial.py` does the same for an in-progress log. They're made for reviewing your own games with Claude.

```bash
python3 lorcana_boardstate.py game.txt --annotate annotated.txt   # log with board states interleaved
python3 lorcana_boardstate.py game.txt --turn 8                   # one turn
python3 lorcana_boardstate_partial.py live.txt --annotate -       # in-progress log, to stdout
```

They read card willpower from `card_lists/master_list-infinity.json` by default (`--cards` overrides it), and warn if no card list can be read.

## Learning your style from game logs
Save each finished game as `test/logs/gameNNN.log`, with your decklist in `gameNNN.deck.txt` and the opponent's in `gameNNN.meta.txt`.

```bash
python3 tools/review_game.py test/logs/game017.log --deck test/logs/game017.deck.txt   # the engine's line for each of your turns
python3 tools/style_fit.py test/logs/game0*.log --name my-style                        # -> styles/my-style.json
python3 tools/style_check.py styles/my-style.json test/logs/game0*.log                 # does it play like you?
PILOT_STYLE=styles/my-style.json RUN=runs/rs_loc_mystyle scripts/run_rs_locations.sh   # design a deck for it
```

- **`style_fit.py`** learns which moves you choose, compared with what the engine's search thinks of each one, and how you mulligan. It knows kinds of moves (an early quest, a risky challenge), not cards, so it applies to decks you haven't played. It prints how well it predicts games, and whole decks, that were held out. Refit it when you add logs.
- **`LORCANA_PILOT_STYLE`** (`PILOT_STYLE` in the two scripts above) makes the deck being built be played that way, in the search, `field_eval.py` and the gauntlet. The opponents keep full strength. It replaces `PILOT_MISTAKE` and `PILOT_ITERS`, and it's part of every checkpoint's signature.
- **Taken-back moves** stay in the client's logs as if they had happened. `lorcana/review/logclean.py` finds them by contradiction and drops them.

## Recording bot games live, and asking for advice
A browser extension (`extension/duels-recorder/`) reads the Duels.ink page while you play a **bot game** and sends it to `tools/live_recorder.py` on your own computer. Games against people are never recorded.

1. In desktop Chrome, open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked** and pick `extension/duels-recorder`.
2. Run `python3 tools/live_recorder.py` and leave it running. (If you forget, the extension saves up what it saw and sends it later.)
3. Play. A small label at the bottom left says it's recording.
4. On your turn, press **Advise me** next to it. The engine's first move shows within seconds and the whole plan in about half a minute. Steps are ticked off as you make them, in any order; if you draw a card or do something else, the panel says so and offers **Ask again**.

After pulling a new version, press the reload arrow on the extension's card in `chrome://extensions`, reload the game page and restart the helper.

```bash
python3 tools/review_game.py recordings/<game>.log --deck my_decks/deck.txt --turns last   # the engine's line right now
python3 tools/live_recorder.py check recordings/<game>.jsonl                               # does the tracker match the screen?
```

- **Your opening hand and taken-back moves** come from the page, so the log needs no guessing.
- **After every move** the position rebuilt from the log is compared with the screen; differences are printed. Each one is a gap in the parser or tracker.
- **If Duels.ink changes its page,** fix `page_reader.js` (what is on the page) or `lorcana/live/board.py` (what it means). `test/live/browser_check.py` runs the real extension on a mock page (needs Playwright).
- **Advice** (`lorcana/live/advice.py`): two searches with different hidden cards, 2,400 iterations per decision (`--iters`). The better-scoring plan is shown, and whether the other agreed. Your deck comes from `my_decks/` or `--deck`; the opponent's is the best-fitting meta deck, or a mix of three until 6 of their cards are known. It doesn't know about effects that last a turn or more, doesn't compare targets for abilities, and doesn't advise on mulligans.
- **English site only.** The tablet layout has no log on the page, so there the recorder keeps boards only.

## Card lists (`card_lists/`)
- **`card_lists/downloadcardlist.py`** downloads every set from the Lorcast API into `raw/`, then applies `card_fixes.py` and `card_corrections.json` (the log is `fix_log.txt`). It writes two lists:
  - `master_list-infinity.json`: every set,
  - `master_list-core.json`: Core, Sets 9-14.
- `build_future.py` adds the leaked cards in `leaked_set15.json` to the Core list and writes `master_list-core-future.json`. Re-run it after editing the leaks or rebuilding the Core list. Cards with guessed numbers carry `_Guessed` and load as placeholders.
- **`tools/list_unimplemented.py`** regenerates `unimplemented_cards.tsv`, which is currently empty. Add `--decks a.txt b.txt --check` to gate a set of decklists.

## How it works

```
lorcana/state.py         the objects in play (characters, items, locations), players' zones, board containers
lorcana/engine.py        Game, assembled from lorcana/game/: core.py (state, turn flow, zones,
                         damage, costs), actions.py (legal actions), apply.py (apply an action)
lorcana/cards.py         card database and decklist parser
lorcana/keywords.py      printed keywords (Bodyguard, Evasive, Shift N, ...), read from card text
lorcana/abilities.py     hand-coded hooks (on_play, on_quest, ...), costs, the ASSUMPTIONS list
lorcana/rules/stats.py   derived stats: Strength, Willpower, Lore, Resist, keyword checks, location stats
lorcana/hand/            per-card hand-coded handlers that on_play / on_quest dispatch to by card name
lorcana/schema/          data-driven abilities: the effect, condition and trigger types the JSON
                         entries use, and the engine hooks that run them (layout below)
lorcana/abilities_manual.json, abilities_auto.json   ability entries (manual overrides auto)
lorcana/policies.py      mulligan, random and greedy policies (greedy also drives MCTS rollouts)
lorcana/mcts.py          information-set MCTS with determinization
lorcana/style.py         a pilot fitted to one person's logged games; lorcana/pilot.py picks the studied deck's pilot
lorcana/live/            live bot games: page -> board, log, tracker check, advice
lorcana/review/          game logs -> positions and decisions, and the turn-by-turn reviewer
lorcana/analysis/        the analysis commands' logic: analyze.py, gauntlet.py, deckbuild.py, pod.py
                         (lorcana.analyze etc. are aliases of these modules)
lorcana/coconut.py       Format Coconut rules (the Coconut cards' effects, deck rules)
lorcana/cli/             the command line: one module per group of commands, each adding its subparsers
lorcana/runner.py        run a 2-player game, make a policy, format actions (used by the CLI, tools, tests)
lorcana/card_coverage.py which source implements each card; the coverage gate
lorcana/checkmode.py     LORCANA_CHECK_CACHE=1: slow self-checks for caches and shortcuts
lorcana/memo.py          per-decision memo: stats computed once while legal_actions() or the greedy policy reads the game
tools/parse_abilities.py offline parser that generates abilities_auto.json from card text
```

**How a card's abilities are implemented.** There are four layers:
1. **Printed keywords** need no per-card code.
2. **Hand-written entries** in `abilities_manual.json`.
3. **Parser-generated entries** in `abilities_auto.json`. `tools/parse_abilities.py` matches card text against templates. It never runs during a game; it produces data you review.
4. **Hand-coded Python**, for about 195 cards.

How they combine:
- A card's manual entries replace its auto entries.
- A hand-coded card ignores its auto entries but still runs its manual ones.

**The `lorcana/schema/` package, lowest layer first.** Each module imports only from the ones above it, and `schema/__init__.py` re-exports every name, so the rest of the code just says `schema.X`:

| Module | What's in it |
|---|---|
| `tables.py` | the effect and condition tables, and the `@effect` / `@condition` decorators |
| `entries.py` | loading the two JSON files; `registry()` and `entries_for()` |
| `gate.py` | the per-game Sets 1-8 hook gate |
| `core.py` | `check_condition`, `apply_effect`, `_run` and the card matchers |
| `activated.py` | activated abilities |
| `statics.py` | static abilities the engine reads (auras, cost changes, restrictions) |
| `dispatch.py` | triggered abilities: the `dispatch_*` entry points |
| `conditions.py` | every condition type |
| `effects/` | every effect type, one module per family; `effects/__init__.py` says which family an effect is in |

- **To add an ability,** write the function in the module for what it does, decorate it with `@effect("type")` or `@condition("type")`, and use the type in an entry. Registering a type twice raises an error.
- **`lorcana/legacy.py`** is now only a compatibility module: `legacy.X` still finds the Sets 1-8 functions in `schema`.

**Sets 1-8 hooks are switched on per game.** Many of the Sets 1-8 hooks are only switched on for card types that appear in the game's decks (`schema/gate.py`), which keeps games without those cards as fast as before.
- **In tests:** `test/helpers.py`'s `put()`, `put_loc()`, `put_item()` and `play()` register their cards automatically. Anywhere else you put a card into a game by hand, call `schema.register_names(g, [name])`.
- **To catch a forgotten call:** `LORCANA_CHECK_CACHE=1` raises an error if a hook is skipped for a card that's in the game.

**"You may" effects are real choices.** A schema entry marked `"optional": true` makes the engine offer the triggering action twice: once accepting the effect, and once with `("decline", ids)`. MCTS searches both; the greedy policy always accepts. In the trainer menu the decline shows as `[decline: <card>]`. Zootopia and Sleepy Hollow work the same way.

**Heuristic choices.** Some "chosen character" effects are auto-targeted by documented heuristics rather than searched; `manifest` lists them under ASSUMPTIONS.

## Tests and regression checks

**One command runs everything:**

```bash
python3 tools/run_tests.py                # every suite, then the three regression checks (~2.5 min on 2 cores)
python3 tools/run_tests.py --quick        # skip the 859-game golden traces (~1 min)
python3 tools/run_tests.py --check-mode   # also run every suite with LORCANA_CHECK_CACHE=1 (~7 min)
python3 tools/run_tests.py --only set1    # just the suites whose file name matches
```

It exits 1 if anything fails, and works the same with any interpreter (`--python python3.12`). Don't use `python -m test`: `test` is also the name of CPython's own test package.

**What's in `test/`:**
- **`test_*.py`:** one suite per file. Each is a plain script: run one with `python3 test/test_mechanics.py` from any folder. It prints `PASS n  FAIL m` and exits 1 on a failure.
- **`helpers.py`:** the shared harness every suite uses. See its docstring.
  - `cards("core" | "infinity")` picks the card list.
  - `fresh()` builds a game; `put()`, `put_loc()` and `put_item()` drop cards into play; `play()`, `quest()`, `challenge()` and `activate()` take actions; `check()` records a result; `done()` ends the file.
  - The `put` and `play` helpers register their cards with the Sets 1-8 gate, as having them in a deck would.
- **`decks/`:** frozen copies of every deck the golden checks play, so editing a deck in `meta_decks/` or `my_decks/` never moves a result.
- **The golden files:** `golden_traces.json` and `registry_snapshot.json` (`tools/golden_2p.json` for the older check).
- **`conftest.py`:** lets `pytest test/` run each suite as one item. pytest is optional.

**Three checks guard refactors and speedups.** `run_tests.py` runs them all, and a change that isn't meant to alter play must leave all three unchanged:

```bash
python3 tools/golden_trace.py           # 859 games: every decision and legal-action list (~1.5 min on 2 cores)
python3 tools/registry_snapshot.py      # which function runs each effect and condition; how each card is implemented
python3 tools/golden_2p.py              # the older 72-game 2-player replay check
python3 tools/bench.py --quick          # timings, appended to reports/bench.csv
```

- **After an intended change in play,** re-record in the same commit as the change, for example `python3 tools/golden_trace.py record`.
- **To find where a game diverges,** run `--dump ID` at both commits and diff the two files.
- **`tools/golden_trace.py --coverage`** lists the effect and condition types no golden game reaches. Only the suites protect those.
- **`tools/smoke_sets.py`** plays random decks from given sets to find crashes.

## Docker and AWS
The `Dockerfile` builds a Python 3.13 image with `run.py` as its entrypoint. It leaves out tests, notes and run outputs; see `.dockerignore`. `deploy.sh` builds it for linux/amd64 and pushes it to ECR. First set your account, region and repository at the top of the script.

```bash
docker build -t lorcana-trainer . && docker run --rm lorcana-trainer sim --games 100
```

## Plans and notes
Design plans live in the claude.ai project "Lorcana Deck Design":
- `claude/refactor-plan.md`
- `claude/engine-speedup-plan.md`
- `claude/coconut-simulator-plan.md`
- the deck-search plans
