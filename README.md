# DuiPata — CHA-BAGAN OPS AI

Repository for **AI Builders Hackathon 2026 (Powered By Phitron)** — Grand Finale Challenge: **CHA-BAGAN OPS AI**.

## Repository Structure

- [`hackathon-materials/`](hackathon-materials/) — Complete official challenge materials imported from [`LotifurShabbir/pset_final`](https://github.com/LotifurShabbir/pset_final):
  - [`statement/`](hackathon-materials/statement/) — Official problem statement (`.pdf` and `.docx`)
  - [`ORGANIZER_EMAIL.md`](hackathon-materials/ORGANIZER_EMAIL.md) — Key details from the organizer's kickoff email (submission form, 24h deadline, support contact)
  - [`docs/`](hackathon-materials/docs/) — [`API.md`](hackathon-materials/docs/API.md), [`FIXTURE_FORMAT.md`](hackathon-materials/docs/FIXTURE_FORMAT.md), [`SUBMISSION.md`](hackathon-materials/docs/SUBMISSION.md)
  - [`fixtures/`](hackathon-materials/fixtures/) — Scenarios A–H, corrected fixtures, advanced scenarios I–Q, variants, and Scenario R (`llm-faults.json`)
  - [`starter/`](hackathon-materials/starter/) — Fixture loader, workflow shape demo, and example configs (`slo.example.yaml`, `agent.example.yaml`)
  - [`stack/`](hackathon-materials/stack/) — Local observability stack (OTel Collector, Prometheus, Loki, Tempo, Grafana), fault scripts, and nginx LB template
  - [`tools/`](hackathon-materials/tools/) — `make_fixtures.py`, `check_fixtures.py`, `replay_otlp.py`, `counters_to_openmetrics.py`
  - [`tests/`](hackathon-materials/tests/) — Acceptance test cases and `check_cases.py`
  - [`diagrams/`](hackathon-materials/diagrams/) — Excalidraw sources and rendered PNG figures
  - [`examples/api/`](hackathon-materials/examples/api/) — Worked API request body examples
  - [`.github/`](hackathon-materials/.github/) & [`.env.example`](hackathon-materials/.env.example) — Reference CI workflow and environment template

## Quick Verification

```bash
cd hackathon-materials
python tools/check_fixtures.py
python tests/check_cases.py
python starter/load_fixture.py A
```
