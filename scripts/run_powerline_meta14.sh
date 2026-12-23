#!/usr/bin/env bash
# =============================================================================
# Powerline deck vs the Set 14 Core meta (all decks in meta_decks/).
#
# Hard constraint: every deck the search makes meets the copy floors in
# REQUIRE below, has at least MIN_SONGS songs and MIN_ONE_DROPS 1-cost permanents, and at most MAX_UNINKABLE copies
# of uninkable cards. Enforced by `run.py deckbuild --force` and re-checked on
# the result by tools/check_deck.py --require.
#
# Card pool: every GA step draws only from POOL (default
# pools/powerline_ruby-amethyst.txt). Set POOL= (empty) to go back to the
# generated pools: build_pool.py for steps 3-4 and every Core card in the two
# inks for step 2.
#
# Steps
#   0  preflight   pools built, seeds legal, every card implemented
#   1  baseline    seed decks + the meta Amethyst/Ruby list vs the field (MCTS)
#                  -> the bar the champion has to clear
#   2  discover    greedy GA over EVERY Core card in the two inks (cheap, wide)
#   3  refine      greedy GA over (discovered cards + curated pool), more games
#   4  mcts-GA     MCTS-fitness GA over the refined union, top decks verified
#   5  final       top decks + baseline, paired seeds, MCTS, vs every meta deck
#                  -> champion.txt (best robust score) + legality check
#   6  cuts        gauntlet cut test on the champion (MCTS)
#
# Fitness everywhere is "robust": mean win rate minus the average shortfall
# below TARGET in each matchup, so the search prefers no losing matchups over
# farming easy ones.
#
# Cost (measured on a 2-core box; MCTS game ~110 core-s at 150 iters,
# ~75 at 100, ~8 at 12; greedy game ~13 core-ms):
#   1 baseline ~55 core-h | 2+3 greedy GA ~3 | 4 MCTS GA + verify ~115
#   5 final ~140 | 6 cuts ~130   => ~450 core-hours total
#   (~5 h on 96 cores, ~15 h on 32, ~3 days on 6). Steps 2-3 alone take
#   minutes and already give a usable greedy-tuned deck in s3_top_1.txt.
#
# Usage
#   scripts/run_powerline_meta14.sh                 # full run
#   SMOKE=1 scripts/run_powerline_meta14.sh         # plumbing check (12 min on 2 cores
#                                             # with a 3-deck FIELD_GLOB)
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
#                       characters, items and locations (default 0, or the
#                       MIN_ONE_DROPS environment variable)
ROOT=${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}   # repo root
PY=${PY:-python3}
DB="$ROOT/card_lists/master_list-core.json"
WORKERS=${WORKERS:-12}
INKS=${INKS:-Ruby,Amethyst}
TARGET=${TARGET:-0.55}
LAMBDA=${LAMBDA:-1.0}
SMOKE=${SMOKE:-0}
FROM=${FROM:-0}
# Hand-made card pool for every GA step (empty = generated pools, see header).
POOL=${POOL-pools/powerline_ruby-amethyst.txt}
# Copy floors, one "NAME:N" per card. Each becomes its own --force (deckbuild)
# and --require (check_deck) flag.
REQUIRE=( "Powerline - World's Greatest Rock Star:4"
          "Powerline - Taking the Stage:2"
#	  "Powerline - Musical Superstar:2"
	  "Peg - Late-Night Vocalist:2")
# minimum number of songs in every deck the search makes (run.py deckbuild --min-songs)
MIN_SONGS=${MIN_SONGS:-12}
# minimum copies of 1-cost permanents (characters, items, locations) in every
# searched deck (run.py deckbuild --min-one-drops)
# maximum copies of uninkable cards in every searched deck (run.py deckbuild --max-uninkable)
MAX_UNINKABLE=${MAX_UNINKABLE:-14}
MIN_ONE_DROPS=${MIN_ONE_DROPS:-8}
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
  G1=(--generations 2 --pop 12 --elite 3 --games 2)
  G2=(--generations 2 --pop 10 --elite 3 --games 2)
  G3=(--generations 1 --pop 6  --elite 2 --games 1 --fit-iters 4)
  V3=(--verify-top 2 --verify-games 1 --verify-iters 10)
  FINAL_GAMES=2; CUT_GAMES=2; CUT_ITERS=10
