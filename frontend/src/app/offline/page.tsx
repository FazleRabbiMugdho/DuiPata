"use client"

import Link from "next/link"
import { WifiOff, RefreshCw } from "lucide-react"
import { Logo } from "@/components/domain/Logo"
import { Button } from "@/components/ui/button"

export default function OfflinePage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-bg px-6 py-12 text-center text-ink">
      <div className="w-full max-w-md space-y-6 rounded-xl border border-line bg-surface p-6 shadow-sm">
        <div className="flex justify-center">
          <Logo showWord />
        </div>
        <div className="mx-auto flex size-12 items-center justify-center rounded-full border border-sev-2 bg-sev-2-bg text-sev-2">
          <WifiOff className="size-6" aria-hidden />
        </div>
        <div className="space-y-2">
          <h1 className="text-xl font-semibold tracking-tight">You are offline</h1>
          <p className="text-sm text-muted-foreground">
            DuiPata cannot reach the console server right now. Live incident streams, approvals, and kill-switch actions require an active connection.
          </p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:justify-center">
          <Button
            type="button"
            className="min-h-11 gap-2"
            onClick={() => window.location.reload()}
          >
            <RefreshCw className="size-4" aria-hidden />
            Retry connection
          </Button>
          <Button asChild variant="outline" className="min-h-11">
            <Link href="/">Open cached Command center</Link>
          </Button>
        </div>
      </div>
    </main>
  )
}
