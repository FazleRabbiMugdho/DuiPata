import { bst, bstFull } from "@/lib/time"
import { cn } from "@/lib/utils"

/** Stored UTC, shown BST (UTC+6). The full date is in the title attribute. */
export function BstTime({ iso, className }: { iso?: string | Date | null; className?: string }) {
  if (!iso) return <span className={cn("font-mono tabular-nums", className)}>—</span>
  const date = iso instanceof Date ? iso : new Date(iso)
  if (Number.isNaN(date.getTime())) {
    return <span className={cn("font-mono tabular-nums", className)}>—</span>
  }
  const dt = typeof iso === "string" ? iso : iso.toISOString()
  return (
    <time dateTime={dt} title={bstFull(date)} className={cn("font-mono tabular-nums", className)} suppressHydrationWarning>
      {bst(date)}
    </time>
  )
}
