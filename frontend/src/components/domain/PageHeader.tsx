import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

/** Screen title. Pass a TwoVoice or Voice node for the headline; the eyebrow carries the screen id. */
export function PageHeader({ eyebrow, title, lead, actions, className, as: Tag = "h1" }: { as?: "h1" | "h2"; eyebrow?: string; title: ReactNode; lead?: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <header className={cn("mb-6 flex flex-wrap items-end justify-between gap-4", className)}>
      <div className="min-w-0">
        {eyebrow ? <p className="dp-caps mb-2 text-muted-2">{eyebrow}</p> : null}
        <Tag className="text-balance text-2xl font-semibold tracking-tight md:text-3xl">{title}</Tag>
        {lead ? <p className="mt-2 max-w-prose text-muted-foreground">{lead}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  )
}
