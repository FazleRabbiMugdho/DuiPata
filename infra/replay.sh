#!/usr/bin/env bash
# Send an advanced scenario (or a variant) to the Collector with timestamps moved to "now".
#   infra/replay.sh I                      scenario I
#   infra/replay.sh --variant http2        a Part II variant
#   infra/replay.sh I --split              R7 fault: spans of one trace go to two Collector replicas
# The Collector must be up: make up (full profile). Idempotent: replaying the same data again is a no-op downstream
# (DuiPata dedupes by trace_id/span_id and by log content hash).
set -euo pipefail
cd "$(dirname "$0")/.."
ENDPOINT="${OTLP_HTTP_ENDPOINT:-http://localhost:4318}"
exec python hackathon-materials/tools/replay_otlp.py "$@" --shift-to-now --endpoint "$ENDPOINT"
