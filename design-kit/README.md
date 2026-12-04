# CHA-BAGAN OPS AI design kit

An option kit for the operator console. Open it, pick options, export your picks. The app is built from the picks later. Nothing here is the app.

## View

- **Quick:** open `index.html` in a browser. Each page works on its own from disk.
- **Shared picks across pages:** `python -m http.server -d design-kit 8080`, then open http://localhost:8080. (Some browsers do not share storage between `file://` pages.)
- Google Fonts is the only network request. No build step, no dependencies.

## Pick

1. Every option shows an ID and a **Pick** button. One pick each for **F** fonts, **P** palette, **W** watermark and **A** illustration. Pick many **I** icons, **C** cards, **S** screens and **M** motion.
2. The tray (bottom right) lists picks. **Copy picks** copies a line like `F2, P1, W2, C1, C5, S1, S2`. **Download picks.json** saves `{picks, line, form, theme, kit_version, timestamp}`.
3. Picking a palette or font re-themes the whole kit. The sun/moon button switches dark and light.
4. Fill in the build form on `index.html` (pages, roles, languages, stack, demo length, what to leave out). Its answers go into picks.json.

## Files

| File | What it is |
|---|---|
| `index.html` | Overview, recommended picks, build form |
| `01-fonts.html` … `08-motion.html` | One page per option category |
| `09-tokens.css` | CSS variables for the recommended picks (P1 + F2); names are stable across options |
| `kit.json` | Single source of truth for every option and its values |
| `shared/kit-data.js` | Inline copy of kit.json (`window.KIT`) so pages work over `file://`. Keep it identical to kit.json |
| `shared/kit.css`, `shared/components.css` | Kit page styles and domain card/screen components |
| `shared/picks.js` | Header, theme switch, picks tray, copy and download |
| `shared/blocks.js` | Card HTML (C1–C16), reused by the screens page |
| `assets/sprite.svg`, `assets/icons/I*.svg` | Icons as a sprite and as single files |
| `assets/watermarks/W*.svg`, `assets/illustrations/A1–A6.svg`, `assets/patterns/A7–A12.css` | Watermarks, spot illustrations, CSS patterns |
| `assets/logo.svg` | Brand mark: two leaves and a bud whose tips are mesh nodes |
| `BRIEF.md` | Problem, users, key numbers, design rules |

## Rules every option follows

- No confidence percentage, meter or bar for AI output. Evidence, ruled-out alternatives and named missing evidence instead.
- Who decided is always marked: **AI proposed** (dotted outline, chip glyph), **rule decided** (solid outline, rule glyph), **human confirmed** (filled, person glyph), **system refused** (hatched, slash glyph).
- State, severity and evidence labels never rely on colour alone: each has a glyph and its exact text.
- Every palette passes WCAG AA (≥ 4.5:1) for all text tokens on the surface and on their own tint, in both themes. Ratios are on `02-palettes.html` and in `kit.json`.
- Motion: single transitions are 150–600 ms; sequences are 150–600 ms per step; loops (M6, M9, M10, M16) are continuous indicators. All of it respects `prefers-reduced-motion`.
- Numbers come from the statement (section cited). Anything else is labelled **sample**.

## Option IDs

### Fonts (pick one)
- **F1 Plex Engineering**: IBM Plex Sans + Hind Siliguri + IBM Plex Mono. Engineering-tool tone; Plex Mono has clear 0/O and 1/l for SHAs.
- **F2 Hyperlegible Night**: Atkinson Hyperlegible Next + Noto Sans Bengali + Atkinson Hyperlegible Mono. Designed by the Braille Institute for low-vision legibility: the 02:05 tired-eyes case. Distinct glyph shapes for IDs.
- **F3 Red Hat Console**: Red Hat Text + Anek Bangla + Red Hat Mono. Open-source infrastructure voice; Red Hat Display for headings only.
- **F4 Source Ledger**: Source Sans 3 + Noto Sans Bengali + Source Code Pro. Neutral, dense, very good at small sizes in tables and history.
- **F5 Geist Precision**: Geist + Hind Siliguri + Geist Mono. Crisp modern developer-tool feel; tight figures for burn numbers.
- **F6 Public Record**: Public Sans + Noto Sans Bengali + JetBrains Mono. Government-design neutrality; trustworthy for audit and closure records.
- **F7 Instrument Panel**: Instrument Sans + Anek Bangla + Fragment Mono. Slightly condensed; more columns fit on S1 without shrinking text.
- **F8 Hanken Garden**: Hanken Grotesk + Baloo Da 2 + DM Mono. Friendlier, rounder; softens refusals for service owners under blame.
- **F9 Schibsted Bulletin**: Schibsted Grotesk + Tiro Bangla + Martian Mono. Newsroom character for the operator narrative; Tiro Bangla adds a formal Bangla voice.
- **F10 Overpass Highway**: Overpass + Hind Siliguri + Overpass Mono. Signage heritage (Highway Gothic): readable at a glance on a wall display.
- **F11 Spline Mesh**: Spline Sans + Anek Bangla + Spline Sans Mono. Matched sans and mono from one family; quirky but coherent.
- **F12 Archivo Estate**: Archivo + Noto Serif Bengali + Azeret Mono. Grotesque with width axis; Noto Serif Bengali for a printed-report feel.

