import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

type Tone = "machine" | "human" | "refusal" | "unknown"
const CLS: Record<Tone, string> = { machine: "dp-w-m", human: "dp-w-h", refusal: "dp-w-d", unknown: "dp-w-u" }

/**
 * Two-voice text. Green is the machine, amber is the human, red is a refusal, hatched is "unknown".
 * Colour carries meaning here (who spoke), never decoration, so a sentence may switch voice mid-line.
 */
export function Voice({ tone, children, className }: { tone: Tone; children: ReactNode; className?: string }) {
  return <span className={cn(CLS[tone], className)}>{children}</span>
}

/** A two-part line: what the machine did, then what the human decides. */
export function TwoVoice({ machine, human, className, stacked = false }: { machine: ReactNode; human: ReactNode; className?: string; stacked?: boolean }) {
  return (
    <span className={className}>
      <Voice tone="machine">{machine}</Voice>
      {stacked ? <br /> : " "}
      <Voice tone="human">{human}</Voice>
    </span>
  )
}

/** DuiPata / দুই পাতা: two leaves (Dui, green) and a bud (Pata, amber), the same split as the logo. */
export function Wordmark({ bn = false, className }: { bn?: boolean; className?: string }) {
  return bn ? (
    <span className={cn("dp-wordmark", className)} lang="bn" aria-label="দুই পাতা">
      <i>দুই</i> <i>পাতা</i>
    </span>
  ) : (
    <span className={cn("dp-wordmark", className)} aria-label="DuiPata">
      <i>Dui</i>
      <i>Pata</i>
    </span>
  )
}
