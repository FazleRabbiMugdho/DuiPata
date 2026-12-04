import { cn } from "@/lib/utils"

/** A number that did not come from real data is labelled sample. */
export function SampleTag({ className }: { className?: string }) {
  return (
    <span
      title="Illustrative value. Not computed from the data."
      className={cn("inline-flex items-center rounded-sm border border-dashed border-line-strong px-1.5 py-px font-mono text-[11px] tracking-wider text-muted-2 uppercase", className)}
    >
      sample
    </span>
  )
}