else
  BASE_GAMES=${BASE_GAMES:-40};  VERIFY_ITERS=${VERIFY_ITERS:-150}
  G1=(--generations 30 --pop 80 --elite 10 --games 8)
  G2=(--generations 25 --pop 60 --elite 8  --games 24)
  G3=(--generations 10 --pop 24 --elite 6  --games 8 --fit-iters 12)
  V3=(--verify-top 4 --verify-games 30 --verify-iters 100)
  FINAL_GAMES=${FINAL_GAMES:-60}; CUT_GAMES=60; CUT_ITERS=100
fi

log()  { echo "=== $* [$(date '+%F %T')]" | tee -a "$RUN/run.log"; }
step() { [ "$FROM" -le "$1" ]; }

# deckbuild options shared by steps 2-4: the Powerline floor and robust fitness
BUILD_OPTS=( "${FORCE[@]}" --min-songs "$MIN_SONGS" --min-one-drops "$MIN_ONE_DROPS" --max-uninkable "$MAX_UNINKABLE" --robust-target "$TARGET" --robust-lambda "$LAMBDA" )

# ---------------------------------------------------------------- 0 ---------
log "STEP 0 preflight  inks=$INKS workers=$WORKERS field=${#FIELD[@]} decks"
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
  log "STEP 2 discover: greedy GA over ${POOL:-all Core ${INKS} cards}"
  "$PY" run.py --db "$DB" deckbuild "${BUILD_OPTS[@]}" "${SEED_ARGS[@]}" --pool "$FULL" \
      --field "${FIELD[@]}" --inks "$INKS" "${G1[@]}" --fitness greedy \
      --workers "$WORKERS" --verify-top 1 --verify-games 1 --verify-iters 1 \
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
  log "STEP 3 refine: greedy GA, more games per matchup"
  S3_SEEDS=("${SEED_ARGS[@]}")
  for f in "$RUN"/s2_top_*.txt; do [ -e "$f" ] && S3_SEEDS+=(--seed-deck "$f"); done
  "$PY" run.py --db "$DB" deckbuild "${BUILD_OPTS[@]}" "${S3_SEEDS[@]}" --pool "$RUN/pool_refine.txt" \
      --field "${FIELD[@]}" --inks "$INKS" "${G2[@]}" --fitness greedy \
      --workers "$WORKERS" --verify-top 1 --verify-games 1 --verify-iters 1 \
      --checkpoint "$RUN/s3.ck" --out "$RUN/s3_ga.txt" 2>&1 | tee "$RUN/s3.log" | { grep -v '^PROGRESS' || true; }
  "$PY" tools/union_from_checkpoint.py "$RUN/s3.ck" "$RUN/pool_mcts.txt"
  "$PY" tools/ck_top.py "$RUN/s3.ck" "$RUN/s3_top" 4
  echo "MCTS pool: $(wc -l < "$RUN/pool_mcts.txt") cards" | tee -a "$RUN/run.log"
fi

# ---------------------------------------------------------------- 4 ---------
if step 4; then
  log "STEP 4 MCTS-fitness GA over the refined union"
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
  # your own list (seeds/powerline_<inks>_mine.txt) runs as a candidate too, so
  # champion.txt is only a new deck if one beats it
  for f in "$RUN/s4_champion.txt" "$RUN"/s4_top_{1,2,best}.txt "$RUN/s3_top_1.txt" \
           "$ROOT/seeds/powerline_${TAG}_mine.txt"; do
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
