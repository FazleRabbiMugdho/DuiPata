import { ICON_FILES, type IconName } from "@/lib/icon-names"
import { cn } from "@/lib/utils"

type Props = {
  name: IconName
  size?: 16 | 20 | 24 | 32
  /** Accessible name. Omit for a decorative icon (then it is hidden from assistive tech). */
  label?: string
  className?: string
}

/** One icon from the DuiPata kit sprite. Colour comes from currentColor; duotone glyphs read --dp-icon-2. */
export function KitIcon({ name, size = 20, label, className }: Props) {
  return (
    <svg
      width={size}
      height={size}
      className={cn("dp-icon shrink-0", className)}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      <use href={`${ICON_FILES[name]}#${name}`} />
    </svg>
  )
}
