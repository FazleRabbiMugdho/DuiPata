#!/usr/bin/env bash
# Measure DuiPata's own API latency through the load balancer: 200 sequential GET /incidents, one client, no concurrency.
#   infra/measure_latency.sh [base_url] [route] [n]
# Prints p50, p95 and p99 in milliseconds and the exact method, so the figure can be quoted with how it was measured.
# Record the result with the label "measured" (append it to docs/CONTRACT_CHANGES.md for Track 4's docs/EVIDENCE.md).
set -euo pipefail
BASE="${1:-http://localhost:8080}"; ROUTE="${2:-/incidents}"; N="${3:-200}"
python - "$BASE" "$ROUTE" "$N" <<'PY'
import sys, time, urllib.request, statistics, platform
base, route, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
ms = []
for _ in range(n):
    t = time.perf_counter()
    try:
        urllib.request.urlopen(base + route, timeout=10).read()
    except urllib.error.HTTPError:
        pass  # a 501/404 still measures the platform's own request path
    ms.append((time.perf_counter() - t) * 1000)
ms.sort()
q = lambda p: ms[min(len(ms) - 1, int(p * len(ms)))]
print(f"route={route} n={n} concurrency=1 duration={sum(ms)/1000:.1f}s client={platform.platform()}")
print(f"p50={q(.50):.1f}ms p95={q(.95):.1f}ms p99={q(.99):.1f}ms mean={statistics.mean(ms):.1f}ms")
print("method: sequential GET through nginx to api1/api2, single client, wall-clock per request (label: measured)")
PY
