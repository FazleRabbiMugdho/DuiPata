import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 1 takes this over): S8 SLO config, /slo. */
export function SloConfig({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S8 SLO config"
      route="/slo"
      embedded={embedded}
      track={1}
      ground="venation"
      title={<TwoVoice machine="Set the target." human="See it recompute." />}
      shape={mocks.sliSustained}
    />
  )
}
