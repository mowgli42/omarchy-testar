#!/usr/bin/env bash
# Fixture-based explorer: no loopback services to start (smoke runs sim/ directly).
set -euo pipefail
: "${CHECKOUT_ARTIFACTS:?}"
: "${PORT:?}"

PIDS="${CHECKOUT_ARTIFACTS}/pids.txt"
: >"$PIDS"