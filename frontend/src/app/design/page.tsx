import type { Metadata } from "next"
import { notFound } from "next/navigation"
import { DesignSections } from "./DesignSections"

export const metadata: Metadata = { title: "Design QA", robots: { index: false } }

/** Development only: every domain component, both themes, side by side. Hidden in production unless NEXT_PUBLIC_DESIGN=1. */
export default function DesignPage() {
  if (process.env.NODE_ENV === "production" && process.env.NEXT_PUBLIC_DESIGN !== "1") notFound()
  return (
    <main id="main" className="mx-auto max-w-[1600px] px-3 py-6 sm:px-6">
      <h1 className="mb-1 text-2xl font-semibold">Design QA</h1>
      <p className="mb-6 max-w-prose text-sm text-muted-foreground">Every domain component on the P1 palette and the F6 fonts, dark and light together. Check at 360 px and 1440 px. All numbers on this page are samples.</p>
      <div className="grid gap-6 xl:grid-cols-2">
        {(["dark", "light"] as const).map((t) => (
          <section key={t} data-theme={t} data-testid={`frame-${t}`} aria-label={`${t} theme`} className="relative isolate min-w-0 overflow-hidden rounded-xl border border-line bg-background p-4 text-foreground sm:p-6">
            <h2 className="dp-caps mb-4 text-muted-2">{t} theme</h2>
            <DesignSections theme={t} />
          </section>
        ))}
      </div>
    </main>
  )
}
