import type { ReactNode } from "react"
import { DegradedSlot } from "@/components/domain/DegradedBanner"
import { SideNav } from "@/components/domain/SideNav"
import { TopBar } from "@/components/domain/TopBar"
import { Wordmark } from "@/components/domain/Voice"

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <a href="#main" className="skip-link">Skip to the content</a>
      <div className="flex min-h-dvh">
        <SideNav />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          <DegradedSlot />
          <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 outline-none md:px-8 md:py-8">{children}</main>
          <footer
            className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-4 py-4 text-xs text-muted-2 md:px-8"
            style={{ paddingBottom: "max(1rem, env(safe-area-inset-bottom))" }}
          >
            <Wordmark className="text-sm" />
            <span>Built for the CHA-BAGAN OPS AI challenge</span>
            <span className="ml-auto font-mono">times in BST (UTC+6)</span>
          </footer>
        </div>
      </div>
    </>
  )
}
