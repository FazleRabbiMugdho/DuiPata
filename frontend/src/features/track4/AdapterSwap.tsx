import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 4 takes this over): Adapter swap, /adapters. */
export function AdapterSwap({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="Adapter swap"
      route="/adapters"
      embedded={embedded}
      track={4}
      ground="venation"
      title={<TwoVoice machine="Swap a port with config." human="No code change." />}
      shape={mocks.adapters}
    />
  )
}
