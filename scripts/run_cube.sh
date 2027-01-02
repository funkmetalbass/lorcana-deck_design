#!/usr/bin/env bash
# Balance the cube with the stronger AI (MCTS), then measure the result.
#   SMOKE=1 scripts/run_cube.sh     # a few minutes, checks that everything works
#   scripts/run_cube.sh             # the real run, all 63 packs
#   FROM=runs/cube/packs.json scripts/run_cube.sh
#       # start from a finished 48-pack run: keep its single-ink packs, add the 15 dual-ink ones
# Safe to stop: run the same command again and it resumes.
# Settings: WORKERS, GAMES (per round), ROUNDS, REPORT_GAMES, MATCHUPS, MATCHUP_GAMES, ITERS, RUN, PY
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python3}; WORKERS=${WORKERS:-12}; ITERS=${ITERS:-40}
if [ "${SMOKE:-0}" = 1 ]; then
  RUN=${RUN:-runs/cube63_smoke}; GAMES=${GAMES:-96}; ROUNDS=${ROUNDS:-1}
  REPORT_GAMES=${REPORT_GAMES:-96}; MATCHUPS=${MATCHUPS:-4}; MATCHUP_GAMES=${MATCHUP_GAMES:-8}
else
  RUN=${RUN:-runs/cube63}; GAMES=${GAMES:-15000}; ROUNDS=${ROUNDS:-3}
  REPORT_GAMES=${REPORT_GAMES:-20000}; MATCHUPS=${MATCHUPS:-60}; MATCHUP_GAMES=${MATCHUP_GAMES:-100}
fi
export LORCANA_MCTS_ROLLOUT_CAP=${LORCANA_MCTS_ROLLOUT_CAP:-2}
export LORCANA_MCTS_EVAL=${LORCANA_MCTS_EVAL:-learned}
mkdir -p "$RUN"
# Work from a copy, so a resumed run starts from the same cube.
if [ ! -f "$RUN/start.json" ]; then
  if [ -n "${FROM:-}" ]; then
    $PY tools/cube_packs.py add-duals --cube "$FROM" --out "$RUN/start.tmp"
    mv "$RUN/start.tmp" "$RUN/start.json"
  else
    cp cube/packs.json "$RUN/start.json"
  fi
fi
AI=(--policy mcts --iters "$ITERS" --workers "$WORKERS" --checkpoint "$RUN/games")
$PY tools/cube_packs.py check --cube "$RUN/start.json"
$PY tools/cube_packs.py balance --cube "$RUN/start.json" --out "$RUN/packs.json" \
    --rounds "$ROUNDS" --games "$GAMES" "${AI[@]}" | tee "$RUN/balance.txt"
$PY tools/cube_packs.py check --cube "$RUN/packs.json"
$PY tools/cube_packs.py report --cube "$RUN/packs.json" --out "$RUN/report.txt" --games "$REPORT_GAMES" \
    --matchups "$MATCHUPS" --matchup-games "$MATCHUP_GAMES" "${AI[@]}"
$PY tools/cube_packs.py export --cube "$RUN/packs.json" --out "$RUN/packs"
echo "Done: $RUN/packs.json, $RUN/report.txt and one list per pack in $RUN/packs/"
