import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 1 takes this over): S3 SLI and exclusions, /sli/[service]. */
export function SliPanel({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="S3 SLI and exclusions"
      route="/sli/[service]"
      embedded={embedded}
      track={1}
      ground="keyline"
      title={<TwoVoice machine="The sardar counts." human="The owner reads it." />}
      shape={mocks.sliSustained}
    />
  )
}
