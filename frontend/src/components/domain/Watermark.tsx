import { cn } from "@/lib/utils"

/** W2 Garden Rows (or any kit watermark) behind a surface, under 6% ink. Decorative: hidden from assistive tech. */
export function Watermark({ name = "W2", opacity = 0.055, className }: { name?: string; opacity?: number; className?: string }) {
  return (
    <div
      aria-hidden
      className={cn("pointer-events-none absolute inset-0 -z-10 bg-ink", className)}
      style={{
        opacity: Math.min(opacity, 0.06),
        maskImage: `url(/watermarks/${name}.svg)`,
        WebkitMaskImage: `url(/watermarks/${name}.svg)`,
        maskSize: "cover",
        WebkitMaskSize: "cover",
        maskPosition: "center",
        WebkitMaskPosition: "center",
        maskRepeat: "no-repeat",
        WebkitMaskRepeat: "no-repeat",
      }}
    />
  )
}
