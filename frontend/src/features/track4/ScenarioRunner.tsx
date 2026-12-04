import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 4 takes this over): S10 Scenario replay and controls, /scenarios. */
export function ScenarioRunner({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S10 Scenario replay and controls"
      route="/scenarios"
      embedded={embedded}
      track={4}
      ground="terrace"
      title={<TwoVoice machine="Replay any scenario." human="Reseed and rename." />}
      shape={mocks.scenarios}
    />
  )
}
