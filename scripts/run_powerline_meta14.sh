#!/usr/bin/env bash
# =============================================================================
# Powerline deck vs the Set 14 Core meta (all decks in meta_decks/).
#
# Hard constraint: every deck the search makes meets the copy floors in
# REQUIRE below, has at least MIN_SONGS songs and MIN_ONE_DROPS 1-cost permanents, and at most MAX_UNINKABLE copies
# of uninkable cards. Enforced by `run.py deckbuild --force` and re-checked on
# the result by tools/check_deck.py --require.
#
# Card pool: every GA step draws only from POOL.
# Set POOL= (empty) to go back to the generated pools: build_pool.py for steps
# 3-4 and every Core card in the two inks for step 2.
#
# Steps
#   0  preflight   pools built, seeds legal, every card implemented
#   1  baseline    seed decks + the meta Amethyst/Ruby list vs the field (MCTS)
#                  -> the bar the champion has to clear
#   2  discover    MCTS GA over the pool: many decks, few games each
#   3  refine      MCTS GA from step 2's best decks: deeper search, more games
#   4  finish      MCTS GA over step 3's cards: most games, top decks verified
#   5  final       top decks, your own list (seeds/powerline_<inks>_mine.txt),
#                  earlier champions (seeds/powerline_<inks>_champ-*.txt) and the
#                  baseline, paired seeds, MCTS, vs every meta deck
#                  -> champion.txt (best robust score) + legality check
#   6  cuts        gauntlet cut test on the champion (MCTS)
#
# No step scores decks with greedy play. Both seats are MCTS in every game, so
# multi-turn lines (shift chains, songs, ink drops) count in the fitness.
# S2_ITERS, S3_ITERS and S4_ITERS set the MCTS iterations per decision in steps
# 2-4. Keep them at 25 or more: with the same deck on both sides, MCTS at 12
# iterations only tied greedy (32/60); 25 won 45/60 and 50 won 32/40.
#
# Fitness everywhere is "robust": mean win rate minus the average shortfall
# below TARGET in each matchup, so the search prefers no losing matchups over
# farming easy ones.
#
# That robust score is what steps 2-4 print as "score". It is not a win rate.
# Win rates are printed next to it: overall, on the play (the deck went first)
# and on the draw (it went second). Steps 2 and 3 pick decks but don't verify
# them; step 4's verification is the first number to trust.
#
# Games per matchup in the GA steps: S2_GAMES, S3_GAMES, S4_GAMES. Keep them
# even, so every matchup is half on the play and half on the draw.
#
# Cost (core-seconds per game, both seats MCTS: ~13 at 25 iters, ~24 at 50,
# ~58 at 100, ~94 at 150). Upper bounds, before early stopping trims steps 1, 5
# and 6:
#   1 baseline ~80 core-h | 2 discover ~115 | 3 refine ~100 | 4 finish + verify ~210
#   5 final ~190 | 6 cuts ~100   => ~800 core-hours total
#   (~2.5 days on 13 cores). FROM=2 skips the baseline; step 5 replays the meta
#   Amethyst/Ruby list on its own seeds anyway.
#
# Usage
#   scripts/run_powerline_meta14.sh                 # full run
#   SMOKE=1 scripts/run_powerline_meta14.sh         # plumbing check (~6 min on 2 cores
#                                             # with a 3-deck FIELD_GLOB)
#   S2_ITERS=40 scripts/run_powerline_meta14.sh     # stronger play in a GA step (also S3_, S4_)
#   MCTS_ROLLOUT_CAP=2 MCTS_EVAL=plan scripts/run_powerline_meta14.sh
#   PILOT_MISTAKE=0.15 scripts/run_powerline_meta14.sh   # decks that forgive misplays
#   PILOT_STYLE=styles/my-style.json RUN=runs/powerline_mystyle ...   # played like you
#                                             # short MCTS rollouts, every step
#   S4_GAMES=16 scripts/run_powerline_meta14.sh     # more games per matchup in a GA step
#   INKS=Ruby,Steel scripts/run_powerline_meta14.sh # other partner ink
#   FIELD_GLOB="meta_decks/*ruby*.txt" ...    # test against a subset
#   PY=python3.12 RUN=runs/box2 scripts/run_powerline_meta14.sh  # per-machine interpreter/output dir
#   POOL=pools/other.txt scripts/run_powerline_meta14.sh  # search a different pool
#   scripts/run_powerline_meta14.sh --min-one-drops 8  # floor on 1-cost cards
#   FROM=4 scripts/run_powerline_meta14.sh          # resume at a step (checkpoints
#                                             # also resume inside a step)
#   EARLY_STOP=0 scripts/run_powerline_meta14.sh    # play every game in steps 1, 5, 6
#                                             # (default 1: stop decks/cuts that are
#                                             # confidently behind; checkpoints
#                                             # resume in either mode)
# =============================================================================
set -euo pipefail

