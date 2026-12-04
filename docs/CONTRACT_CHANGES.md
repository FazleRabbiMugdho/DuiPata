# Contract change requests (append-only, applied in Wave 2)

One line per request: `- [T<n>] <file> <what and why>`.
- [T4] backend/api/routers/track4.py `POST /scenarios/{id}/replay` returns `ReplayOut{run_id, incident_ids}` instead of `{run_id, status: queued}` so callers and the S10 UI can navigate directly to the created incident (or show the non-burning indicator link when `incident_ids` is empty).
