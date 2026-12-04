# DuiPata Design Kit Decisions

This file records which picks from `design-kit/kit.json` shipped in `frontend/src/`, and where the implementation intentionally deviated from `kit.json`'s `recommended` defaults.

## Shipped Kit Picks

| Category | `kit.json` Recommended | Shipped in `frontend/src/` | Where Used |
| --- | --- | --- | --- |
| **Font pairing (`F`)** | `F2` (Hyperlegible Night) | **`F6` (Public Record)** — `Public Sans` + `Noto Sans Bengali` + `JetBrains Mono` | `frontend/src/styles/tokens.css`, `frontend/src/app/layout.tsx` |
| **Palette (`P`)** | `P1` (Night Estate) | **`P1` (Night Estate)** — dark/light semantic tokens + `--dp-*` alias layer | `frontend/src/styles/tokens.css` |
| **Watermark (`W`)** | `W2` (Garden Rows) | **`W2` (Garden Rows)** at `0.055` (< 6% ink) | `frontend/src/components/domain/Watermark.tsx`, `EmptyState.tsx` |
| **Empty state (`A`)** | `A1` (Quiet Rows) | **`A1` (Quiet Rows)** over `W2` | `frontend/src/components/domain/EmptyState.tsx`, `CommandCenter.tsx`, 404 |
| **Cards (`C`)** | `C1, C2, C3, C5, C7, C10, C11, C16` | **`C1, C2, C3, C5, C7, C10, C16`** + **`C13`** (Budget consumed) | `CommandCenter.tsx` (`C16` four-answer cards, `C13` budget), `IncidentShell.tsx`, `AdapterSwap.tsx` |
| **Screens (`S`)** | `S1, S2, S6, S3, S4` | **`S1, S2, S6, S3, S4`** + **`S10`** (Scenario Runner) + **Adapter Swap** | `frontend/src/features/track4/{CommandCenter,IncidentShell,ScenarioRunner,AdapterSwap}.tsx` |
| **Motion (`M`)** | `M1, M17, M18, M19, M20, M21, M22, M27, M30` | **`M1, M17, M18, M19, M20, M21, M22, M27, M30`** + **`M28, M31`** | `frontend/src/styles/motion.css`, `StateChip.tsx`, `DegradedBanner.tsx`, `IncidentShell.tsx` |

## Deviations & Additions (and Why)

1. **`F6` (Public Record) instead of `F2` (Hyperlegible Night):** `Public Sans` provides neutral, government-record clarity for audit/closure screens, paired with `JetBrains Mono` for commit SHAs, record IDs, and numeric tables (`tabular-nums`).
2. **`C13` (Budget consumed) added to S1:** Added alongside the `C16` four-answer cards and sortable queue on `CommandCenter.tsx` so engineering managers can see 30-day error-budget consumption per service without navigating away.
3. **`S10` (Scenario Runner) & Adapter Swap:** Shipped as full Track 4 screens (`ScenarioRunner.tsx`, `AdapterSwap.tsx`) to support Part I/II replay (`A–R` + variants), reseed-and-rename comparison, `?demo=1` judge rail + fault injection, and live config-only port swapping.
4. **`M28` (degraded-banner) & `M31` (tab-underline):** Added from the kit's motion catalogue for `DegradedBanner.tsx` (single slide-in, `role="alert"` / `role="status"`) and `IncidentShell.tsx` keyboard-navigable tabs.
5. **Beyond-kit honesty & provenance primitives:**
   - `SampleTag` (`src/components/domain/SampleTag.tsx`): Explicitly marks mock fallback data whenever a backend endpoint is not yet live.
   - `EvidenceLabel` (`src/components/domain/EvidenceLabel.tsx`): Enforces 14D labels (`implemented | simulated | measured | proposed`), rendering `simulated` surfaces on `pattern-A11`.
   - `DecisionSourceTag` (`src/components/domain/DecisionSourceTag.tsx`): Marks every decision as `AI proposed`, `rule decided`, `human confirmed`, or `system refused`.
