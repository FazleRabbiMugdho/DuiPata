import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 2 takes this over): S4 Attribution and evidence, attribution tab. */
export function CourtBoard({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S4 Attribution and evidence"
      route="attribution tab"
      embedded={embedded}
      track={2}
      ground="ledger"
      title={<TwoVoice machine="The model proposes." human="The court checks." />}
      shape={mocks.court}
    />
  )
}
