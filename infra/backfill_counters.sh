#!/usr/bin/env bash
# Backfill a scenario's 72 h counters into Prometheus so the long burn windows have data.
#   infra/backfill_counters.sh I
#   infra/backfill_counters.sh http2          (a variant)
# Writes data/<scenario>.om, builds TSDB blocks with promtool into data/tsdb-<scenario>, and prints the restart step.
# Idempotent: it rebuilds the same blocks; Prometheus dedupes identical samples.
set -euo pipefail
cd "$(dirname "$0")/.."
SCN="${1:?usage: infra/backfill_counters.sh <scenario|variant>}"
mkdir -p data
python hackathon-materials/tools/counters_to_openmetrics.py "$SCN" > "data/${SCN}.om"
rm -rf "data/tsdb-${SCN}" && mkdir -p "data/tsdb-${SCN}"
docker run --rm --user root -v "$PWD/data":/w --entrypoint promtool prom/prometheus:v2.54.1 \
  tsdb create-blocks-from openmetrics "/w/${SCN}.om" "/w/tsdb-${SCN}"
cat <<MSG
Blocks written to data/tsdb-${SCN}.
Restart step: copy them into the Prometheus data volume, then restart Prometheus:
  docker compose -f infra/docker-compose.yml cp data/tsdb-${SCN}/. prometheus:/prometheus
  docker compose -f infra/docker-compose.yml restart prometheus
MSG
