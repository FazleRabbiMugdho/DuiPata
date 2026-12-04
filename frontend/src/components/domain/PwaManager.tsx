"use client"

import { useEffect, useRef, useState } from "react"
import { useTheme } from "next-themes"
import { Download, WifiOff, X } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"

interface BeforeInstallPromptEvent extends Event {
  readonly platforms: string[]
  prompt(): Promise<void>
  readonly userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>
}

const INSTALL_DISMISSED_KEY = "duipata-pwa-install-dismissed"

const THEME_COLORS = {
  dark: "#0B1210",
  light: "#EFF3F0",
} as const

/**
 * Manages PWA lifecycle edge cases:
 * - Service worker registration + clean update prompt (no forced reload mid-session)
 * - Dynamic <meta name="theme-color"> sync with next-themes data-theme toggle
 * - Offline/online status banner on mobile
 * - Install prompt (Android/Chrome beforeinstallprompt + iOS Safari standalone detection)
 */
export function PwaManager() {
  const { resolvedTheme } = useTheme()
  const [offline, setOffline] = useState(false)
  const [installPrompt, setInstallPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [showInstallBanner, setShowInstallBanner] = useState(false)
  const refreshingRef = useRef(false)

  // Sync <meta name="theme-color"> with active data-theme so phone status bar matches
  useEffect(() => {
    const color = resolvedTheme === "light" ? THEME_COLORS.light : THEME_COLORS.dark
    let meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]:not([media])')
    if (!meta) {
      meta = document.createElement("meta")
      meta.name = "theme-color"
      document.head.appendChild(meta)
    }
    meta.content = color
  }, [resolvedTheme])

  // Track browser online/offline state
  useEffect(() => {
    const syncOnline = () => setOffline(!navigator.onLine)
    syncOnline()

    const handleOffline = () => {
      setOffline(true)
      toast.warning("Connection lost. Showing cached UI; live updates paused.", {
        id: "pwa-offline",
      })
    }
    const handleOnline = () => {
      setOffline(false)
      toast.success("Back online. Resuming live updates.", {
        id: "pwa-offline",
        duration: 2500,
      })
    }

    window.addEventListener("offline", handleOffline)
    window.addEventListener("online", handleOnline)
    return () => {
      window.removeEventListener("offline", handleOffline)
      window.removeEventListener("online", handleOnline)
    }
  }, [])

  // Register Service Worker in production only; in dev, clear stale SW caches so CSS/theme edits always apply live
  useEffect(() => {
    if (typeof window === "undefined" || !("serviceWorker" in navigator)) return
    if (process.env.NODE_ENV !== "production") {
      navigator.serviceWorker.getRegistrations().then((regs) => {
        for (const reg of regs) void reg.unregister()
      }).catch(() => {})
      if ("caches" in window) {
        caches.keys().then((keys) => {
          for (const key of keys) {
            if (key.startsWith("duipata-")) void caches.delete(key)
          }
        }).catch(() => {})
      }
      return
    }

    let registration: ServiceWorkerRegistration | undefined
    const hadController = Boolean(navigator.serviceWorker.controller)

    const promptUpdate = (worker: ServiceWorker) => {
      toast.info("A new version of DuiPata is ready.", {
        id: "pwa-update",
        duration: Infinity,
        action: {
          label: "Reload",
          onClick: () => {
            worker.postMessage({ type: "SKIP_WAITING" })
          },
        },
      })
    }

    const onControllerChange = () => {
      if (!hadController || refreshingRef.current) return
      refreshingRef.current = true
      window.location.reload()
    }

    navigator.serviceWorker.addEventListener("controllerchange", onControllerChange)

    navigator.serviceWorker
      .register("/sw.js", { scope: "/" })
      .then((reg) => {
        registration = reg
        if (reg.waiting) {
          promptUpdate(reg.waiting)
        }
        reg.addEventListener("updatefound", () => {
          const installing = reg.installing
          if (!installing) return
          installing.addEventListener("statechange", () => {
            if (installing.state === "installed" && navigator.serviceWorker.controller) {
              promptUpdate(installing)
            }
          })
        })
      })
      .catch(() => {
        // SW registration can fail in private browsing or non-HTTPS non-localhost origins
      })

    const checkUpdateOnFocus = () => {
      if (document.visibilityState === "visible") {
        registration?.update().catch(() => {})
      }
    }
    document.addEventListener("visibilitychange", checkUpdateOnFocus)

    return () => {
      navigator.serviceWorker.removeEventListener("controllerchange", onControllerChange)
      document.removeEventListener("visibilitychange", checkUpdateOnFocus)
    }
  }, [])

  // Capture beforeinstallprompt when not already running as an installed PWA
  useEffect(() => {
    if (typeof window === "undefined") return
    const isStandalone =
      window.matchMedia("(display-mode: standalone)").matches ||
      ("standalone" in window.navigator && Boolean((window.navigator as { standalone?: boolean }).standalone))
    if (isStandalone) return

    let dismissed = false
    try {
      dismissed = window.localStorage.getItem(INSTALL_DISMISSED_KEY) === "1"
    } catch {
      dismissed = false
    }
    if (dismissed) return

    const onBeforeInstallPrompt = (e: Event) => {
      e.preventDefault()
      setInstallPrompt(e as BeforeInstallPromptEvent)
      setShowInstallBanner(true)
    }
    const onAppInstalled = () => {
      setInstallPrompt(null)
      setShowInstallBanner(false)
    }

    window.addEventListener("beforeinstallprompt", onBeforeInstallPrompt)
    window.addEventListener("appinstalled", onAppInstalled)
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstallPrompt)
      window.removeEventListener("appinstalled", onAppInstalled)
    }
  }, [])

  const handleInstall = async () => {
    if (!installPrompt) return
    await installPrompt.prompt()
    const choice = await installPrompt.userChoice
    setInstallPrompt(null)
    setShowInstallBanner(false)
    if (choice.outcome === "dismissed") {
      try {
        window.localStorage.setItem(INSTALL_DISMISSED_KEY, "1")
      } catch {
        // ignore storage errors
      }
    }
  }

  const handleDismissInstall = () => {
    setShowInstallBanner(false)
    try {
      window.localStorage.setItem(INSTALL_DISMISSED_KEY, "1")
    } catch {
      // ignore storage errors
    }
  }

  return (
    <>
      {offline ? (
        <div
          role="status"
          aria-live="polite"
          className="fixed inset-x-0 bottom-0 z-50 flex items-center justify-center gap-2 border-t border-sev-2 bg-sev-2-bg px-4 py-2 text-xs font-medium text-sev-2"
          style={{ paddingBottom: "max(0.5rem, env(safe-area-inset-bottom))" }}
        >
          <WifiOff className="size-4 shrink-0" aria-hidden />
          <span>Offline — live polling and write actions are paused until connection returns.</span>
        </div>
      ) : null}

      {showInstallBanner && installPrompt ? (
        <div
          role="region"
          aria-label="Install DuiPata app"
          className="fixed right-3 bottom-3 left-3 z-40 mx-auto flex max-w-md items-center gap-3 rounded-xl border border-line bg-surface p-3 shadow-lg sm:left-auto"
          style={{ marginBottom: "env(safe-area-inset-bottom, 0px)" }}
        >
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-ink">Install DuiPata</p>
            <p className="text-xs text-muted-foreground">Add to your home screen for full-screen incident response.</p>
          </div>
          <Button type="button" size="sm" className="min-h-11 gap-1.5" onClick={handleInstall}>
            <Download className="size-4" aria-hidden />
            Install
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-11 shrink-0"
            aria-label="Dismiss install prompt"
            onClick={handleDismissInstall}
          >
            <X className="size-4" aria-hidden />
          </Button>
        </div>
      ) : null}
    </>
  )
}
