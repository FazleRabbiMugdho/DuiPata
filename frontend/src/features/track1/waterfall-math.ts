import type { SliResult } from "./hooks"

export type WaterfallStep = {
  id: string
  label: string
  removed: number
  explanation: string
  /** error rate after this step */
  rate: number
  /** the SLI (success ratio) if this one rule were off; null when the rule is disabled */
  without: number | null
  disabled: boolean
}

/**
 * Rebuild the raw dashboard number from a SliResult. Each sli_without[rule] is the SLI with only that rule off, so
 * the errors that rule removed are (1 - without) * (kept + removed) - kept errors. Cumulative steps follow config order.
 */
export function waterfall(s: SliResult): { raw: { total: number; errors: number; rate: number }; steps: WaterfallStep[] } {
  const keptTotal = s.total
  const keptErr = s.budget.consumed
  const rows = s.exclusions.map((x) => {
    const w = s.sli_without[x.rule_id]
    const removedErr = w === undefined ? 0 : Math.max(0, Math.round((1 - w) * (keptTotal + x.removed) - keptErr))
    return { x, removedErr, without: w ?? null }
  })
  const rawTotal = keptTotal + rows.reduce((a, r) => a + r.x.removed, 0)
  const rawErr = keptErr + rows.reduce((a, r) => a + r.removedErr, 0)
  let t = rawTotal
  let e = rawErr
  const steps = rows.map((r) => {
    t -= r.x.removed
    e -= r.removedErr
    return { id: r.x.rule_id, label: r.x.rule_id, removed: r.x.removed, explanation: r.x.explanation, rate: t ? e / t : 0, without: r.without, disabled: r.without === null }
  })
  return { raw: { total: rawTotal, errors: rawErr, rate: rawTotal ? rawErr / rawTotal : 0 }, steps }
}
