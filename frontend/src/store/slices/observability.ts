// Owned by Track 1 (observe, SLI, SLO, telemetry).
export type Reading = "corrected" | "part1"
export type History = "sustained" | "clean"
export type Budgeting = "occurrences" | "timeslices"

const noop = () => {}

export const createTrack1Slice = () => ({
  /** S3 toggles. They refetch GET /sli; none of them is saved. */
  sliReading: "corrected" as Reading,
  sliHistory: "sustained" as History,
  sliBudgeting: "occurrences" as Budgeting,
  setSliReading: noop as (r: Reading) => void,
  setSliHistory: noop as (h: History) => void,
  setSliBudgeting: noop as (b: Budgeting) => void,
})
export type Track1Slice = ReturnType<typeof createTrack1Slice>

/** zustand `set` is injected by the root store; this keeps the slice self-contained and typed. */
export const track1Actions = (set: (p: Partial<Track1Slice>) => void) => ({
  setSliReading: (sliReading: Reading) => set({ sliReading }),
  setSliHistory: (sliHistory: History) => set({ sliHistory }),
  setSliBudgeting: (sliBudgeting: Budgeting) => set({ sliBudgeting }),
})
