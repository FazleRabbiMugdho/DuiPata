import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 2 takes this over): S5 Blast radius and severity, blast tab. */
export function BlastRadius({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S5 Blast radius and severity"
      route="blast tab"
      embedded={embedded}
      track={2}
      ground="keyline"
      title={<TwoVoice machine="See who is hurt." human="Decide how loud." />}
      shape={mocks.incidentDetail}
    />
  )
}
