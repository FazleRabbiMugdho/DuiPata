import { StubScreen } from "@/components/domain/StubScreen"
import { TwoVoice } from "@/components/domain/Voice"
import { mocks } from "@/mocks"

/** STUB (Track 1 takes this over): Telemetry explorer, /telemetry. */
export function TelemetryExplorer({ embedded }: { embedded?: boolean }) {
  return (
    <StubScreen
      screen="Telemetry explorer"
      route="/telemetry"
      embedded={embedded}
      track={1}
      ground="keyline"
      title={<TwoVoice machine="Every query is logged." human="Every gap is named." />}
      shape={mocks.evidence}
    />
  )
}
