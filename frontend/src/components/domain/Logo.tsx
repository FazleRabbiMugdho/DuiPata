import { KitIcon } from "./KitIcon"
import { Wordmark } from "./Voice"
import { cn } from "@/lib/utils"

const MARK_SZ = { sm: 20, md: 24, lg: 32 } as const
const WORD_SZ = { sm: "text-base", md: "text-[19px] font-bold tracking-[-0.025em]", lg: "text-2xl font-bold tracking-[-0.025em]" } as const

/** Two leaves and a bud: the leaves are the machine (green), the bud is the human (amber). */
export function Logo({ className, showWord = true, showSubtitle = false, size = "md" }: { className?: string; showWord?: boolean; showSubtitle?: boolean; size?: "sm" | "md" | "lg" }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <span
        className="inline-flex shrink-0 items-center justify-center rounded-md border border-line bg-surface-2 p-1 text-brand shadow-[var(--shadow-1)]"
        style={{ ["--dp-bud" as string]: "var(--accent)" }}
      >
        <KitIcon name="dp-mark" size={MARK_SZ[size]} />
      </span>
      {showWord ? (
        <span className="flex min-w-0 flex-col leading-none">
          <Wordmark className={WORD_SZ[size]} />
          {showSubtitle ? (
            <span lang="bn" className="mt-1 text-[11.5px] font-medium text-muted-foreground">
              দুই পাতা · Estate SRE
            </span>
          ) : null}
        </span>
      ) : null}
    </span>
  )
}
