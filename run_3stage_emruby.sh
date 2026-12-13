#!/usr/bin/env bash
# Three-stage deckbuild funnel, unattended. Each stage ~40h on 6 cores; between
# stages the surviving population's card union becomes the next stage's pool.
#
#   Stage 1: search emruby_pool.txt        -> checkpoint -> union -> emruby_pool_2.txt
#   Stage 2: search emruby_pool_2.txt      -> checkpoint -> union -> emruby_pool_3.txt
#   Stage 3: search emruby_pool_3.txt      -> checkpoint (final; you take this to the 32-core box)
#
# `set -e` halts the whole chain if any stage or union step fails, so a broken
# pool never silently feeds the next stage.
set -euo pipefail

# ---- EDIT THESE THREE TO ABSOLUTE PATHS ON YOUR MACHINE ----
# Absolute paths are REQUIRED: the checkpoint resume guard compares the pool's
# absolute path, so relative paths break resume if the run is ever interrupted.
#ROOT=/home/ec2-user                      # dir containing run.py, my_decks/, opponent_decks/
ROOT=/home/funkmetalbass/git-repos/lorcana_trainer
PY=python3
DB="$ROOT/master_legal_cardlist.json"
# ------------------------------------------------------------

cd "$ROOT"

POOL1="$ROOT/my_decks/emruby_pool_1.txt"
POOL2="$ROOT/my_decks/emruby_pool_2.txt"
POOL3="$ROOT/my_decks/emruby_pool_3.txt"
POOL4="$ROOT/my_decks/emruby_pool_4.txt"

CK1="$ROOT/emruby_stage1.ck"
CK2="$ROOT/emruby_stage2.ck"
CK3="$ROOT/emruby_stage3.ck"
CK4="$ROOT/emruby_stage4.ck"

FIELD=( "$ROOT"/opponent_decks/* )       # expands once, here, to absolute paths

WORKERS=6

echo "=== CHAIN START $(date) ==="
echo "field decks: ${#FIELD[@]}"

# --------- Stage 1: BROAD SCEEENING ---------
echo "=== STAGE 1 START $(date) ==="
$PY run.py --db "$DB" \
  --deck-a "$POOL1" --deck-b "$POOL1" \
  deckbuild \
  --pool "$POOL1" \
  --field "${FIELD[@]}" \
  --inks Emerald,Ruby \
  --generations 16 --games 8 --pop 90 --elite 20 \
  --fitness mcts --fit-iters 8 --workers ${WORKERS} \
  --verify-top 1 --verify-games 1 --verify-iters 1 \
  --checkpoint "$CK1" --out "$ROOT/emruby_stage1.txt"

$PY union_from_checkpoint.py "$CK1" "$POOL2"
echo "=== STAGE 1 DONE $(date) ==="

# --------- Stage 2: ENERGY/SYNERGY ---------
echo "=== STAGE 2 START $(date) ==="
$PY run.py --db "$DB" \
  --deck-a "$POOL2" --deck-b "$POOL2" \
  deckbuild \
  --pool "$POOL2" \
  --field "${FIELD[@]}" \
  --inks Emerald,Ruby \
  --generations 14 --games 16 --pop 45 --elite 10 \
  --fitness mcts --fit-iters 10 --workers ${WORKERS} \
  --verify-top 1 --verify-games 1 --verify-iters 1 \
  --checkpoint "$CK2" --out "$ROOT/emruby_stage2.txt"

$PY union_from_checkpoint.py "$CK2" "$POOL3"
echo "=== STAGE 2 DONE $(date) ==="

# --------- Stage 3: HIGH-PRECISION META COUNTERING (focused pool, deepest) ~38h ---------
echo "=== STAGE 3 START $(date) ==="
$PY run.py --db "$DB" \
  --deck-a "$POOL3" --deck-b "$POOL3" \
  deckbuild \
  --pool "$POOL3" \
  --field "${FIELD[@]}" \
  --inks Emerald,Ruby \
  --generations 12 --games 32 --pop 25 --elite 7 \
  --fitness mcts --fit-iters 10 --workers ${WORKERS} \
  --verify-top 1 --verify-games 1 --verify-iters 1 \
  --checkpoint "$CK3" --out "$ROOT/emruby_stage3.txt"

$PY union_from_checkpoint.py "$CK3" "$POOL4"
echo "=== STAGE 3 DONE $(date) ==="

# --------- Stage 4: CONVERGENCE & CORE ISOLATION ---------
echo "=== STAGE 4 START $(date) ==="
$PY run.py --db "$DB" \
  --deck-a "$POOL4" --deck-b "$POOL4" \
  deckbuild \
  --pool "$POOL4" \
  --field "${FIELD[@]}" \
  --inks Emerald,Ruby \
  --generations 8 --games 64 --pop 12 --elite 4 \
  --fitness mcts --fit-iters 12 --workers ${WORKERS} \
  --verify-top 4 --verify-games 150 --verify-iters 150 \
  --checkpoint "$CK4" --out "$ROOT/emruby_stage4.txt"
echo "=== STAGE 4 DONE $(date) ==="

# --------- Stage 5: FINAL VERIFICATION (run on the 32-core machine) ---------
# Resumes stage 4's checkpoint. --generations MUST equal stage 4's value (14)
# so ZERO new generations run -- it goes straight to final-scoring + verify.
# --pool MUST be the same POOL4 file, and its ABSOLUTE path must match what the
# checkpoint stored, or resume silently regenerates a fresh population.
#python3.10 run.py --db "$DB" \
#  --deck-a "$POOL4" --deck-b "$POOL4" \
#  deckbuild \
#  --pool "$POOL4" \
#  --field "${FIELD[@]}" \
#  --inks Emerald,Ruby \
#  --generations 10 \
#  --games  --pop 40 --elite 4 \
#  --fitness mcts --fit-iters 12 \
#  --verify-top 8 --verify-games 120 --verify-iters 150 \
#  --workers ${WORKERS} \
#  --checkpoint "$CK4" --out "$ROOT/emruby_FINAL_champion.txt"

echo "=== CHAIN COMPLETE $(date) ==="
echo "Final population is in: $CK4"
#echo "Take that checkpoint to the 32-core machine for verification."
