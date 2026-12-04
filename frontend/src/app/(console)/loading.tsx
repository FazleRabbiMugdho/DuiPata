import { Sprite } from "@/components/domain/Sprite"

export default function Loading() {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center gap-3 text-muted-foreground" role="status" aria-live="polite">
      <Sprite name="spinner" size={48} />
      <p className="text-sm">Loading the estate…</p>
    </div>
  )
}
