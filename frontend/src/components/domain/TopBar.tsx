import Link from "next/link"
import { BstClock } from "./BstClock"
import { Logo } from "./Logo"
import { MobileNav } from "./SideNav"
import { RoleSwitcher } from "./RoleSwitcher"
import { ThemeToggle } from "./ThemeToggle"
import { AutonomyControl } from "@/features/track3/AutonomyControl"
import { KillSwitch } from "@/features/track3/KillSwitch"

/** Top bar on every screen: role, autonomy level, kill switch (amber), BST clock, theme. */
export function TopBar() {
  return (
    <header className="sticky top-0 z-30 flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface/95 px-3 py-2 backdrop-blur md:px-6" role="banner">
      <MobileNav />
      <Link href="/" className="md:hidden" aria-label="DuiPata, command center"><Logo showWord /></Link>
      <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
        <RoleSwitcher />
        <AutonomyControl />
        <KillSwitch />
        <BstClock />
        <ThemeToggle />
      </div>
    </header>
  )
}
