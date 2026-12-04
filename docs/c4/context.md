# C4 context — DuiPata

```mermaid
C4Context
  title DuiPata system context

  Person(sre, "On-call SRE", "Sees what is burning and what to do next; closes incidents")
  Person(platform, "Platform engineer", "Approves plans, edits SLOs, swaps adapters, injects demo faults")
  Person(owner, "Service owner", "Confirms or corrects attribution for their service")
  Person(manager, "Engineering manager", "Reads error-budget burn and which incidents consumed it")

  System(duipata, "DuiPata", "Bounded AI incident commander: detects, attributes, plans, guards, executes, verifies, learns")

  System_Ext(git, "Git + GitOps", "Repositories and Argo CD / Flux controllers; the only remediation write path")
  System_Ext(telemetry, "Telemetry backends", "Prometheus, Loki, Tempo, OTel Collector")
  System_Ext(llm, "LLM", "Ollama qwen3:8b (or Groq) for proposals only")

  Rel(sre, duipata, "Uses S1/S2", "HTTPS")
  Rel(platform, duipata, "Uses adapters, SLO, plans", "HTTPS")
  Rel(owner, duipata, "Confirms attribution", "HTTPS")
  Rel(manager, duipata, "Reads budgets", "HTTPS")
  Rel(duipata, telemetry, "Queries metrics, logs, traces", "HTTP/OTLP")
  Rel(duipata, llm, "Proposes plans and explanations", "HTTP")
  Rel(duipata, git, "Opens revert PRs, reads change history", "Git/HTTPS")
  Rel(git, telemetry, "Controllers report sync events", "Webhook/metrics")
```

People are the four seeded roles; no real authentication is used in the demo.
