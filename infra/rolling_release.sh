#!/usr/bin/env bash
# Zero-downtime rolling update for HA API replicas + outbox worker (§2.8, Track 3 Prompt 4).
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-infra/docker-compose.yml}"

wait_ready() {
  local port="$1"
  local name="$2"
  echo "Waiting for ${name} on http://localhost:${port}/ready ..."
  for _ in $(seq 1 40); do
    if curl -fsS "http://localhost:${port}/ready" >/dev/null 2>&1; then
      echo "${name} is READY"
      return 0
    fi
    sleep 1
  done
  echo "${name} failed to become ready in time" >&2
  return 1
}

echo "[1/3] Rolling api1 (api2 stays up serving traffic via nginx lb)..."
docker compose -f "${COMPOSE_FILE}" --profile core up -d --no-deps --build api1
wait_ready 8001 api1

echo "[2/3] Rolling api2 (api1 serves traffic via nginx lb)..."
docker compose -f "${COMPOSE_FILE}" --profile core up -d --no-deps --build api2
wait_ready 8002 api2

echo "[3/3] Rolling worker (graceful SIGTERM finishes in-flight lease; unclaimed leases reclaim <= 30s)..."
docker compose -f "${COMPOSE_FILE}" --profile core up -d --no-deps --build worker

echo "Rolling release complete. Verify LB healthz:"
curl -fsS http://localhost:8080/healthz
echo ""
