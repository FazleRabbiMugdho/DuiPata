# Brief: CHA-BAGAN OPS AI console

## Problem and concept

- **Problem:** a dashboard showed 14.2% errors on the healthy caller. The broken thing was one field in one DestinationRule, and the engineer lost 22 minutes restarting the wrong service (§1, §2).
- **Judges score:** Functionality, Implementation Quality, AI Integration, Innovation, in a 3-minute demo plus 2 minutes of Q&A (§1, §15). Cheapest visible wins are the live dashboard and evidence labels (14B, 14D).
- **Key numbers:**
  - **14.2% vs 0.7%:** the dashboard rate vs what users see once the canary is excluded (App. A.5).
  - **142×:** burn rate at 14.2% against 99.9%; tier 1 pages at 14.4× (App. C, §16).
  - **1.64%:** share of the 30-day budget spent in 5 minutes (App. C).
- **Concept:** *the sardar runs the rows, the owner decides.* Every screen shows what the machine proposed, what a rule decided, and what a human confirmed or the system refused.

## Users, stakeholder, rules

| Who | Goal | Worry | Language | Tech comfort |
|---|---|---|---|---|
| **On-call SRE (main user)** | Burning, broken, next, handled on one screen | Paging on noise | SLO terms | High, tired |
| Platform engineer | Exact object, field, value; no GitOps fight | Flapping fix | Mesh/GitOps | High |
| Service owner | Evidence to accept or reject blame | Wrongly blamed | Own service | Medium |
| Engineering manager | Budget left, who spent it | Release freeze | Budget, severity | Medium |
| **Judges (main stakeholder)** | See the chain and genuine refusals | AI slop | Rubric | High |

Rules:
1. Dark first; answer the four questions first (§2).
2. Show exclusions and both burn windows (§5 R1).
3. Cause = object, field, old→new, commit, evidence (§5 R2).
4. No confidence numbers (§20).
5. Who-decided marked distinctly; refusals first-class (§12, §19).
6. Times in BST; English, Bangla optional (§1, §3).
7. Assumption: desktop first, works at 360 px.
