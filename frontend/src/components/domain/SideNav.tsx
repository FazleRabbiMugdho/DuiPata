"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { Menu } from "lucide-react"
import { useState } from "react"
import { KitIcon } from "./KitIcon"
import { Logo } from "./Logo"
import { NAV, NAV_GROUPS } from "./nav"
import { Sprite } from "./Sprite"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { cn } from "@/lib/utils"

function Links({ onNavigate, mobile = false }: { onNavigate?: () => void; mobile?: boolean }) {
  const path = usePathname()
  return (
    <div className="space-y-2.5">
      {NAV_GROUPS.map((group) => {
        const items = NAV.filter((n) => n.group === group)
        if (!items.length) return null
        return (
          <div key={group} className="space-y-0.5">
            <p className="px-2.5 pb-0.5 font-mono text-[10.5px] font-semibold tracking-[0.11em] text-muted-2 uppercase">
              {group}
            </p>
            <ul className="flex flex-col gap-0.5">
              {items.map((n) => {
                const active = n.match(path)
                return (
                  <li key={n.href}>
                    <Link
                      href={n.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "group flex items-center gap-2.5 rounded-md border border-transparent border-l-[3px] px-2.5 text-[14px] no-underline transition-colors",
                        mobile ? "min-h-11" : "min-h-9.5",
                        active
                          ? "border-line border-l-human bg-surface-2 font-semibold text-ink shadow-[var(--shadow-1)]"
                          : "font-medium text-ink/80 hover:bg-surface-2/70 hover:text-ink",
                      )}
                    >
                      <KitIcon
                        name={n.icon}
                        size={20}
                        className={cn("transition-colors", active ? "text-brand" : "text-muted-2 group-hover:text-ink")}
                      />
                      <span className="min-w-0 flex-1 truncate">{n.label}</span>
                      {active && n.href === "/" ? (
                        <Sprite name="pulse" size={14} play="loop" className="text-brand" />
                      ) : null}
                      {n.screen ? (
                        <span
                          className={cn(
                            "rounded border px-1.5 py-0.5 font-mono text-[10px] leading-none",
                            active
                              ? "border-line-strong bg-inset text-ink"
                              : "border-transparent text-muted-2",
                          )}
                        >
                          {n.screen}
                        </span>
                      ) : null}
                    </Link>
                  </li>
                )
              })}
            </ul>
          </div>
        )
      })}
    </div>
  )
}

function RailFooter() {
  return (
    <div className="mt-auto space-y-2 border-t border-line pt-3 px-1 text-xs text-muted-2">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-inset px-2.5 py-2">
        <span className="dp-by" data-by="machine">Machine steeps</span>
        <span className="dp-by" data-by="human">Human plucks</span>
      </div>
    </div>
  )
}

/** Desktop estate rail: balanced 60px brand plate matching TopBar, grouped routes, active ochre marker, two-voice legend. */
export function SideNav() {
  return (
    <aside
      className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-3.5 overflow-y-auto border-r border-line bg-surface px-3 pb-3.5 md:flex"
      style={{
        paddingTop: "env(safe-area-inset-top, 0px)",
        paddingBottom: "max(0.875rem, env(safe-area-inset-bottom))",
      }}
      aria-label="Primary"
    >
      <div className="flex h-[60px] shrink-0 items-center border-b border-line px-1">
        <Link href="/" className="block w-full rounded-md px-1 py-0.5 no-underline transition-opacity hover:opacity-90" aria-label="DuiPata, command center">
          <Logo size="md" showSubtitle />
        </Link>
      </div>
      <nav aria-label="Console" className="min-h-0 flex-1 overflow-y-auto pr-0.5"><Links /></nav>
      <RailFooter />
    </aside>
  )
}

/** Under 768 px the rail becomes a sheet opened from the top bar. */
export function MobileNav() {
  const [open, setOpen] = useState(false)
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="icon" className="size-11 border-line bg-surface hover:bg-surface-2 md:hidden" aria-label="Open the menu"><Menu className="size-5" aria-hidden /></Button>
      </SheetTrigger>
      <SheetContent
        side="left"
        className="flex w-72 flex-col gap-0 overflow-y-auto bg-surface p-0"
        style={{
          paddingTop: "env(safe-area-inset-top, 0px)",
          paddingBottom: "env(safe-area-inset-bottom, 0px)",
          paddingLeft: "env(safe-area-inset-left, 0px)",
        }}
      >
        <SheetHeader className="border-b border-line p-4">
          <SheetTitle><Logo size="md" showSubtitle /></SheetTitle>
          <SheetDescription className="sr-only">Console navigation</SheetDescription>
        </SheetHeader>
        <nav aria-label="Console" className="flex-1 overflow-y-auto p-3"><Links mobile onNavigate={() => setOpen(false)} /></nav>
        <div className="p-3 pt-0"><RailFooter /></div>
      </SheetContent>
    </Sheet>
  )
}