# command-line flags (everything else is set by environment variables below)
#   --min-one-drops N   every searched deck has at least N copies of 1-cost
#                       characters, items and locations (default 7, or the
#                       MIN_ONE_DROPS environment variable)
while [ $# -gt 0 ]; do
  case "$1" in
    --min-one-drops) MIN_ONE_DROPS=${2:?--min-one-drops needs a number}; shift 2 ;;
    --min-one-drops=*) MIN_ONE_DROPS=${1#*=}; shift ;;
    *) echo "Unknown option: $1 (settings are environment variables, see the header)"; exit 1 ;;
  esac
done
ROOT=${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}   # repo root
PY=${PY:-python3}
DB="$ROOT/card_lists/master_list-core.json"
WORKERS=${WORKERS:-13}
# MCTS rollouts (branch short-rollout): stop each rollout after
# MCTS_ROLLOUT_CAP half-turns and score it with MCTS_EVAL: basic, plan, or
# learned[:PATH] (weights from tools/eval_fit.py; default
# lorcana/eval_weights.json).
# Unset = the original 25 half-turns and basic evaluator. Tests on the meta
# field (tools/mcts_ab.py, Dec 26; claude/short-rollout-results.md in the
# project): at equal time per move, MCTS_ROLLOUT_CAP=2 MCTS_EVAL=learned is
# ~380 Elo stronger than the original (plan: ~235), and MCTS_ROLLOUT_CAP=2
# MCTS_EVAL=plan at the same *_ITERS is ~100 Elo stronger at a quarter of the
# CPU per move. Set them for a
# whole run: the step 1/5/6 checkpoints don't record them, so don't resume a
# run with different settings.
MCTS_ROLLOUT_CAP=${MCTS_ROLLOUT_CAP:-}
MCTS_EVAL=${MCTS_EVAL:-}
if [ -n "$MCTS_ROLLOUT_CAP" ]; then export LORCANA_MCTS_ROLLOUT_CAP="$MCTS_ROLLOUT_CAP"; fi
if [ -n "$MCTS_EVAL" ]; then export LORCANA_MCTS_EVAL="$MCTS_EVAL"; fi
# Weaker pilot for the deck being built (branch human-learning): in every step,
# the Powerline deck's seat plays another move than its best with chance
# PILOT_MISTAKE per decision (weighted toward moves the search liked), and can
# search with fewer iterations (PILOT_ITERS). Its opponents keep full strength,
# so the search favours decks that still win when misplayed.
# Unset = both seats at full strength. Recorded in every checkpoint, so
# changing it restarts the steps it affects.
PILOT_MISTAKE=${PILOT_MISTAKE:-}
PILOT_ITERS=${PILOT_ITERS:-}
if [ -n "$PILOT_MISTAKE" ]; then export LORCANA_PILOT_MISTAKE="$PILOT_MISTAKE"; fi
if [ -n "$PILOT_ITERS" ]; then export LORCANA_PILOT_ITERS="$PILOT_ITERS"; fi
# PILOT_STYLE=styles/x.json: the Powerline deck is played like the person that
# file was fitted to (tools/style_fit.py). Not together with the two above.
PILOT_STYLE=${PILOT_STYLE:-}
PILOT_DESC=
if [ -n "$PILOT_STYLE" ]; then
  [ -f "$PILOT_STYLE" ] || { echo "PILOT_STYLE not found: $PILOT_STYLE"; exit 1; }
  export LORCANA_PILOT_STYLE="$PILOT_STYLE"
  PILOT_DESC=$("$PY" -c 'from lorcana import pilot; print(pilot.describe())')
