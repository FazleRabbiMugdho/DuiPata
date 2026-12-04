import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 2 takes this over): S7 Trajectory replay, history tab. */
export function TrajectoryReplay({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S7 Trajectory replay"
      route="history tab"
      embedded={embedded}
      track={2}
      ground="timing"
      title={<TwoVoice machine="Every step is kept." human="Any step can be replayed." />}
      shape={mocks.trajectory}
    />
  )
}