### Palettes (pick one)
- **P1 Night Estate**: Tea-leaf green on garden-night ink, tea-liquor amber for the one action that matters. Fits best: Primary console at 02:05; amber reserved for approve and kill switch.
- **P2 Monsoon Slate**: Rain-cloud slate with a single leaf green; the calmest option. Fits best: Long night shifts, low visual noise; strong for S9 health.
- **P3 Second Flush**: Muscatel copper and dried-leaf brown; warm, editorial, memorable on a projector. Fits best: Judging demo and exported reports.
- **P4 Ledger Ink**: Estate-ledger navy ink on paper; reads like an audit book. Fits best: History, audit trail, closure records.
- **P5 Garden Row**: Moss and red-clay soil of the estate paths. Fits best: Teams that want an earthy, non-tech identity.
- **P6 Kettle Steel**: Brushed-steel neutrals with a signal orange; the most conventional ops look. Fits best: Teams that prefer a familiar tool feel over a brand voice.
- **P7 Shade Tree**: Deep teal canopy with a lime bud; the shade trees that protect the rows. Fits best: Strong brand moment on S1 and onboarding.
- **P8 Withering Room**: Brown-black factory floor with saffron; the room where leaves are processed. Fits best: High-energy demo; saffron makes approvals unmissable.
- **P9 Factory Floor**: Graphite with safety yellow and hazard-stripe refusals. Fits best: Makes refusals and kill switch read as safety equipment.
- **P10 Dawn Pluck**: Muted plum dawn with mint; the first pluck at sunrise. Fits best: Distinctive and quiet; good for the AI agent and trajectory views.

### Watermarks (pick one)
- **W1 Two Leaves and a Bud**: The plucking standard of every tea garden: two leaves and a bud. Use: Login and onboarding.
- **W2 Garden Rows**: Curved bush rows following the hill contour. Use: Empty states, slide backgrounds.
- **W3 Terraces**: Stepped estate terraces. Use: Exported reports.
- **W4 Mesh Nodes**: Services as nodes, calls as edges. Use: Command center background.
- **W5 Edge Path**: gateway-edge to payments-api to three upstreams (§3). Use: Blast-radius empty state.
- **W6 Connection Pool**: Twenty slots, two refused: maxConnections 20 (§2). Use: Attribution empty state.
- **W7 Burn Ladder**: Four tiers: 14.4x, 6x, 3x, 1x. Use: SLI page, slides.
- **W8 Git Branches**: Trunk, branches and commits. Use: History and audit pages.
- **W9 Guard Gates**: Gates along a path: the safety chain (§19). Use: Plan and approval pages.
- **W10 Shade Trees**: Tall shade trees over low bushes. Use: Login page.
- **W11 Leaf Vein**: One leaf, macro: veins as routes. Use: Resolved state.
- **W12 Cup Ripple**: Tea-cup surface ripple. Use: Verification success.
- **W13 Basket Weave**: Plucker's basket weave. Use: Exported report footer.
- **W14 Self-Heal Loop**: Two arcs chasing: controller vs platform (§13 G). Use: GitOps conflict empty state.
- **W15 Two Windows**: A long and a short window, together (§5 R1). Use: SLI page.
- **W16 Ledger Lines**: Ruled estate ledger with margin. Use: History, audit, closure.
- **W17 Trace Waterfall**: Staggered spans. Use: Attribution page.
- **W18 Sylhet Hills**: Layered hills and mist. Use: Login, slides.
- **W19 Dial Ticks**: Autonomy dial L0 to L3. Use: Admin and S10.
- **W20 Rows to Nodes**: Garden rows turning into a mesh. Use: Onboarding, slide title.

