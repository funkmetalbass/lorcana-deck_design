#!/usr/bin/env bash
# =============================================================================
# Ruby/Steel Locations vs the Set 14 Core meta (all decks in meta_decks/),
# upgraded for a pilot who makes mistakes.
#
# Starts from my_decks/ruby-steel_locations.txt (the same list as
# meta_decks/set14meta_ruby-steel_locations.txt) and searches
# pools/ruby-steel_locations_meta14.txt: those 16 cards plus 18 more.
#
# Every deck the search makes holds 4 Beast - Snowfield Troublemaker and at
# most MAX_UNINKABLE (16, what the current list runs) uninkable cards. The
# final candidates and the champion are re-checked with tools/check_deck.py.
#
# The deck being built is played by a weaker pilot: on each decision with a
# real choice, it plays another move than its best with chance PILOT_MISTAKE
# (10%; about 84 Elo weaker), picked among moves the search found plausible.
# Its opponents play at full strength. So the search favours decks that still
# win when misplayed. Every win rate this run prints is with that pilot.
#
# MCTS uses short rollouts in every step: 2 half-turns, then the learned
# evaluator scores the position (MCTS_ROLLOUT_CAP, MCTS_EVAL below).
#
# Steps
#   0  preflight   pool and seeds legal, every card implemented
#   1  baseline    the seeds + the current list vs the field
#   2  discover    GA over the pool: many decks, few games each
#   3  refine      GA from step 2's best decks: deeper search, more games
#   4  finish      GA over step 3's cards: most games, top decks verified
#   5  final       top decks, the seeds and the current list, paired seeds
#                  -> champion.txt (best robust score)
#   6  cuts        gauntlet cut test on the champion
#
# Fitness ("score" in the logs) is the mean win rate minus the average
# shortfall below TARGET per matchup. It is not a win rate; those are printed
# next to it, with the on-the-play / on-the-draw split.
#
# Cost: about the same as scripts/run_heihei_emsteel.sh (~145 core-hours
# before early stopping), so roughly a day on 6 cores.
#
# Usage
#   SMOKE=1 scripts/run_rs_locations.sh       # plumbing check first (~15 min)
#   scripts/run_rs_locations.sh               # full run on 6 cores
#   FROM=4 scripts/run_rs_locations.sh        # resume at a step; rerunning the
#                                             # same command also resumes inside one
#   PILOT_MISTAKE=0.2 RUN=runs/rs_loc_m20 ... # other settings need a new RUN folder
#   PILOT_MISTAKE=0 ...                       # both seats at full strength
#   PILOT_STYLE=styles/my-style.json RUN=runs/rs_loc_mystyle ...   # played like you
#   MAX_UNINKABLE=12 RUN=runs/rs_loc_u12 ...  # fewer uninkables
# Your own variant: save it as seeds/ruby-steel_locations_<name>.txt and it is
# both a seed (step 2) and a candidate (step 5).
# =============================================================================
set -euo pipefail
ROOT=${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}   # repo root
cd "$ROOT"
PY=${PY:-python3}
DB=${DB:-"$ROOT/card_lists/master_list-core.json"}
WORKERS=${WORKERS:-12}
export LORCANA_MCTS_ROLLOUT_CAP=${MCTS_ROLLOUT_CAP:-2}
export LORCANA_MCTS_EVAL=${MCTS_EVAL:-learned}      # learned | plan | basic
# the deck being built is played with mistakes (lorcana/pilot.py); 0 = off
# PILOT_STYLE=styles/x.json: played like the person that file was fitted to
# instead (tools/style_fit.py); it replaces PILOT_MISTAKE and PILOT_ITERS
if [ -n "${PILOT_STYLE:-}" ]; then
  [ -f "$PILOT_STYLE" ] || { echo "PILOT_STYLE not found: $PILOT_STYLE"; exit 1; }
  export LORCANA_PILOT_STYLE="$PILOT_STYLE"
  unset LORCANA_PILOT_MISTAKE LORCANA_PILOT_ITERS
  PILOT_DESC=$("$PY" -c 'from lorcana import pilot; print(pilot.describe())')
