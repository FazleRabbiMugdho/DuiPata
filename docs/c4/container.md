# C4 container — DuiPata

```mermaid
C4Container
  title DuiPata containers

  Person(operator, "Operator", "One of the four seeded roles")

  Container_Boundary(edge, "Edge") {
    Container(web, "web", "Next.js 15", "S1/S2/S10 UI, tokens-only design system, 2 s polling")
    Container(lb, "lb", "nginx", "Round-robin to api1 and api2; survives one API death")
  }

  Container_Boundary(app, "DuiPata application") {
    Container(api1, "api1", "FastAPI", "Driving adapter: REST, role gates, idempotency")
    Container(api2, "api2", "FastAPI", "Second instance for HA demonstration")
    Container(worker, "worker", "Python", "Outbox consumer: runs the 8-stage pipeline, leases, retries")
    Container(core, "core", "Python package", "Pure domain: lifecycle, pipeline, ports, guardrails, projections")
  }

  Container_Boundary(data, "State") {
    ContainerDb(postgres, "postgres", "PostgreSQL 16", "Events, outbox, idempotency, projections, config snapshots")
  }

  Container_Boundary(observability, "Observability") {
    Container(collector, "otel-collector", "OTel Collector", "OTLP ingest and fan-out")
    Container(prometheus, "prometheus", "Prometheus", "Metrics and rules")
    Container(loki, "loki", "Loki", "Logs")
    Container(tempo, "tempo", "Tempo", "Traces")
    Container(grafana, "grafana", "Grafana", "Dashboards for the evidence links")
  }

  System_Ext(llm, "ollama", "qwen3:8b on the host")
  System_Ext(git, "Git/GitOps", "Repositories and controllers")

  Rel(operator, web, "Uses", "HTTPS")
  Rel(web, lb, "Calls /api", "HTTPS")
  Rel(lb, api1, "Proxies", "HTTP")
  Rel(lb, api2, "Proxies", "HTTP")
  Rel(api1, postgres, "Reads/writes", "SQL")
  Rel(api2, postgres, "Reads/writes", "SQL")
  Rel(worker, postgres, "Claims outbox, appends events", "SQL")
  Rel(worker, core, "Runs the pipeline", "in-process")
  Rel(api1, core, "Calls the domain", "in-process")
  Rel(core, collector, "Sends spans/metrics", "OTLP")
  Rel(collector, prometheus, "Remote write", "HTTP")
  Rel(collector, loki, "Logs", "HTTP")
  Rel(collector, tempo, "Traces", "HTTP")
  Rel(worker, prometheus, "Queries", "HTTP")
  Rel(worker, loki, "Queries", "HTTP")
  Rel(worker, tempo, "Queries", "HTTP")
  Rel(worker, llm, "Proposes", "HTTP")
  Rel(worker, git, "Revert PR", "Git/HTTPS")
  Rel(grafana, prometheus, "Reads", "HTTP")
  Rel(grafana, loki, "Reads", "HTTP")
  Rel(grafana, tempo, "Reads", "HTTP")
```

The fixture adapters replace Prometheus/Loki/Tempo/Git/LLM in tests and the default demo; the container
names match `infra/docker-compose.yml`.
