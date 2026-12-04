const CACHE_VERSION = "duipata-v1"
const PRECACHE_URLS = [
  "/offline",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/apple-touch-icon.png",
  "/dp/icons/favicon.svg",
]

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION).then((cache) => cache.addAll(PRECACHE_URLS))
  )
})

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      if (self.registration.navigationPreload) {
        await self.registration.navigationPreload.enable()
      }
      const keys = await caches.keys()
      await Promise.all(
        keys.filter((key) => key !== CACHE_VERSION).map((key) => caches.delete(key))
      )
      await self.clients.claim()
    })()
  )
})

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting()
  }
})

function isImmutableStaticAsset(url) {
  return (
    url.pathname.startsWith("/_next/static/") ||
    url.pathname.startsWith("/icons/") ||
    url.pathname.startsWith("/dp/") ||
    url.pathname.startsWith("/illustrations/") ||
    url.pathname.startsWith("/watermarks/")
  )
}

self.addEventListener("fetch", (event) => {
  const { request } = event

  // Never intercept non-GET requests (mutations, approvals, kill switch)
  if (request.method !== "GET") return

  const url = new URL(request.url)

  // Never intercept cross-origin requests (backend API, telemetry, etc.)
  if (url.origin !== self.location.origin) return

  // Never cache the service worker or manifest
  if (url.pathname === "/sw.js" || url.pathname === "/manifest.webmanifest") return

  // Navigation requests: network-first, fallback to cached page or /offline
  if (request.mode === "navigate") {
    event.respondWith(
      (async () => {
        try {
          const preload = await event.preloadResponse
          if (preload) return preload

          const networkResponse = await fetch(request)
          if (networkResponse.ok) {
            const cache = await caches.open(CACHE_VERSION)
            cache.put(request, networkResponse.clone()).catch(() => {})
          }
          return networkResponse
        } catch {
          const cached = await caches.match(request)
          if (cached) return cached
          const offline = await caches.match("/offline")
          return offline || new Response("Offline", { status: 503, statusText: "Offline" })
        }
      })()
    )
    return
  }

  // Immutable static assets: cache-first, populate in background
  if (isImmutableStaticAsset(url)) {
    event.respondWith(
      (async () => {
        const cached = await caches.match(request)
        if (cached) return cached

        try {
          const networkResponse = await fetch(request)
          if (networkResponse.ok) {
            const cache = await caches.open(CACHE_VERSION)
            cache.put(request, networkResponse.clone()).catch(() => {})
          }
          return networkResponse
        } catch {
          return new Response("", { status: 504, statusText: "Offline" })
        }
      })()
    )
  }
})