fi
INKS=${INKS:-Ruby,Amethyst}
TARGET=${TARGET:-0.55}
LAMBDA=${LAMBDA:-1.0}
SMOKE=${SMOKE:-0}
FROM=${FROM:-0}
# Hand-made card pool for every GA step (empty = generated pools, see header).
POOL=${POOL-pools/powerline_ruby-amethyst_meta14.txt}
# Copy floors, one "NAME:N" per card. Each becomes its own --force (deckbuild)
# and --require (check_deck) flag. "A|B|C:N" means at least N copies of any ONE
# of them; the GA picks which (and may play more than one).
REQUIRE=( "Powerline - World's Greatest Rock Star:4"
          # a shift target for World's Greatest Rock Star
          "Powerline - Taking the Stage|Powerline - Musical Superstar|Morph - Little Imitator:2"
	  "Peg - Late-Night Vocalist:2")
# minimum number of songs in every deck the search makes (run.py deckbuild --min-songs)
MIN_SONGS=${MIN_SONGS:-14}
# minimum copies of 1-cost permanents (characters, items, locations) in every
# searched deck (run.py deckbuild --min-one-drops). Seed decks with fewer
# are changed to fit before their first game (_mine has 3, _champ-dec22 has 4;
# the log says how many cards). Step 5 plays the original lists either way.
# maximum copies of uninkable cards in every searched deck (run.py deckbuild --max-uninkable)
MAX_UNINKABLE=${MAX_UNINKABLE:-10}
MIN_ONE_DROPS=${MIN_ONE_DROPS:-7}
FORCE=();    for r in "${REQUIRE[@]}"; do FORCE+=(--force "$r"); done
REQ_ARGS=(); for r in "${REQUIRE[@]}"; do REQ_ARGS+=(--require "$r"); done
# Early stopping in steps 1, 5 and 6 (lorcana/analysis/early_stop.py): games are
# played in rounds of 10 per matchup, and a deck (or cut) confidently behind the
# leader (or the baseline) plays no more. No effect with 20 games or fewer.
EARLY_STOP=${EARLY_STOP:-1}
ES=(); [ "$EARLY_STOP" = 1 ] && ES=(--early-stop)

