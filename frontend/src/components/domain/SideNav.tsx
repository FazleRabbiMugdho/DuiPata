"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { Menu } from "lucide-react"
import { useState } from "react"
import { KitIcon } from "./KitIcon"
import { Logo } from "./Logo"
import { NAV } from "./nav"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { cn } from "@/lib/utils"

function Links({ onNavigate }: { onNavigate?: () => void }) {
  const path = usePathname()
  return (
    <ul className="flex flex-col gap-1">
      {NAV.map((n) => {
        const active = n.match(path)
        return (
          <li key={n.href}>
            <Link
              href={n.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex min-h-11 items-center gap-3 rounded-md border-l-[3px] px-3 text-sm font-medium text-muted-foreground no-underline transition-colors hover:bg-surface-2 hover:text-ink",
                active ? "border-l-human bg-surface-2 text-ink" : "border-l-transparent",
              )}
            >
              <KitIcon name={n.icon} size={20} className={active ? "text-brand" : undefined} />
              <span className="flex-1">{n.label}</span>
              {n.screen ? <span className="font-mono text-[11px] text-muted-2">{n.screen}</span> : null}
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

/** Desktop rail: logo, the §1.11 routes, an active marker in amber (where the human is looking). */
export function SideNav() {
  return (
    <aside
      className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-6 overflow-y-auto border-r border-line bg-surface px-3 py-5 md:flex"
      style={{
        paddingTop: "max(1.25rem, env(safe-area-inset-top))",
        paddingBottom: "max(1.25rem, env(safe-area-inset-bottom))",
      }}
      aria-label="Primary"
    >
      <Link href="/" className="px-2 no-underline" aria-label="DuiPata, command center"><Logo /></Link>
      <nav aria-label="Console"><Links /></nav>
      <p className="mt-auto px-2 text-xs text-muted-2">Green is the machine. Amber is the human.</p>
    </aside>
  )
}

/** Under 768 px the rail becomes a sheet opened from the top bar. */
export function MobileNav() {
  const [open, setOpen] = useState(false)
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="icon" className="size-11 md:hidden" aria-label="Open the menu"><Menu className="size-5" aria-hidden /></Button>
      </SheetTrigger>
      <SheetContent
        side="left"
        className="w-72 gap-0 overflow-y-auto bg-surface p-0"
        style={{
          paddingTop: "env(safe-area-inset-top, 0px)",
          paddingBottom: "env(safe-area-inset-bottom, 0px)",
          paddingLeft: "env(safe-area-inset-left, 0px)",
        }}
      >
        <SheetHeader className="border-b border-line p-4">
          <SheetTitle><Logo /></SheetTitle>
          <SheetDescription className="sr-only">Console navigation</SheetDescription>
        </SheetHeader>
        <nav aria-label="Console" className="p-3"><Links onNavigate={() => setOpen(false)} /></nav>
      </SheetContent>
    </Sheet>
  )
}
