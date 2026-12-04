import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

/** Screen title. Pass a TwoVoice or Voice node for the headline; the eyebrow carries the screen id. */
export function PageHeader({ eyebrow, title, lead, actions, className, as: Tag = "h1" }: { as?: "h1" | "h2"; eyebrow?: string; title: ReactNode; lead?: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <header className={cn("mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-line pb-5", className)}>
      <div className="min-w-0 flex-1">
        {eyebrow ? (
          <p className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-0.5 font-mono text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase shadow-[var(--shadow-1)]">
            {eyebrow}
          </p>
        ) : null}
        <Tag className="text-balance text-[24px] font-bold leading-[1.16] tracking-[-0.026em] sm:text-[28px] md:text-[32px]">{title}</Tag>
        {lead ? <p className="mt-2 max-w-[66ch] text-[15px] leading-[1.58] text-muted-foreground">{lead}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  )
}
