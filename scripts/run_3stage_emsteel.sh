#!/usr/bin/env bash
# Four-stage deckbuild funnel (Emerald/Steel), unattended. Each stage ~40h on 6
# cores; between stages the surviving population's card union becomes the next
# stage's pool.
#
#   Stage 1: search emsteel_pool_1.txt  -> checkpoint -> union -> emsteel_pool_2.txt
#   Stage 2: search emsteel_pool_2.txt  -> checkpoint -> union -> emsteel_pool_3.txt
#   Stage 3: search emsteel_pool_3.txt  -> checkpoint -> union -> emsteel_pool_4.txt
#   Stage 4: search emsteel_pool_4.txt  -> checkpoint (final)
#
# `set -e` halts the whole chain if any stage or union step fails, so a broken
# pool never silently feeds the next stage.
#
# Usage (from anywhere; paths are worked out from this script's location):
#   scripts/run_3stage_emsteel.sh                  # full run
#   SMOKE=1 scripts/run_3stage_emsteel.sh          # plumbing check, a few minutes
#   WORKERS=32 PY=python3.13 scripts/run_3stage_emsteel.sh
#   FIELD_GLOB="meta_decks/*.txt" scripts/run_3stage_emsteel.sh   # other field
#
# Checkpoints and each stage's best decks go to $RUN (default runs/emsteel_3stage,
# or runs/emsteel_3stage_smoke with SMOKE=1). The union pools 2-4 are written to
# my_decks/ as before -- except with SMOKE=1, where they stay in $RUN so a smoke
# run never overwrites your pool files.
set -euo pipefail

# All paths are absolute: the checkpoint resume guard compares the pool's
# absolute path, so relative paths would break resume after an interruption.
ROOT=${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
PY=${PY:-python3}
DB=${DB:-"$ROOT/card_lists/master_list-core.json"}
WORKERS=${WORKERS:-6}
SMOKE=${SMOKE:-0}
RUN=${RUN:-"$ROOT/runs/emsteel_3stage$([ "$SMOKE" = 1 ] && echo _smoke)"}
FIELD_GLOB=${FIELD_GLOB:-opponent_decks/*.txt}

cd "$ROOT"
mkdir -p "$RUN"

POOL1=${POOL1:-"$ROOT/my_decks/emsteel_pool_1.txt"}
if [ "$SMOKE" = 1 ]; then POOLS_DIR="$RUN"; else POOLS_DIR="$ROOT/my_decks"; fi
POOL2="$POOLS_DIR/emsteel_pool_2.txt"
POOL3="$POOLS_DIR/emsteel_pool_3.txt"
POOL4="$POOLS_DIR/emsteel_pool_4.txt"

CK1="$RUN/emsteel_stage1.ck"
CK2="$RUN/emsteel_stage2.ck"
CK3="$RUN/emsteel_stage3.ck"
CK4="$RUN/emsteel_stage4.ck"

FIELD=( $(ls -d $FIELD_GLOB | sed "s|^|$ROOT/|") )   # absolute paths, expanded once

if [ "$SMOKE" = 1 ]; then
  S1=(--generations 1 --games 1 --pop 6 --elite 2 --fit-iters 2 --verify-top 1 --verify-games 1 --verify-iters 1)
  S2=("${S1[@]}"); S3=("${S1[@]}"); S4=("${S1[@]}")
else
  S1=(--generations 16 --games 8  --pop 90 --elite 15 --fit-iters 8  --verify-top 1 --verify-games 1   --verify-iters 1)
  S2=(--generations 14 --games 16 --pop 45 --elite 10 --fit-iters 10 --verify-top 1 --verify-games 1   --verify-iters 1)
  S3=(--generations 12 --games 32 --pop 25 --elite 7  --fit-iters 10 --verify-top 1 --verify-games 1   --verify-iters 1)
  S4=(--generations 8  --games 64 --pop 12 --elite 4  --fit-iters 12 --verify-top 4 --verify-games 150 --verify-iters 150)
fi

# The deck constraints this chain has always run with. Until Dec 16 they were
# built into `run.py deckbuild` (which now forces nothing by default); they are
# spelled out here so the chain searches exactly as before. Remove or change
# them to search without the Powerline / Max Goof floors and the quotas.
# (A forced card that is not ink-legal is skipped with a warning.)
FLOORS=(--force "Powerline - World's Greatest Rock Star:4" --force "Max Goof - Chart Topper:4"
        --min-songs 12 --min-one-drops 4)

stage() {   # stage N POOL CHECKPOINT knobs...
  local n=$1 pool=$2 ck=$3; shift 3
  echo "=== STAGE $n START $(date) ==="
  "$PY" run.py --db "$DB" \
    --deck-a "$pool" --deck-b "$pool" \
    deckbuild "${FLOORS[@]}" \
    --pool "$pool" \
    --field "${FIELD[@]}" \
    --inks Emerald,Steel \
    --fitness mcts --workers "$WORKERS" \
    "$@" \
    --checkpoint "$ck" --out "$RUN/emsteel_stage$n.txt"
}

echo "=== CHAIN START $(date) ==="
echo "field decks: ${#FIELD[@]}   run dir: $RUN"

# --------- Stage 1: broad screening ---------
stage 1 "$POOL1" "$CK1" "${S1[@]}"
"$PY" tools/union_from_checkpoint.py "$CK1" "$POOL2"
echo "=== STAGE 1 DONE $(date) ==="

# --------- Stage 2: energy / synergy ---------
stage 2 "$POOL2" "$CK2" "${S2[@]}"
"$PY" tools/union_from_checkpoint.py "$CK2" "$POOL3"
echo "=== STAGE 2 DONE $(date) ==="

# --------- Stage 3: high-precision meta countering (focused pool, deepest) ~38h ---------
stage 3 "$POOL3" "$CK3" "${S3[@]}"
"$PY" tools/union_from_checkpoint.py "$CK3" "$POOL4"
echo "=== STAGE 3 DONE $(date) ==="

# --------- Stage 4: convergence & core isolation ---------
stage 4 "$POOL4" "$CK4" "${S4[@]}"
echo "=== STAGE 4 DONE $(date) ==="

# --------- Stage 5: final verification (e.g. on a 32-core machine) ---------
# Resume stage 4's checkpoint with the same --pool (same ABSOLUTE path) and the
# same --generations, so no new generations run and it goes straight to final
# scoring + verification, e.g.:
#   "$PY" run.py --db "$DB" --deck-a "$POOL4" --deck-b "$POOL4" deckbuild \
#     --pool "$POOL4" --field "${FIELD[@]}" --inks Emerald,Steel \
#     --generations 8 --games 64 --pop 12 --elite 4 --fitness mcts --fit-iters 12 \
#     --verify-top 8 --verify-games 100 --verify-iters 150 --workers "$WORKERS" \
#     --checkpoint "$CK4" --out "$RUN/emsteel_FINAL_champion.txt"

echo "=== CHAIN COMPLETE $(date) ==="
echo "Final population is in: $CK4"
