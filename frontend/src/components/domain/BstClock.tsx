"use client"

import { useEffect, useState } from "react"
import { bst, bstFull } from "@/lib/time"

/** The ticking BST clock. Renders a placeholder until mounted so server and client markup agree. */
export function BstClock() {
  const [now, setNow] = useState<Date | null>(null)
  useEffect(() => {
    setNow(new Date())
    const t = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(t)
  }, [])
  return (
    <div className="flex items-center gap-2 font-mono text-sm tabular-nums" role="timer" aria-label="Current time in Bangladesh Standard Time">
      <span className="m27-live" aria-hidden />
      <time title={now ? bstFull(now) : undefined} suppressHydrationWarning>{now ? bst(now) : "--:--:-- BST"}</time>
    </div>
  )
}
