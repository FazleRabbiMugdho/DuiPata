export type AmpReadingMode = "both" | "part1" | "corrected"

export type Track2Slice = {
  selectedTrajectoryStep: Record<string, number>
  replayPlaying: boolean
  selectedHypothesisId: string | null
  ampReadingMode: AmpReadingMode
  pirIncidentId: string
}

export const createTrack2Slice = (): Track2Slice => ({
  selectedTrajectoryStep: {},
  replayPlaying: false,
  selectedHypothesisId: null,
  ampReadingMode: "both",
  pirIncidentId: "INC-A4F3XQ",
})
