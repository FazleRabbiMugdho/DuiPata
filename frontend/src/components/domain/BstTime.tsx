import { bst, bstFull } from "@/lib/time"
import { cn } from "@/lib/utils"

/** Stored UTC, shown BST (UTC+6). The full date is in the title attribute. */
export function BstTime({ iso, className }: { iso: string | Date; className?: string }) {
  const dt = typeof iso === "string" ? iso : iso.toISOString()
  return (
    <time dateTime={dt} title={bstFull(iso)} className={cn("font-mono tabular-nums", className)} suppressHydrationWarning>
      {bst(iso)}
    </time>
  )
}
