import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 3 takes this over): S7 Audit history, /history/[entityId]. */
export function AuditHistory({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S7 Audit history"
      route="/history/[entityId]"
      embedded={embedded}
      track={3}
      ground="ledger"
      title={<TwoVoice machine="The record is append-only." human="Nothing is edited." />}
      shape={mocks.incidentDetail}
    />
  )
}
