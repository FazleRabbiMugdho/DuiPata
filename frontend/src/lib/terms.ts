/** One plain-English line per domain term. The term itself stays exact everywhere it appears. */
export const TERMS = {
  sli: { term: "SLI", meaning: "Service level indicator: the share of real user requests that succeeded." },
  slo: { term: "SLO", meaning: "Service level objective: the success target, for example 99.9% over 30 days." },
  "burn-rate": { term: "burn rate", meaning: "How many times faster than allowed the error budget is being spent. 1× spends it exactly on schedule." },
  "error-budget": { term: "error budget", meaning: "The failures an SLO allows in its window. 99.9% over 30 days at this traffic is 259,200 failures." },
  "burn-ladder": { term: "burn ladder", meaning: "Four paired windows. An alert fires only when both the long and the short window are burning." },
  canary: { term: "canary", meaning: "A new version serving a small share of traffic. Its failures are not the same as what users see." },
  destinationrule: { term: "DestinationRule", meaning: "An Istio object that sets how traffic to one service behaves: pool sizes, timeouts, retries." },
  "self-heal": { term: "self-heal", meaning: "A GitOps controller that puts a manual change back to what Git says, usually within seconds." },
  "blast-radius": { term: "blast radius", meaning: "Which services, routes and merchants an incident or an action touches." },
  "idempotency-key": { term: "idempotency key", meaning: "A token that makes a repeated request safe: the second call returns the first result and changes nothing." },
  autonomy: { term: "autonomy level", meaning: "How much the agent may do alone. L0 observe, L1 suggest, L2 act with approval, L3 act within guardrails." },
  "hypothesis-court": { term: "Hypothesis Court", meaning: "A model proposes causes; code checks each cause's predicted signals against the evidence and rules." },
  attribution: { term: "attribution", meaning: "Naming the exact object, field and change that caused the incident, with the evidence for it." },
  "kill-switch": { term: "kill switch", meaning: "One button that drops every incident to L0: the agent can read and explain, and cannot change anything." },
} as const

export type TermId = keyof typeof TERMS
