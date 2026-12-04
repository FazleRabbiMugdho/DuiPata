# Contract change requests (append-only, applied in Wave 2)

One line per request: `- [T<n>] <file> <what and why>`.
- [T2] config/agent.yaml add guardrails.injection_patterns (currently read from config/mechanisms.yaml with fallback defaults)
- [T2] frontend/openapi.json + src/lib/api/schema.d.ts regenerate OpenAPI and types to include Track 2 detail routes (/attribution/detail, /blast-radius/detail, /learning/summary)
- [T2] backend/api/main.py add https://dui-pata.vercel.app to CORS allow_origins for deployed Vercel frontend
