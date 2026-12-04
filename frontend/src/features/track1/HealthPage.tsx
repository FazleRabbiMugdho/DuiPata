import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 1 takes this over): S9 Platform health, /health. */
export function HealthPage({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S9 Platform health"
      route="/health"
      embedded={embedded}
      track={1}
      ground="keyline"
      title={<TwoVoice machine="The platform watches itself." human="You watch the platform." />}
      shape={mocks.health}
    />
  )
}
