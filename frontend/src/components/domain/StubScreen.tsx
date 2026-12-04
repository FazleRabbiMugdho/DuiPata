import type { ReactNode } from "react"
import { EmptyState } from "./EmptyState"
import { Ground, type GroundName } from "./Ground"
import { PageHeader } from "./PageHeader"
import { SampleTag } from "./SampleTag"

/**
 * What a track's screen renders in Wave 0: the designed empty state, the owning track, and the shape of the real data
 * (from the typed mocks). The owning track replaces the component, not this contract.
 */
export function StubScreen({ screen, route, track, title, ground, shape, embedded = false, children }: {
  screen: string
  route: string
  track: 1 | 2 | 3 | 4
  title: ReactNode
  ground: GroundName
  shape?: unknown
  /** Rendered inside another screen (a tab): no ground, an h2 instead of an h1. */
  embedded?: boolean
  children?: ReactNode
}) {
  return (
    <div className="m1-enter">
      {embedded ? null : <Ground name={ground} />}
      <PageHeader as={embedded ? "h2" : "h1"} eyebrow={`${screen} · ${route}`} title={title} lead={`This screen is built by Track ${track}. The frame, tokens and domain components below are already in place.`} />
      <EmptyState title={`${screen} is next`} next={`Track ${track} fills this screen. Until then, the data contract is fixed: here is its shape.`}>
        {children}
      </EmptyState>
      {shape !== undefined ? (
        <details className="mt-6 rounded-md border border-line bg-surface">
          <summary className="flex min-h-11 cursor-pointer items-center gap-3 px-4 text-sm font-medium">Data shape <SampleTag /></summary>
          <pre className="max-h-96 overflow-auto border-t border-line bg-inset p-4 text-xs">{JSON.stringify(shape, null, 2)}</pre>
        </details>
      ) : null}
    </div>
  )
}
