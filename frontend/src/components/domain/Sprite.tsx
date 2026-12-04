import { cn } from "@/lib/utils"

/** Frame-strip sprites from the estate kit. Colour comes from the kit class; speed follows --dp-speed and reduced motion. */
export const SPRITES = {
  unfurl: { cls: "unfurl", frames: 8 }, steam: { cls: "steam", frames: 8 }, ember: { cls: "ember", frames: 6 },
  gate: { cls: "gate", frames: 8 }, tally: { cls: "tally", frames: 5 }, verify: { cls: "verify", frames: 8 },
  wither: { cls: "wither", frames: 8 }, pulse: { cls: "pulse", frames: 8 }, pluck: { cls: "pluck", frames: 8 },
  flap: { cls: "flap", frames: 8 }, spinner: { cls: "spinner", frames: 12 }, ripple: { cls: "ripple", frames: 8 },
  sardar: { cls: "sardar", frames: 8 }, basket: { cls: "basket", frames: 8 }, scales: { cls: "scales", frames: 8 },
  handoff: { cls: "handoff", frames: 8 }, shears: { cls: "shears", frames: 8 }, daybook: { cls: "daybook", frames: 8 },
  hold: { cls: "hold", frames: 8 }, bell: { cls: "bell", frames: 8 }, lever: { cls: "lever", frames: 8 },
} as const
export type SpriteName = keyof typeof SPRITES
const ONCE = new Set<SpriteName>(["gate", "tally", "verify", "wither", "pluck", "sardar", "basket", "scales", "handoff", "shears", "daybook", "hold", "lever"])

export function Sprite({ name, size = 32, label, className, play }: { name: SpriteName; size?: number; label?: string; className?: string; play?: "loop" | "once" | "bounce" }) {
  return (
    <span
      className={cn("dp-sp", `dp-sp--${SPRITES[name].cls}`, className)}
      data-play={play ?? (ONCE.has(name) ? "once" : "loop")}
      style={{ ["--sz" as string]: `${size}px` }}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  )
}
