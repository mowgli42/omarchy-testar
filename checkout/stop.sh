#!/usr/bin/env bash
# Kill process groups recorded in start.sh; idempotent.
set -euo pipefail
: "${CHECKOUT_ARTIFACTS:?}"

pids_file="${CHECKOUT_ARTIFACTS}/pids.txt"
[[ -f "$pids_file" ]] || exit 0

while read -r pid; do
  [[ -n "$pid" ]] || continue
  kill -- -"$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
done <"$pids_file"