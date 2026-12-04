import Link from "next/link"
import { BstClock } from "./BstClock"
import { Logo } from "./Logo"
import { MobileNav } from "./SideNav"
import { RoleSwitcher } from "./RoleSwitcher"
import { Sprite } from "./Sprite"
import { ThemeToggle } from "./ThemeToggle"
import { AutonomyControl } from "@/features/remediation/AutonomyControl"
import { KillSwitch } from "@/features/remediation/KillSwitch"

/** Top bar on every screen: role, autonomy level, kill switch (amber), BST clock, theme. */
export function TopBar() {
  return (
    <header
      className="sticky top-0 z-30 flex min-h-[60px] flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface/95 px-3 py-1.5 backdrop-blur md:px-6"
      style={{
        paddingTop: "max(0.375rem, env(safe-area-inset-top))",
        paddingLeft: "max(0.75rem, env(safe-area-inset-left))",
        paddingRight: "max(0.75rem, env(safe-area-inset-right))",
      }}
      role="banner"
    >
      <MobileNav />
      <Link href="/" className="md:hidden" aria-label="DuiPata, command center"><Logo size="sm" showWord /></Link>
      <div className="hidden h-11 items-center gap-2.5 rounded-lg border border-line bg-inset px-3 text-xs text-muted-foreground lg:inline-flex">
        <span className="size-2 rounded-full bg-brand" aria-hidden />
        <span className="font-mono font-medium text-ink">payments-api</span>
        <span className="text-muted-2" aria-hidden>·</span>
        <span>Cha-Bagan Estate Console</span>
      </div>
      <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
        <RoleSwitcher />
        <AutonomyControl />
        <KillSwitch />
        <span className="hidden h-11 items-center gap-2 rounded-lg border border-line bg-surface px-3 sm:inline-flex">
          <Sprite name="pulse" size={16} play="loop" />
          <BstClock />
        </span>
        <span className="sm:hidden"><BstClock /></span>
        <ThemeToggle />
      </div>
    </header>
  )
}
