import { KitIcon } from "./KitIcon"
import type { IconName } from "@/lib/icon-names"
import { cn } from "@/lib/utils"

export type DecisionSource = "ai_proposed" | "rule_decided" | "human_confirmed" | "system_refused"

/**
 * Who decided. Each source differs by outline STYLE and glyph, never by colour alone:
 * dotted = a model proposed it, solid = a rule decided it, filled = a named human confirmed it, hatched = the system refused it.
 */
const META: Record<DecisionSource, { text: string; icon: IconName; token: string; style: string }> = {
  ai_proposed: { text: "AI proposed", icon: "dp-agent", token: "ai", style: "border-2 border-dotted bg-transparent" },
  rule_decided: { text: "rule decided", icon: "dp-guard", token: "rule", style: "border-2 border-solid bg-transparent" },
  human_confirmed: { text: "human confirmed", icon: "dp-human", token: "human", style: "border-2 border-solid" },
  system_refused: { text: "system refused", icon: "dp-refused", token: "refused", style: "border-2 border-solid pattern-A8" },
}

export function DecisionSourceTag({ source, className }: { source: DecisionSource; className?: string }) {
  const m = META[source]
  const filled = source === "human_confirmed"
  return (
    <span
      data-source={source}
      className={cn("inline-flex items-center gap-1.5 rounded-sm px-2 py-0.5 text-xs font-semibold whitespace-nowrap", m.style, className)}
      style={{
        color: filled ? "var(--on-accent)" : `var(--src-${m.token})`,
        background: filled ? `var(--src-${m.token})` : undefined,
        borderColor: `var(--src-${m.token})`,
      }}
    >
      <KitIcon name={m.icon} size={16} />
      {m.text}
    </span>
  )
}

/** Map an event's decision_source (which also has 'system') onto a tag; 'system' needs none. */
export function sourceOf(s: string): DecisionSource | null {
  return s in META ? (s as DecisionSource) : null
}