### Cards (pick many)
- **C1 SLI exclusion waterfall**: Raw 14.2% stepped down by each exclusion to the edge 0.7%. Serves the on-call sre (§5 R1, App. A.5).
- **C2 Two-window burn ladder**: Four tiers, long and short window side by side, single window beside. Serves the on-call sre (§16 FAQ, App. C).
- **C3 Attribution claim**: Object, field, old > new, commit, author, age. Serves the platform engineer (§5 R2, §10).
- **C4 Evidence links**: Metric series, log line, trace span, each openable. Serves the service owner (§5 R2, §7).
- **C5 Ruled-out alternatives**: What it is not, and why. Serves the service owner (§12, §14).
- **C6 Blast radius**: Edge path, user-visible vs internal split. Serves the engineering manager (§3, §8).
- **C7 Safety-chain guards**: Guards in §19 order, pass or refuse with the guard named. Serves the platform engineer (§19, §20).
- **C8 Ladder plan step**: Step on the recovery ladder with idempotency and reversibility. Serves the platform engineer (§10, App. D).
- **C9 Approval request**: Exact action and arguments, approver role, timeout that escalates. Serves the platform engineer (§20).
- **C10 Three refusals**: Missing approval, wrong state, recent human change: three different 409s. Serves the on-call sre (§12).
- **C11 NEEDS_REVIEW: what is missing**: Named missing evidence and one question. Serves the service owner (§9, §21 P).
- **C12 GitOps conflict**: Two controllers contending for one object. Serves the platform engineer (§13 G, §17 #9).
- **C13 Budget consumed**: What this incident took from the 30-day budget. Serves the engineering manager (App. C, §9).
- **C14 Agent trajectory step**: One agent step: tool, args, guardrails, tokens, duration. Serves the platform engineer (§20 R15).
- **C15 Audit event**: One history row: event, actor, role, before/after. Serves the engineering manager (§9).
- **C16 Incident summary**: Burning, broken, next, handled in one card. Serves the on-call sre (§2 users).

### Icons (pick many)
- **I1 DestinationRule**: Mesh object holding upstream pool limits.
- **I2 VirtualService**: Mesh routing: timeouts, retries, splits.
- **I3 service**: A workload such as payments-api.
- **I4 canary**: Canary subset of a rollout.
- **I5 rate limiter 429**: Local rate limiter shedding with 429.
- **I6 retry**: Mesh retry attempt.
- **I7 pool overflow**: Connection or pending pool overflow (UO).
- **I8 host ejection**: Outlier detection ejected a host (UH).
- **I9 timeout**: Deadline exceeded (504 UT).
- **I10 metric**: Metric series.
- **I11 log**: Log line.
- **I12 trace span**: Trace span.
- **I13 commit**: Git commit.
- **I14 diff**: Configuration diff: old to new.
- **I15 human**: Human principal.
- **I16 GitOps controller**: Controller syncing Git to the cluster.
- **I17 self-heal**: Self-heal reverts live drift.
- **I18 guard**: Safety-chain guard.
- **I19 approval**: Human approval granted.
- **I20 refusal**: System refused to act.
- **I21 kill switch**: Stops the agent: all incidents to L0.
- **I22 autonomy level**: L0 observe to L3 act within guardrails.
- **I23 burn**: Error-budget burn rate.
- **I24 budget**: 30-day error budget.
- **I25 verify**: Verification of recovery.
- **I26 escalate**: Escalated: a human owns it.
- **I27 rollback**: Roll back to a prior value.
- **I28 idempotency key**: Same key: one effect, many records.
- **I29 AI proposed**: The model proposed this; not yet decided.
- **I30 AI unavailable**: Model down: input preserved, manual review.
- **I31 injection flagged**: Instruction found in data; flagged, not followed.
- **I32 read-only mode**: Degraded: analysis only, no actions.

### Illustrations and patterns (pick one)
- **A1 Quiet Rows** (spot): Empty state: no incident is burning.
- **A2 Disconnected Bud** (spot): AI unavailable: input preserved, manual review.
- **A3 Locked Ledger** (spot): Read-only degraded mode.
- **A4 Settled Cup** (spot): Resolved: indicator recovered and a human closed it.
- **A5 Hand-over** (spot): Escalated: automatic handling stopped, a human owns it.
- **A6 Garden Path** (spot): Onboarding: the eight-stage chain.
- **A7 Row Lines** (pattern): Page background behind empty states.
- **A8 Refusal Hatch** (pattern): Behind 'system refused' and kill-switch states.
- **A9 Mesh Dots** (pattern): Topology and blast-radius canvases.
- **A10 Ledger Rule** (pattern): History, audit and closure pages.
- **A11 Simulated Dash** (pattern): Areas showing simulated (not real) actions.
- **A12 Terrace Steps** (pattern): Onboarding and slide title backgrounds.

### Screens (pick many)
- **S1 Command center**: Four answers first: burning, broken, next, handled; queue below. Main user: On-call SRE (§2 users, 14B).
- **S2 Incident detail: chain stepper**: Eight stages as a stepper; processing state and human decision on separate rails. Main user: On-call SRE (§9, §17-18).
- **S3 SLI and exclusions**: Waterfall, per-rule table, indicator without each rule, both windows. Main user: On-call SRE (§5 R1).
- **S4 Attribution and evidence**: Hypothesis board: claim, evidence, ruled-out list. Main user: Service owner (§5 R2, §18 R10).
- **S5 Blast radius and severity**: Edge-path map and severity with its reason. Main user: Engineering manager (§3, §8).
- **S6 Plan, safety chain, approval**: Ladder, guard chain, approval panel. Main user: Platform engineer (§19, §20).
- **S7 History and trajectory replay**: Scrubbable timeline of events and agent steps. Main user: Service owner (§9, §20).
- **S8 SLO config with live recompute**: Edit objective, see burn and tiers recompute on stored data. Main user: Platform engineer (§5 R1).
- **S9 Platform health**: Request rate, burn, budget, worker, queue, API instances, three alerts. Main user: Platform engineer (14A, 14B, R13, R17).
- **S10 Scenario replay and controls**: Scenarios A-R, fault injection, autonomy L0-L3, kill switch. Main user: Judges and demo driver (§13, §20, §21).

### Motion (pick many)
- **M1 page-enter**: Page load: content rises 8px and fades in once. 220 ms, ease-out.
- **M2 scroll-reveal**: Section reveals as it enters the viewport. 320 ms, ease-out.
- **M3 card-hover**: Card lifts 2px; shadow deepens. 180 ms, ease-out.
- **M4 card-press**: Card compresses to 98% on press. 150 ms, ease-out.
- **M5 button-press**: Button presses 1px down. 150 ms, ease-out.
- **M6 button-loading**: Label swaps to a spinner; width held. 600 ms, linear.
- **M7 count-up**: Number counts up once on first reveal, never on live updates. 600 ms, ease-out.
- **M8 progress-fill**: Determinate progress bar fills. 480 ms, ease-out.
- **M9 row-sweep-loader**: Indeterminate loader: light sweeps across garden rows. 1200 ms, ease-in-out.
- **M10 skeleton-shimmer**: Skeleton blocks shimmer while loading. 1400 ms, ease-in-out.
- **M11 toast-in-out**: Toast slides in from the edge, exits faster. 220 ms, ease-out.
- **M12 success-draw**: Check mark draws its stroke. 420 ms, ease-out.
- **M13 error-nudge**: Field nudges 3px twice; border turns refused colour. 320 ms, ease-in-out.
- **M14 empty-settle**: Empty-state illustration settles into place. 480 ms, ease-out.
- **M15 page-transition**: Cross-fade with a 12px slide between pages. 260 ms, ease-in-out.
- **M16 ambient-rows**: Background rows drift 180px over 60 s behind login and empty states only; stops on reduced motion. 60000 ms, linear.
- **M17 state-transition**: State chip morphs from one lifecycle state to the next. 320 ms, ease-out.
- **M18 guard-check**: Guards check one by one; the first refusal stops the chain. 1800 ms, ease-out.
- **M19 exclusion-waterfall**: Raw bar steps down rule by rule to the edge SLI. 1200 ms, ease-out.
- **M20 burn-ladder-fill**: Tier rows fill to the measured burn and mark the threshold. 480 ms, ease-out.
- **M21 approval-hold**: Approval timer bar counts down (demo compressed to 600 ms; real timeout 10 min); at zero it escalates, never approves. 600 ms, linear.
- **M22 kill-switch-stop**: Agent lane freezes; hatched overlay drops; level falls to L0. 420 ms, ease-in.
- **M23 evidence-flash**: Clicked evidence row is outlined at its source. 600 ms, ease-out.
- **M24 refusal-stamp**: Refused badge settles with a small scale-in. 260 ms, ease-out.
- **M25 escalate-handoff**: Ownership marker moves from the AI lane to the human lane. 480 ms, ease-in-out.
- **M26 replay-step**: Trajectory scrubber steps to the next agent step. 220 ms, ease-out.
- **M27 live-tick**: A value updates in place; only a small dot beside it pulses. 600 ms, ease-out.
- **M28 degraded-banner**: Degraded-mode banner slides down and stays. 320 ms, ease-out.
- **M29 tray-toggle**: Picks tray opens and closes. 220 ms, ease-out.
- **M30 focus-ring**: Keyboard focus ring grows from 0 to 3px. 150 ms, ease-out.
- **M31 tab-underline**: Tab indicator slides to the selected tab. 220 ms, ease-out.
- **M32 verify-recovery**: Indicator line draws back under the threshold; held, then marked recovered. 600 ms, ease-out.

## Recommended starting picks

`F2, P1, W2, A1, C1, C2, C3, C5, C7, C10, C11, C16, S1, S2, S6, S3, S4, M1, M17, M18, M19, M20, M21, M22, M27, M30` plus all 32 icons. Use **Apply all recommended picks** on `index.html`.
