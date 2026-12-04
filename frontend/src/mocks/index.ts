/** Typed access to the mock payloads written by `python -m cli export-mocks`. Shapes come from the generated OpenAPI types. */
import type { components } from "@/lib/api/schema"
import adapters from "./adapters.json"
import attribution from "./attribution_a.json"
import court from "./court_board_a.json"
import errors from "./errors.json"
import evidence from "./evidence_set_a.json"
import health from "./health.json"
import incident from "./incident_a.json"
import incidentDetail from "./incident_detail_a.json"
import plan from "./plan_a.json"
import scenarios from "./scenarios.json"
import sliClean from "./sli_a_corrected_clean.json"
import sliSustained from "./sli_a_corrected_sustained.json"
import sliB from "./sli_b_corrected.json"
import trajectory from "./trajectory_a.json"
import worker from "./worker.json"

type S = components["schemas"]
const as = <T,>(x: unknown) => x as T

export const mocks = {
  incident: as<S["Incident"]>(incident),
  incidentDetail: as<S["IncidentDetail"]>(incidentDetail),
  sliSustained: as<S["SliResult"]>(sliSustained),
  sliClean: as<S["SliResult"]>(sliClean),
  sliB: as<S["SliResult"]>(sliB),
  /** EvidenceSet is not on any v1 route, so it has no generated type. Track 1 (correlate) adds it when GET /evidence lands. */
  evidence: as<Record<string, unknown>>(evidence),
  court: as<S["CourtEntry"][]>(court),
  attribution: as<S["Attribution"]>(attribution),
  plan: as<S["Plan"]>(plan),
  trajectory: as<S["TrajectoryStep"][]>(trajectory),
  health: as<S["HealthSnapshot"]>(health),
  worker: as<S["WorkerStatus"]>(worker),
  adapters: as<S["AdapterMatrix"]>(adapters),
  scenarios: as<S["ScenarioInfo"][]>(scenarios),
  errors: as<Record<string, S["ErrorBody"]>>(errors),
}
