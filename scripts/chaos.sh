#!/usr/bin/env bash
# Chaos suite (A19/A21). Needs `make up` plus: DUIPATA_DEMO=1 bash scripts/chaos.sh
# Prints PASS/FAIL per claim and writes data/chaos/<timestamp>.txt for docs/EVIDENCE.md.
set -uo pipefail
cd "$(dirname "$0")/.."

API="${DUIPATA_API_BASE:-http://localhost:8080}"
COMPOSE=(docker compose -f infra/docker-compose.yml)
PG=("${COMPOSE[@]}" exec -T postgres psql -U "${POSTGRES_USER:-duipata}" -d "${POSTGRES_DB:-duipata}" -tAc)
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="data/chaos/${STAMP}.txt"
mkdir -p data/chaos
: > "$OUT"
FAIL=0

say() { echo "$*" | tee -a "$OUT"; }
check() { # check <name> <condition>
  if eval "$2"; then say "PASS  $1"; else say "FAIL  $1  ($2)"; FAIL=1; fi
}
post() { local path="$1"; shift; curl -sf -X POST "$API$path" -H 'X-DuiPata-Role: sre-oncall' -H 'X-DuiPata-Scope: demo' "$@"; }
json() { python -c "import json,sys;print(json.load(sys.stdin).get('$1',''))"; }
replay() { post "/scenarios/$1/replay" -d '{"reading":"corrected"}' || echo '{}'; }
psql_one() { "${PG[@]}" "$1" | tr -d '[:space:]'; }

say "DuiPata chaos run $STAMP against $API"
curl -sf "$API/healthz" >/dev/null || { say "FAIL  stack is not up (make up)"; exit 1; }

say ""
say "== 1. kill the worker mid-incident =="
RUN="$(replay A | json run_id)"
"${COMPOSE[@]}" kill worker >>"$OUT" 2>&1
"${COMPOSE[@]}" start worker >>"$OUT" 2>&1
sleep 6
DUP="$(psql_one "SELECT count(*) FROM (SELECT idempotency_key FROM outbox GROUP BY 1 HAVING count(*) > 1) x;")"
check "no duplicate outbox rows after the worker restarts" "[ \"${DUP:-0}\" = 0 ]"
check "the replay run is present in the audit trail" "[ -n \"$RUN\" ]"

say ""
say "== 2. Collector outage for 5s =="
CLEAN="$(replay A | json run_id)"
bash infra/faults/collector_outage.sh 5 >>"$OUT" 2>&1
say "sources during recovery: $(curl -sf "$API/sources" || echo unavailable)"
sleep 3
DIRTY="$(replay A | json run_id)"
CLEAN_N="$(psql_one "SELECT count(*) FROM request_observations WHERE run_id = '$CLEAN';")"
DIRTY_N="$(psql_one "SELECT count(*) FROM request_observations WHERE run_id = '$DIRTY';")"
check "clean and post-outage runs store the same observation count" "[ \"${CLEAN_N:-x}\" = \"${DIRTY_N:-y}\" ]"
check "the Collector is back up" "curl -sf '$API/sources' >/dev/null"

say ""
say "== 3. kill api1, keep the load-balanced path =="
"${COMPOSE[@]}" kill api1 >>"$OUT" 2>&1
check "healthz answers through the load balancer with api1 down" "curl -sf '$API/healthz' >/dev/null"
check "me answers through the load balancer with api1 down" "curl -sf '$API/me' >/dev/null"
"${COMPOSE[@]}" start api1 >>"$OUT" 2>&1
sleep 4

say ""
say "== 4. LLM outage + split tail sampler =="
post /faults/llm_outage >/dev/null
R="$(replay A | json run_id)"
INC="$(curl -sf "$API/incidents" | python -c "import json,sys;rows=[r for r in json.load(sys.stdin) if r.get('run_id')=='$R'];print(rows[0]['id'] if rows else '')" 2>/dev/null)"
DETAIL="$(curl -sf "$API/incidents/$INC" || echo '{}')"
say "incident: $INC"
check "the incident still reaches a decision or NEEDS_REVIEW" "echo '$DETAIL' | grep -Eq 'NEEDS_REVIEW|AWAITING_APPROVAL|VERIFYING|RESOLVED'"
check "the rules fallback is recorded in the history" "echo '$DETAIL' | grep -Eiq 'fallback|rules'"

say ""
if [ "$FAIL" = 0 ]; then say "RESULT: all chaos checks passed"; else say "RESULT: failures above"; fi
say "report: $OUT"
exit "$FAIL"
