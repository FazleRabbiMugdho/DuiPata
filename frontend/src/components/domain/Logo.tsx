import { KitIcon } from "./KitIcon"
import { Wordmark } from "./Voice"
import { cn } from "@/lib/utils"

/** Two leaves and a bud: the leaves are the machine (green), the bud is the human (amber). */
export function Logo({ className, showWord = true }: { className?: string; showWord?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <span className="text-brand" style={{ ["--dp-bud" as string]: "var(--accent)" }}>
        <KitIcon name="dp-mark" size={32} />
      </span>
      {showWord ? <Wordmark className="text-xl" /> : null}
    </span>
  )
}