else
  export LORCANA_PILOT_MISTAKE=${PILOT_MISTAKE:-0.1}
  if [ -n "${PILOT_ITERS:-}" ]; then export LORCANA_PILOT_ITERS="$PILOT_ITERS"; fi
  PILOT_DESC=
fi
INKS=Ruby,Steel
POOL=${POOL:-pools/ruby-steel_locations_meta14.txt}
# Copy floors, "NAME:N"; "A|B:N" = at least N of one of them
REQUIRE=(
    "Beast - Snowfield Troublemaker:4"
    "Winterspell:2"
)
MAX_UNINKABLE=${MAX_UNINKABLE:-12}
MIN_ONE_DROPS=${MIN_ONE_DROPS:-0}                   # off unless you set it
TARGET=${TARGET:-0.55}
LAMBDA=${LAMBDA:-1.0}
SMOKE=${SMOKE:-0}
FROM=${FROM:-0}
EARLY_STOP=${EARLY_STOP:-1}
FIELD_GLOB=${FIELD_GLOB:-meta_decks/*.txt}
BASELINE_META="$ROOT/meta_decks/set14meta_ruby-steel_locations.txt"   # = my_decks/ruby-steel_locations.txt
RUN=${RUN:-"$ROOT/runs/rs_locations$([ "$SMOKE" = 1 ] && echo _smoke || true)"}
mkdir -p "$RUN"

# ---------------------------------------------------------------- knobs -----
if [ "$SMOKE" = 1 ]; then
  BASE_GAMES=2; FINAL_GAMES=2; VERIFY_ITERS=10; CUT_GAMES=2; CUT_ITERS=5
  S2_ITERS=4; S3_ITERS=4; S4_ITERS=4
  S2_GAMES=2; S3_GAMES=2; S4_GAMES=2
  G2=(--generations 1 --pop 12 --elite 2)
  G3=(--generations 1 --pop 8 --elite 2)
  G4=(--generations 1 --pop 8 --elite 2)
  V4=(--verify-top 2 --verify-games 2 --verify-iters 5)
else
  BASE_GAMES=${BASE_GAMES:-40}; FINAL_GAMES=${FINAL_GAMES:-60}; VERIFY_ITERS=${VERIFY_ITERS:-150}
  CUT_GAMES=${CUT_GAMES:-60}; CUT_ITERS=${CUT_ITERS:-100}
  # MCTS iterations per decision, and games per matchup (even = half on the
  # play, half on the draw), in the three GA steps
  S2_ITERS=${S2_ITERS:-25}; S3_ITERS=${S3_ITERS:-50}; S4_ITERS=${S4_ITERS:-50}
  S2_GAMES=${S2_GAMES:-6};  S3_GAMES=${S3_GAMES:-8};  S4_GAMES=${S4_GAMES:-12}
  G2=(--generations 12 --pop 40 --elite 6)
  G3=(--generations 6  --pop 24 --elite 5)
  G4=(--generations 8  --pop 16 --elite 4)
  V4=(--verify-top 4 --verify-games 30 --verify-iters 100)
fi

FORCE=(); REQ_ARGS=(--max-uninkable "$MAX_UNINKABLE")
for r in "${REQUIRE[@]}"; do FORCE+=(--force "$r"); REQ_ARGS+=(--require "$r"); done
ES=(); if [ "$EARLY_STOP" = 1 ]; then ES=(--early-stop); fi
FIELD=(); for f in $FIELD_GLOB; do FIELD+=("$ROOT/$f"); done
SEEDS=(); for f in seeds/ruby-steel_locations_*.txt; do [ -e "$f" ] && SEEDS+=("$ROOT/$f"); done
SCORE=(--target "$TARGET" --robust-lambda "$LAMBDA")

log()  { echo "=== $* [$(date '+%F %T')]" | tee -a "$RUN/run.log"; }
step() { [ "$FROM" -le "$1" ]; }

# search NAME POOL OUT [deckbuild options...]: one GA step
search() {
  local name=$1 pool=$2 out=$3; shift 3
  "$PY" run.py --db "$DB" deckbuild "${FORCE[@]}" --max-uninkable "$MAX_UNINKABLE" \
      --min-one-drops "$MIN_ONE_DROPS" --robust-target "$TARGET" --robust-lambda "$LAMBDA" \
      --pool "$pool" --field "${FIELD[@]}" --inks "$INKS" --fitness mcts \
      --workers "$WORKERS" --checkpoint "$RUN/$name.ck" --out "$RUN/$out" "$@" 2>&1 \
    | tee "$RUN/$name.log" | { grep -v '^PROGRESS' || true; }
}
# seed_args FILE...: --seed-deck flags for the files that exist, in SEED_ARGS
seed_args() {
  SEED_ARGS=(); local f
  for f in "$@"; do if [ -e "$f" ]; then SEED_ARGS+=(--seed-deck "$f"); fi; done
}

# ---------------------------------------------------------------- 0 ---------
log "STEP 0 preflight  workers=$WORKERS field=${#FIELD[@]} decks rollout=$LORCANA_MCTS_ROLLOUT_CAP:$LORCANA_MCTS_EVAL ${PILOT_DESC:-pilot=mistake:${LORCANA_PILOT_MISTAKE:-}${LORCANA_PILOT_ITERS:+,iters:$LORCANA_PILOT_ITERS}}"
[ -f "$POOL" ] || { echo "POOL not found: $POOL"; exit 1; }
CARDS="$RUN/pool.txt"
grep -v '^#' "$POOL" > "$CARDS"
echo "pool: $POOL ($(grep -c . "$CARDS") cards)" | tee -a "$RUN/run.log"

# Checkpoints resume by path, so refuse a folder that holds another search or
# games played with other rollout settings.
guard() {   # guard STAMPFILE TEXT CHECKPOINT...
  local file=$1 text=$2 f; shift 2
  for f in "$@"; do
    if [ -e "$f" ] && [ "$(cat "$file" 2>/dev/null)" != "$text" ]; then
      echo "ERROR: $RUN holds checkpoints from a run with other settings."
      echo "  then: $(cat "$file" 2>/dev/null)"; echo "  now:  $text"
      echo "Use a new folder, e.g. RUN=runs/rs_locations_2 $0"; exit 1
    fi
  done
  echo "$text" > "$file"
}
sum() { cksum | cut -d' ' -f1; }
guard "$RUN/play.stamp" "rollout=$LORCANA_MCTS_ROLLOUT_CAP eval=$LORCANA_MCTS_EVAL ${PILOT_DESC:-pilot=${LORCANA_PILOT_MISTAKE:-}:${LORCANA_PILOT_ITERS:-same}} db=$(sum < "$DB") field=$(cat "${FIELD[@]}" | sum)" \
    "$RUN"/*.ck
if step 4; then
  guard "$RUN/search.stamp" "iters=$S2_ITERS:$S3_ITERS:$S4_ITERS games=$S2_GAMES:$S3_GAMES:$S4_GAMES uninkable=$MAX_UNINKABLE one_drops=$MIN_ONE_DROPS pool=$(sort "$CARDS" | sum) require=${REQUIRE[*]}" \
      "$RUN"/s[234].ck
fi

"$PY" tools/check_deck.py --db "$DB" "${REQ_ARGS[@]}" "${SEEDS[@]}"
"$PY" tools/list_unimplemented.py --db "$DB" --decks "$CARDS" "${FIELD[@]}" \
    --check --out "$RUN/unimplemented.tsv" \
  || { echo "Unimplemented cards in the pool or field: see $RUN/unimplemented.tsv"; exit 1; }

# ---------------------------------------------------------------- 1 ---------
if step 1; then
  log "STEP 1 baseline (MCTS $VERIFY_ITERS, $BASE_GAMES games per matchup)"
  "$PY" tools/field_eval.py ${ES[@]+"${ES[@]}"} --db "$DB" --decks "${SEEDS[@]}" "$BASELINE_META" \
      --field "${FIELD[@]}" --games "$BASE_GAMES" --policy mcts --iters "$VERIFY_ITERS" \
      --workers "$WORKERS" "${SCORE[@]}" \
      --checkpoint "$RUN/baseline.ck" --out "$RUN/baseline.md" --csv "$RUN/baseline.csv"
fi

# ---------------------------------------------------------------- 2 ---------
if step 2; then
  log "STEP 2 discover (MCTS $S2_ITERS, $S2_GAMES games per matchup)"
  seed_args "${SEEDS[@]}" "$BASELINE_META"
  search s2 "$CARDS" s2_ga.txt "${SEED_ARGS[@]}" "${G2[@]}" \
      --games "$S2_GAMES" --fit-iters "$S2_ITERS" --verify-top 3 --verify-games 0
  "$PY" tools/ck_top.py "$RUN/s2.ck" "$RUN/s2_top" 3
fi

# ---------------------------------------------------------------- 3 ---------
if step 3; then
  log "STEP 3 refine (MCTS $S3_ITERS, $S3_GAMES games per matchup)"
  seed_args "$RUN"/s2_top_*.txt
  search s3 "$CARDS" s3_ga.txt "${SEED_ARGS[@]}" "${G3[@]}" \
      --games "$S3_GAMES" --fit-iters "$S3_ITERS" --verify-top 4 --verify-games 0
  "$PY" tools/union_from_checkpoint.py "$RUN/s3.ck" "$RUN/pool_finish.txt"
  "$PY" tools/ck_top.py "$RUN/s3.ck" "$RUN/s3_top" 4
  echo "finish pool: $(wc -l < "$RUN/pool_finish.txt") cards" | tee -a "$RUN/run.log"
fi

# ---------------------------------------------------------------- 4 ---------
if step 4; then
  log "STEP 4 finish (MCTS $S4_ITERS, $S4_GAMES games per matchup)"
  seed_args "$RUN"/s3_top_*.txt
  search s4 "$RUN/pool_finish.txt" s4_champion.txt "${SEED_ARGS[@]}" "${G4[@]}" \
      --games "$S4_GAMES" --fit-iters "$S4_ITERS" "${V4[@]}"
  "$PY" tools/ck_top.py "$RUN/s4.ck" "$RUN/s4_top" 3
fi

# ---------------------------------------------------------------- 5 ---------
if step 5; then
  log "STEP 5 final (MCTS $VERIFY_ITERS, up to $FINAL_GAMES games per matchup)"
  CANDS=()
  for f in "$RUN/s4_champion.txt" "$RUN"/s4_top_{1,2,best}.txt "$RUN/s3_top_1.txt" "${SEEDS[@]}"; do
    if [ -e "$f" ]; then CANDS+=("$f"); fi
  done
  # drop exact duplicates so they don't waste games
  mapfile -t CANDS < <(for f in "${CANDS[@]}"; do echo "$(sort "$f" | sum) $f"; done \
                       | sort -u -k1,1 | cut -d' ' -f2-)
  "$PY" tools/check_deck.py --db "$DB" "${REQ_ARGS[@]}" "${CANDS[@]}"
  "$PY" tools/field_eval.py ${ES[@]+"${ES[@]}"} --db "$DB" --decks "${CANDS[@]}" "$BASELINE_META" \
      --field "${FIELD[@]}" --games "$FINAL_GAMES" --policy mcts --iters "$VERIFY_ITERS" \
      --workers "$WORKERS" "${SCORE[@]}" \
      --best-out "$RUN/champion.txt" --best-among "${CANDS[@]}" \
      --checkpoint "$RUN/final.ck" --out "$RUN/final.md" --csv "$RUN/final.csv"
  "$PY" tools/check_deck.py --db "$DB" "${REQ_ARGS[@]}" "$RUN/champion.txt"
fi

# ---------------------------------------------------------------- 6 ---------
if step 6; then
  log "STEP 6 cut test on the champion (MCTS $CUT_ITERS)"
  "$PY" run.py --db "$DB" --deck-a "$RUN/champion.txt" gauntlet ${ES[@]+"${ES[@]}"} \
      --field "${FIELD[@]}" --candidates auto --max-candidates 6 \
      --games "$CUT_GAMES" --iters "$CUT_ITERS" --workers "$WORKERS" \
      --checkpoint "$RUN/cuts.ck" --out "$RUN/cuts.txt"
fi

log "DONE. champion: $RUN/champion.txt   report: $RUN/final.md"
cat "$RUN/champion.txt"
