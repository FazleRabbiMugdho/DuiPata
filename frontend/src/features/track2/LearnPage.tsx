import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 2 takes this over): Learning, /learn. */
export function LearnPage({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="Learning"
      route="/learn"
      embedded={embedded}
      track={2}
      ground="ledger"
      title={<TwoVoice machine="Corrections are kept." human="Patterns are reused." />}
      shape={mocks.attribution}
    />
  )
}
