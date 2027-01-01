#!/usr/bin/env bash
# Same fast checks as .github/workflows/sim.yml explore job (fixture simulators only).
set -euo pipefail
: "${PORT:?}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

./scripts/nested-seat.sh smoke --config-only

python3 sim/atspi.py --fixture sim/fixtures/atspi_tree.json
python3 sim/explore.py
python3 sim/plugin_ui.py
python3 sim/snarksentinel_click.py

python3 sim/replay.py --sequence sim/out/sequence.jsonl --app sim/fixture_app.json
python3 sim/replay.py --sequence sim/out/snarksentinel/sequence.jsonl --app sim/fixtures/snarksentinel/app.json

if python3 sim/snarksentinel_click.py --inject-crash; then
  echo "expected non-zero exit on crash injection" >&2
  exit 1
fi