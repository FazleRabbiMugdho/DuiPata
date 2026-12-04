"use client"

import { KitIcon } from "@/components/domain/KitIcon"

/**
 * STUB (Track 3 takes this over). The kill switch is one of only two filled amber controls (the other is Approve):
 * amber means a human is about to act. In Wave 0 it is visible and honest about not being wired yet.
 */
export function KillSwitch() {
  return (
    <button
      type="button"
      aria-disabled="true"
      title="Built in Track 3: drops every incident to L0 within one step."
      className="inline-flex min-h-11 items-center gap-2 rounded-md bg-human px-3 text-sm font-semibold text-on-accent opacity-90 transition-opacity hover:opacity-100"
      onClick={(e) => e.preventDefault()}
    >
      <KitIcon name="dp-kill" size={20} />
      Kill switch
    </button>
  )
}
