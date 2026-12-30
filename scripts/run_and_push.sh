#!/usr/bin/env bash
# =============================================================================
# Run a long pipeline unattended and push its findings to GitHub as it goes.
#
#   scripts/run_and_push.sh                          # run_rs_locations.sh
#   SMOKE=1 scripts/run_and_push.sh                  # quick rehearsal
#   scripts/run_and_push.sh scripts/other.sh         # another pipeline: also
#                                                    #   set RUN=runs/<name>
#
# Findings go to their own branch (BRANCH, default results/<run>-<host>), so
# main and your checked-out files are never touched. That branch holds only the
# run's reports, deck lists and logs, plus a README.md with the current status.
# Checkpoints (*.ck) stay on this machine.
#
# It pushes once before starting (and stops there if the push fails), every
# EVERY seconds (default 1800) when something changed, and once at the end,
# whether the run finished, failed or was stopped with Ctrl-C.
#
# Rerun the same command to resume after a crash or reboot.
# Settings for the pipeline (WORKERS, FROM, PILOT_MISTAKE, ...) pass through.
# =============================================================================
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 1

[ $# -gt 0 ] || set -- scripts/run_rs_locations.sh
SMOKE=${SMOKE:-0}
RUN=${RUN:-runs/rs_locations$([ "$SMOKE" = 1 ] && echo _smoke)}
case $RUN in /*) ;; *) RUN=$ROOT/$RUN ;; esac
export RUN SMOKE
NAME=$(basename "$RUN")
HOST=$(uname -n | cut -d. -f1)
BRANCH=${BRANCH:-results/$NAME-$HOST}
REMOTE=${REMOTE:-origin}
EVERY=${EVERY:-1800}
REF=refs/results/$BRANCH
CONSOLE=$RUN/console.log
mkdir -p "$RUN"

exec 9> "$RUN/.lock"
flock -n 9 || { echo "Already running in $RUN"; exit 1; }

# Never wait for a password or passphrase nobody is there to type
export GIT_TERMINAL_PROMPT=0
if [ -z "${GIT_SSH_COMMAND:-}" ] && ! git config core.sshCommand > /dev/null; then
  export GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=30"
fi

say() { echo "[run_and_push $(date '+%F %T')] $*"; }

write_readme() {   # write_readme STATUS FILE
  {
    echo "# $NAME on $HOST: $1"
    echo
    echo "- Updated: $(date '+%F %T %Z')"
    echo "- Command: \`$CMD\`"
    echo "- Code: $(git rev-parse --short HEAD)$(git diff --quiet HEAD || echo ' + uncommitted changes')"
    if [ -s "$RUN/run.log" ]; then
      printf '\n## Steps\n```\n'; grep '^===' "$RUN/run.log" | tail -n 20; echo '```'
    fi
    if [ -s "$RUN/champion.txt" ]; then
      printf '\n## Champion\n```\n'; cat "$RUN/champion.txt"; echo '```'
    fi
    for f in final baseline; do
      if [ -s "$RUN/$f.md" ]; then printf '\n## %s.md\n\n' "$f"; cat "$RUN/$f.md"; fi
    done
    if [ -s "$CONSOLE" ]; then
      printf '\n## Last output\n```\n'; tail -n 25 "$CONSOLE" | cut -c1-300; echo '```'
    fi
  } > "$2"
}

# Builds the commit with a private index, so the checkout, the staging area and
# the current branch stay as they are.
publish() {   # publish STATUS
  local tmp f blob tree parent commit
  tmp=$(mktemp -d) || return 1
  write_readme "$1" "$tmp/README.md"
  tree=$(
    export GIT_INDEX_FILE=$tmp/index
    for f in "$tmp/README.md" "$RUN"/*.{txt,md,csv,tsv,log,stamp}; do
      [ -f "$f" ] || continue
      blob=$(git hash-object -w --no-filters "$f") || exit 1
      git update-index --add --cacheinfo "100644,$blob,$(basename "$f")" || exit 1
    done
    git write-tree
  ) || { rm -rf "$tmp"; say "could not build the commit"; return 1; }
  rm -rf "$tmp"
  parent=$(git rev-parse -q --verify "$REF" || true)
  commit=$(git commit-tree "$tree" ${parent:+-p "$parent"} -m "$NAME: $1") || return 1
  git update-ref "$REF" "$commit" || return 1
  if git push -q "$REMOTE" "$REF:refs/heads/$BRANCH"; then
    say "pushed to $BRANCH ($1)"
  else
    say "PUSH FAILED ($1); the results are safe in $RUN"; return 1
  fi
}

fingerprint() { cat "$RUN"/*.{txt,md,csv,tsv,log} 2>/dev/null | cksum; }

CMD="$*"
# Continue the branch if it is already on GitHub
git fetch -q "$REMOTE" "+refs/heads/$BRANCH:$REF" 2>/dev/null || true
publish "starting" || { say "Fix git push first; the run was not started."; exit 1; }

say "running: $CMD   (output: $CONSOLE)"
setsid "$@" >> "$CONSOLE" 2>&1 9>&- &
PID=$!
stop() {
  trap '' INT TERM HUP
  say "stopping"; kill -TERM -- "-$PID" 2>/dev/null; wait "$PID" 2>/dev/null
  publish "STOPPED by hand or shutdown"; exit 130
}
trap stop INT TERM HUP

last=$(fingerprint); next=$((SECONDS + EVERY))
while kill -0 "$PID" 2>/dev/null; do
  sleep 5 9>&- & wait $!
  if [ "$SECONDS" -ge "$next" ]; then
    now=$(fingerprint)
    if [ "$now" != "$last" ] && publish "running"; then last=$now; fi
    next=$((SECONDS + EVERY))
  fi
done
wait "$PID"; code=$?

if [ "$code" = 0 ]; then status="FINISHED"; else status="FAILED (exit $code)"; fi
for wait_s in 0 60 300 900 3600; do       # ride out a network outage at the end
  sleep "$wait_s"
  publish "$status" && break
done
exit "$code"
