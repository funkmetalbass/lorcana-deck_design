#!/usr/bin/env bash
# Build an Emerald/Steel deck that beats the Set 14 meta, then prove it.
#
#   0. Preflight : every card in the pool + field is implemented.
#   1. Baseline  : the meta Evasive list vs the field (MCTS). This is the bar.
#   2. Funnel    : 3 deckbuild stages; each stage's surviving card union
#                  becomes the next stage's pool (same idea as run_3stage_*.sh).
#   3. Verify    : champion vs every meta deck, MCTS, many games, both seats.
#   4. Tune      : gauntlet cut test on the champion across the field.
#
# Usage (from anywhere):
#   ./run_meta14_emsteel.sh                 # full run
#   SMOKE=1 ./run_meta14_emsteel.sh         # ~5-10 min end-to-end check of the plumbing
#   WORKERS=32 ./run_meta14_emsteel.sh      # override core count
#   START=3 ./run_meta14_emsteel.sh         # resume at step 3 (stages 1-3 resume from
#                                           # their checkpoints automatically anyway)
# Everything lands in $OUT. Re-running is safe: deckbuild and gauntlet resume
# from their checkpoints.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"     # absolute; resume needs it
cd "$ROOT"
PY="${PY:-python3}"
DB="$ROOT/card_lists/master_list-core.json"   # Core = sets 9-14. NOT master_legal_cardlist.json
INKS="Emerald,Steel"
POOL0="$ROOT/my_decks/emsteel_meta14_pool.txt"
BAR_DECK="$ROOT/meta_decks/set14meta_emerald-steel_evasive.txt"   # deck to beat + GA seed
FIELD=( "$ROOT"/meta_decks/*.txt )
WORKERS="${WORKERS:-$(( $(nproc) - 1 ))}"
START="${START:-0}"
SMOKE="${SMOKE:-0}"

# Deck constraints (see tools/deckbuild_cfg.py). No forced cards, no song floor:
# this is a tempo/removal deck, not a songs deck.
CFG=( --force none --min-songs 0 --min-one-drops 4 --seed-deck "$BAR_DECK" )

#            gens games pop elite fit-iters
S1=(          14    4   60   12    8 )      # broad screening   ~50k games  ~85 core-h
S2=(          12    6   36    9   10 )      # synergy           ~39k games  ~85 core-h
S3=(           8   12   16    5   12 )      # convergence       ~23k games  ~65 core-h
BASE_GAMES=100;   BASE_ITERS=60             # step 1, per matchup            ~17 core-h
VERIFY_GAMES=200; VERIFY_ITERS=60           # step 3, per matchup x 2 decks  ~65 core-h
GAUNT_GAMES=60;   GAUNT_ITERS=60            # step 4, 7 configs x 15 decks   ~70 core-h
# Rough total ~390 core-hours (measured: ~5 core-s/game at 8 iters, ~145 at 150):
#   6 cores ~2.7 days | 32 cores ~12 h | 96 cores ~4 h. Scale WORKERS to your box.
OUT="$ROOT/runs/meta14_emsteel"

if [[ "$SMOKE" == 1 ]]; then
  S1=( 2 1 8 2 2 ); S2=( 1 1 6 2 2 ); S3=( 1 1 4 1 2 )
  VERIFY_GAMES=4; VERIFY_ITERS=10; BASE_GAMES=2; BASE_ITERS=10
  GAUNT_GAMES=2;  GAUNT_ITERS=10
  OUT="$ROOT/runs/meta14_emsteel_SMOKE"
fi
mkdir -p "$OUT"
log() { echo "=== $* $(date '+%F %T')" | tee -a "$OUT/chain.log"; }

stage() {   # stage N in_pool out_pool gens games pop elite iters
  local n=$1 in=$2 out=$3; shift 3
  local g=$1 k=$2 p=$3 e=$4 it=$5
  log "STAGE $n START pool=$(grep -c '^[0-9]' "$in") cards"
  $PY tools/deckbuild_cfg.py "${CFG[@]}" -- \
    --db "$DB" deckbuild \
    --pool "$in" --field "${FIELD[@]}" --inks "$INKS" \
    --generations "$g" --games "$k" --pop "$p" --elite "$e" \
    --fitness mcts --fit-iters "$it" --workers "$WORKERS" \
    --verify-top 1 --verify-games 1 --verify-iters 1 \
    --checkpoint "$OUT/stage$n.ck" --out "$OUT/stage${n}_champion.txt" \
    2>&1 | tee "$OUT/stage$n.log"
  if [[ -n "$out" ]]; then
    $PY union_from_checkpoint.py "$OUT/stage$n.ck" "$out"
    log "STAGE $n DONE -> next pool $(grep -c '^[0-9]' "$out") cards"
  else
    log "STAGE $n DONE"
  fi
}

log "CHAIN START  field=${#FIELD[@]} decks  workers=$WORKERS  smoke=$SMOKE"

# ---- 0. Preflight -----------------------------------------------------------
if (( START <= 0 )); then
  log "STEP 0 preflight"
  $PY tools/list_unimplemented.py --db "$DB" --decks "$POOL0" "${FIELD[@]}" --check
fi

# ---- 1. Baseline: the bar to beat --------------------------------------------
if (( START <= 1 )); then
  log "STEP 1 baseline (meta Evasive vs field)"
  $PY tools/roundrobin.py --db "$DB" --hero "$BAR_DECK" --decks "${FIELD[@]}" \
    --policy mcts --iters "$BASE_ITERS" --games "$BASE_GAMES" \
    --workers "$WORKERS" --out "$OUT/baseline.txt"
fi

# ---- 2. Deckbuild funnel ------------------------------------------------------
if (( START <= 2 )); then
  stage 1 "$POOL0"            "$OUT/pool_2.txt" "${S1[@]}"
  stage 2 "$OUT/pool_2.txt"   "$OUT/pool_3.txt" "${S2[@]}"
  stage 3 "$OUT/pool_3.txt"   ""                "${S3[@]}"
  cp "$OUT/stage3_champion.txt" "$OUT/CHAMPION.txt"
fi

# ---- 3. Verify champion vs every meta deck -----------------------------------
if (( START <= 3 )); then
  log "STEP 3 verify CHAMPION + baseline vs field (same seeds)"
  $PY tools/roundrobin.py --db "$DB" --hero "$OUT/CHAMPION.txt" "$BAR_DECK" \
    --decks "${FIELD[@]}" --policy mcts --iters "$VERIFY_ITERS" \
    --games "$VERIFY_GAMES" --workers "$WORKERS" --out "$OUT/verify.txt"
fi

# ---- 4. Cut test on the champion --------------------------------------------
if (( START <= 4 )); then
  log "STEP 4 gauntlet cut test"
  $PY run.py --db "$DB" --deck-a "$OUT/CHAMPION.txt" gauntlet \
    --field "${FIELD[@]}" --candidates auto --max-candidates 6 \
    --games "$GAUNT_GAMES" --iters "$GAUNT_ITERS" --a mcts --b mcts \
    --workers "$WORKERS" --checkpoint "$OUT/gauntlet.ckpt" --out "$OUT/gauntlet.txt"
fi

log "CHAIN COMPLETE. Champion: $OUT/CHAMPION.txt   Results: $OUT/verify.txt"
