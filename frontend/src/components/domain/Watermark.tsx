import { cn } from "@/lib/utils"

/** Single corner estate mark (anchored in bottom-right corner, < 6% area, never tiled behind copy). Decorative: hidden from assistive tech. */
export function Watermark({ name = "W2", opacity = 0.045, className }: { name?: string; opacity?: number; className?: string }) {
  return (
    <div
      aria-hidden
      className={cn("pointer-events-none absolute right-2 bottom-2 -z-10 size-16 bg-brand", className)}
      style={{
        opacity: Math.min(opacity, 0.06),
        maskImage: `url(/watermarks/${name}.svg)`,
        WebkitMaskImage: `url(/watermarks/${name}.svg)`,
        maskSize: "contain",
        WebkitMaskSize: "contain",
        maskPosition: "right bottom",
        WebkitMaskPosition: "right bottom",
        maskRepeat: "no-repeat",
        WebkitMaskRepeat: "no-repeat",
      }}
    />
  )
}
