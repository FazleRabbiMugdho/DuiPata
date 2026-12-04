import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 4 takes this over): S1 Command center, /. */
export function CommandCenter({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S1 Command center"
      route="/"
      embedded={embedded}
      track={4}
      ground="terrace"
      title={<TwoVoice machine="What is burning, what is broken." human="What to do, what is handled." />}
      shape={mocks.incident}
    />
  )
}
