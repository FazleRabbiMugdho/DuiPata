"use client"

import { useEffect } from "react"

export type GroundName = "terrace" | "ledger" | "venation" | "keyline" | "timing" | "type" | "register" | "frames" | "chit"

/** One ground per route (estate kit): sets <body data-ground>. The page's subject picks it, never decoration. */
export function Ground({ name }: { name: GroundName }) {
  useEffect(() => {
    document.body.dataset.ground = name
    return () => {
      delete document.body.dataset.ground
    }
  }, [name])
  return null
}
