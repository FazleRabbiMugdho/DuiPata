"use client"

import { cn } from "@/lib/utils"

/** A radio group drawn as joined buttons. 44 px targets; the state is text and a border, not colour alone. */
export function Segmented<T extends string>({ label, value, onChange, options, className }: {
  label: string
  value: T
  onChange: (v: T) => void
  options: { value: T; label: string; hint?: string }[]
  className?: string
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("inline-flex overflow-hidden rounded-md border border-line-strong", className)}>
      {options.map((o) => {
        const on = o.value === value
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={on}
            title={o.hint}
            onClick={() => onChange(o.value)}
            className={cn("min-h-11 px-4 text-sm font-medium transition-colors", on ? "bg-surface-2 text-ink shadow-[inset_0_-3px_0_var(--accent)]" : "text-muted-foreground hover:bg-surface-2 hover:text-ink")}
          >
            {on ? "● " : ""}{o.label}
          </button>
        )
      })}
    </div>
  )
}
