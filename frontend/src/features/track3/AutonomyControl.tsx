import { KitIcon } from "@/components/domain/KitIcon"
import { Term } from "@/components/domain/Term"

/** STUB (Track 3 takes this over): shows the default autonomy level. The real control sets L0 to L3 per incident. */
export function AutonomyControl() {
  return (
    <div className="flex min-h-11 items-center gap-2 rounded-md border border-line bg-surface-2 px-3 text-sm" role="status" aria-label="Autonomy level L1, suggest">
      <KitIcon name="dp-autonomy" size={20} className="text-brand" />
      <span><Term id="autonomy">Autonomy</Term> <b className="font-mono">L1</b><span className="hidden text-muted-foreground sm:inline"> · Suggest</span></span>
    </div>
  )
}