TAG=$(echo "$INKS" | tr 'A-Z,' 'a-z-')
RUN=${RUN:-"$ROOT/runs/powerline_${TAG}$([ "$SMOKE" = 1 ] && echo _smoke)"}
mkdir -p "$RUN"
cd "$ROOT"
FIELD_GLOB=${FIELD_GLOB:-meta_decks/*.txt}
FIELD=( $(cd "$ROOT" && ls -d $FIELD_GLOB | sed "s|^|$ROOT/|") )

# ---------------------------------------------------------------- knobs -----
if [ "$SMOKE" = 1 ]; then
  BASE_GAMES=2;  VERIFY_ITERS=20
  S2_ITERS=4; S3_ITERS=4; S4_ITERS=4
  S2_GAMES=2; S3_GAMES=2; S4_GAMES=2
  G1=(--generations 2 --pop 8 --elite 2)
  G2=(--generations 1 --pop 8 --elite 2)
  G3=(--generations 1 --pop 6 --elite 2)
  V3=(--verify-top 2 --verify-games 2 --verify-iters 10)
  FINAL_GAMES=2; CUT_GAMES=2; CUT_ITERS=10
else
  BASE_GAMES=${BASE_GAMES:-40};  VERIFY_ITERS=${VERIFY_ITERS:-150}
  # MCTS iterations per decision in the three GA steps
  S2_ITERS=${S2_ITERS:-25}; S3_ITERS=${S3_ITERS:-50}; S4_ITERS=${S4_ITERS:-50}
  # games per matchup in the three GA steps
  S2_GAMES=${S2_GAMES:-4}; S3_GAMES=${S3_GAMES:-6}; S4_GAMES=${S4_GAMES:-12}
  G1=(--generations 12 --pop 40 --elite 6)
  G2=(--generations 6  --pop 24 --elite 5)
  G3=(--generations 8  --pop 16 --elite 4)
  V3=(--verify-top 4 --verify-games 30 --verify-iters 100)
  FINAL_GAMES=${FINAL_GAMES:-60}; CUT_GAMES=60; CUT_ITERS=100
fi
G1+=(--games "$S2_GAMES" --fit-iters "$S2_ITERS")
G2+=(--games "$S3_GAMES" --fit-iters "$S3_ITERS")
G3+=(--games "$S4_GAMES" --fit-iters "$S4_ITERS")

log()  { echo "=== $* [$(date '+%F %T')]" | tee -a "$RUN/run.log"; }
step() { [ "$FROM" -le "$1" ]; }

# deckbuild options shared by steps 2-4: the Powerline floor and robust fitness
BUILD_OPTS=( "${FORCE[@]}" --min-songs "$MIN_SONGS" --min-one-drops "$MIN_ONE_DROPS" --max-uninkable "$MAX_UNINKABLE" --robust-target "$TARGET" --robust-lambda "$LAMBDA" )

# ---------------------------------------------------------------- 0 ---------
log "STEP 0 preflight  inks=$INKS workers=$WORKERS field=${#FIELD[@]} decks rollout=${MCTS_ROLLOUT_CAP:-25}:${MCTS_EVAL:-basic} ${PILOT_DESC:-pilot=${PILOT_MISTAKE:-0}:${PILOT_ITERS:-same}}"
CURATED="$RUN/pool_curated.txt"
FULL="$RUN/pool_full.txt"
if [ -n "$POOL" ]; then
  # one hand-made pool for every step: discovery (2), refine (3) and the
  # MCTS GA (4, the union of step 3's decks) all stay inside it
  [ -f "$POOL" ] || { echo "POOL not found: $POOL"; exit 1; }
  grep -v '^#' "$POOL" > "$CURATED"
  cp "$CURATED" "$FULL"
  echo "pool: $POOL ($(grep -c . "$CURATED") cards) for every step" | tee -a "$RUN/run.log"
else
"$PY" tools/build_pool.py --db "$DB" --inks "$INKS" --meta "${FIELD[@]}" \
    --extra pools/powerline_extras.txt \
    --must "Powerline - World's Greatest Rock Star" "Powerline - Taking the Stage" "Powerline - Musical Superstar" "Peg - Late-Night Vocalist"\
    --out "$CURATED"
# every Core card in the two inks (dual-ink cards included if both inks match)
"$PY" - "$DB" "$INKS" "$FULL" <<'EOF'
import sys
sys.path.insert(0, ".")
from lorcana.cards import CardDB
db = CardDB(sys.argv[1]); inks = {i.strip().title() for i in sys.argv[2].split(",")}
names = sorted(n for n, c in db.cards.items() if c.ink_types and c.ink_types <= inks)
open(sys.argv[3], "w").write("".join(f"1 {n}\n" for n in names))
print(f"{sys.argv[3]}: {len(names)} cards (all Core {'/'.join(sorted(inks))})")
EOF
fi

# A GA checkpoint resumes whenever its pool PATH matches, so one left in $RUN by
# a greedy run, or by a run on another pool or with other floors, would be picked up as if it were
# this search. Stamp the folder and refuse a mismatch.
STAMP="fitness=mcts:$S2_ITERS:$S3_ITERS:$S4_ITERS games=$S2_GAMES:$S3_GAMES:$S4_GAMES floors=$MIN_SONGS:$MIN_ONE_DROPS:$MAX_UNINKABLE pool=$(sort "$FULL" | cksum | cut -d' ' -f1) require=$(printf '%s\n' "${REQUIRE[@]}" | cksum | cut -d' ' -f1)${MCTS_ROLLOUT_CAP:+ rollout=$MCTS_ROLLOUT_CAP}${MCTS_EVAL:+ eval=$MCTS_EVAL}${PILOT_MISTAKE:+ pilot_mistake=$PILOT_MISTAKE}${PILOT_ITERS:+ pilot_iters=$PILOT_ITERS}${PILOT_DESC:+ $PILOT_DESC}"
if [ "$FROM" -le 4 ] && ls "$RUN"/s[234].ck >/dev/null 2>&1 \
    && [ "$(cat "$RUN/search.stamp" 2>/dev/null)" != "$STAMP" ]; then
  echo "ERROR: $RUN holds GA checkpoints from a different search (greedy, another"
  echo "pool, other floors, or other iterations or games per matchup). Use a new folder, e.g. RUN=runs/powerline_mcts $0"
  exit 1
fi
if step 4; then echo "$STAMP" > "$RUN/search.stamp"; fi

# deckbuild clamps a floor the pool can't supply, so check it here instead
"$PY" - "$DB" "$FULL" "$MIN_ONE_DROPS" <<'EOF'
import sys
sys.path.insert(0, ".")
from lorcana.cards import CardDB
db = CardDB(sys.argv[1]); need = int(sys.argv[3])
names = [l.strip().split(" ", 1)[1] for l in open(sys.argv[2]) if l.strip() and not l.startswith("#")]
ones = sorted({n for n in names if db.cards[n].cost == 1 and db.cards[n].card_type != "Action"})
if 4 * len(ones) < need:
    sys.exit(f"MIN_ONE_DROPS={need} but the pool has only {4*len(ones)} copies of 1-cost "
             f"permanents ({', '.join(ones) or 'none'}). Add 1-drops to the pool or lower --min-one-drops.")
print(f"1-drops in pool: {len(ones)} cards, up to {4*len(ones)} copies (floor {need})")
EOF

# seed decks: anything in seeds/ for this pair, plus the meta lists in these inks
SEEDS=()
for f in seeds/powerline_${TAG}_*.txt; do [ -e "$f" ] && SEEDS+=("$ROOT/$f"); done
IFS=, read -r INK1 INK2 <<< "$INKS"
for f in "${FIELD[@]}"; do
  b=$(basename "$f" | tr 'A-Z' 'a-z')
  if [[ "$b" == *"${INK1,,}-${INK2,,}"* || "$b" == *"${INK2,,}-${INK1,,}"* ]]; then
    SEEDS+=("$f"); BASELINE_META="$f"
  fi
done
echo "seeds: ${SEEDS[*]:-none}" | tee -a "$RUN/run.log"
[ ${#SEEDS[@]} -gt 0 ] && "$PY" tools/check_deck.py --db "$DB" "${SEEDS[@]}"
"$PY" tools/list_unimplemented.py --db "$DB" --decks "$FULL" "${FIELD[@]}" \
    --check --out "$RUN/unimplemented.tsv" \
  || { echo "Unimplemented cards in the pool/field (see $RUN/unimplemented.tsv)."
       echo "Either implement them or drop them from $FULL."; exit 1; }
SEED_ARGS=(); for s in "${SEEDS[@]}"; do SEED_ARGS+=(--seed-deck "$s"); done

# ---------------------------------------------------------------- 1 ---------
if step 1 && [ ${#SEEDS[@]} -gt 0 ]; then
  log "STEP 1 baseline (MCTS $VERIFY_ITERS iters, $BASE_GAMES games/matchup)"
  "$PY" tools/field_eval.py ${ES[@]+"${ES[@]}"} --db "$DB" --decks "${SEEDS[@]}" --field "${FIELD[@]}" \
      --games "$BASE_GAMES" --policy mcts --iters "$VERIFY_ITERS" --workers "$WORKERS" \
      --target "$TARGET" --robust-lambda "$LAMBDA" \
      --checkpoint "$RUN/baseline.ck" --out "$RUN/baseline.md" --csv "$RUN/baseline.csv"
fi

# ---------------------------------------------------------------- 2 ---------
if step 2; then
  log "STEP 2 discover: MCTS GA ($S2_ITERS iters) over ${POOL:-all Core ${INKS} cards}"
  "$PY" run.py --db "$DB" deckbuild "${BUILD_OPTS[@]}" "${SEED_ARGS[@]}" --pool "$FULL" \
      --field "${FIELD[@]}" --inks "$INKS" "${G1[@]}" --fitness mcts \
      --workers "$WORKERS" --verify-top 3 --verify-games 0 \
      --checkpoint "$RUN/s2.ck" --out "$RUN/s2_ga.txt" 2>&1 | tee "$RUN/s2.log" | { grep -v '^PROGRESS' || true; }
  "$PY" tools/union_from_checkpoint.py "$RUN/s2.ck" "$RUN/s2_union.txt"
  "$PY" tools/ck_top.py "$RUN/s2.ck" "$RUN/s2_top" 3
  # refine pool = discovered cards + curated pool (dedup by name)
  cat "$RUN/s2_union.txt" "$CURATED" | grep -v '^#' \
    | awk '{ $1=""; sub(/^ /,""); if (!seen[$0]++) print "1 " $0 }' > "$RUN/pool_refine.txt"
  echo "refine pool: $(wc -l < "$RUN/pool_refine.txt") cards" | tee -a "$RUN/run.log"
fi

# ---------------------------------------------------------------- 3 ---------
if step 3; then
  log "STEP 3 refine: MCTS GA ($S3_ITERS iters), more games per matchup"
  # only step 2's best decks: with 2 mutants each they fill every seeded slot of
  # the population, and the seeds/ decks already competed there
  S3_SEEDS=()
  for f in "$RUN"/s2_top_*.txt; do [ -e "$f" ] && S3_SEEDS+=(--seed-deck "$f"); done
  "$PY" run.py --db "$DB" deckbuild "${BUILD_OPTS[@]}" "${S3_SEEDS[@]}" --pool "$RUN/pool_refine.txt" \
      --field "${FIELD[@]}" --inks "$INKS" "${G2[@]}" --fitness mcts \
      --workers "$WORKERS" --verify-top 4 --verify-games 0 \
      --checkpoint "$RUN/s3.ck" --out "$RUN/s3_ga.txt" 2>&1 | tee "$RUN/s3.log" | { grep -v '^PROGRESS' || true; }
  "$PY" tools/union_from_checkpoint.py "$RUN/s3.ck" "$RUN/pool_mcts.txt"
  "$PY" tools/ck_top.py "$RUN/s3.ck" "$RUN/s3_top" 4
  echo "MCTS pool: $(wc -l < "$RUN/pool_mcts.txt") cards" | tee -a "$RUN/run.log"
fi

# ---------------------------------------------------------------- 4 ---------
if step 4; then
  log "STEP 4 finish: MCTS GA ($S4_ITERS iters) over the refined union"
  S4_SEEDS=()
  for f in "$RUN"/s3_top_*.txt; do [ -e "$f" ] && S4_SEEDS+=(--seed-deck "$f"); done
  "$PY" run.py --db "$DB" deckbuild "${BUILD_OPTS[@]}" "${S4_SEEDS[@]}" --pool "$RUN/pool_mcts.txt" \
      --field "${FIELD[@]}" --inks "$INKS" "${G3[@]}" --fitness mcts "${V3[@]}" \
      --workers "$WORKERS" \
      --checkpoint "$RUN/s4.ck" --out "$RUN/s4_champion.txt" 2>&1 | tee "$RUN/s4.log" | { grep -v '^PROGRESS' || true; }
  "$PY" tools/ck_top.py "$RUN/s4.ck" "$RUN/s4_top" 3
fi

# ---------------------------------------------------------------- 5 ---------
if step 5; then
  log "STEP 5 final: candidates + baseline vs every meta deck (MCTS $VERIFY_ITERS)"
  CANDS=()
  # your own list and the earlier champions run as candidates too, so
  # champion.txt is only a new deck if one beats them
  for f in "$RUN/s4_champion.txt" "$RUN"/s4_top_{1,2,best}.txt "$RUN/s3_top_1.txt" \
           "$ROOT/seeds/powerline_${TAG}_mine.txt" "$ROOT/seeds/powerline_${TAG}"_champ-*.txt; do
    [ -e "$f" ] && CANDS+=("$f")
  done
  # drop exact duplicates so they don't waste games
  mapfile -t CANDS < <(for f in "${CANDS[@]}"; do echo "$(sort "$f" | md5sum | cut -c1-12) $f"; done \
                       | sort -u -k1,1 | cut -d' ' -f2-)
  "$PY" tools/check_deck.py --db "$DB" "${REQ_ARGS[@]}" "${CANDS[@]}"
  "$PY" tools/field_eval.py ${ES[@]+"${ES[@]}"} --db "$DB" --decks "${CANDS[@]}" ${BASELINE_META:+"$BASELINE_META"} \
      --field "${FIELD[@]}" --games "$FINAL_GAMES" --policy mcts --iters "$VERIFY_ITERS" \
      --workers "$WORKERS" --target "$TARGET" --robust-lambda "$LAMBDA" \
      --best-out "$RUN/champion.txt" --best-among "${CANDS[@]}" \
      --checkpoint "$RUN/final.ck" --out "$RUN/final.md" --csv "$RUN/final.csv"
  "$PY" tools/check_deck.py --db "$DB" "${REQ_ARGS[@]}" "$RUN/champion.txt"
fi

# ---------------------------------------------------------------- 6 ---------
if step 6; then
  log "STEP 6 cut test on the champion (gauntlet, MCTS $CUT_ITERS)"
  "$PY" run.py --db "$DB" --deck-a "$RUN/champion.txt" gauntlet ${ES[@]+"${ES[@]}"} \
      --field "${FIELD[@]}" --candidates auto --max-candidates 6 \
      --games "$CUT_GAMES" --iters "$CUT_ITERS" --workers "$WORKERS" \
      --checkpoint "$RUN/cuts.ck" --out "$RUN/cuts.txt"
fi

log "DONE. champion: $RUN/champion.txt   report: $RUN/final.md"
cat "$RUN/champion.txt"
