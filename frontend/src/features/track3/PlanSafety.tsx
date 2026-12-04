import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 3 takes this over): S6 Plan, safety chain, approval, plan tab. */
export function PlanSafety({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S6 Plan, safety chain, approval"
      route="plan tab"
      embedded={embedded}
      track={3}
      ground="chit"
      title={<TwoVoice machine="Eight guards check." human="One human approves." />}
      shape={mocks.plan}
    />
  )
}
