import { expect, test } from "@playwright/test"

test.describe("PWA & mobile-native readiness", () => {
  test("serves valid web manifest and all referenced icons", async ({ request }) => {
    const res = await request.get("/manifest.webmanifest")
    expect(res.status()).toBe(200)
    const manifest = await res.json()
    expect(manifest.name).toContain("DuiPata")
    expect(manifest.display).toBe("standalone")
    expect(manifest.start_url).toBe("/")
    expect(Array.isArray(manifest.icons)).toBe(true)
    expect(manifest.icons.length).toBeGreaterThanOrEqual(3)

    for (const icon of manifest.icons) {
      const iconRes = await request.get(icon.src)
      expect(iconRes.status(), `Icon ${icon.src} should be reachable`).toBe(200)
    }

    const appleIconRes = await request.get("/icons/apple-touch-icon.png")
    expect(appleIconRes.status()).toBe(200)
  })

  test("serves service worker with no-cache headers", async ({ request }) => {
    const res = await request.get("/sw.js")
    expect(res.status()).toBe(200)
    expect(res.headers()["content-type"]).toContain("javascript")
    expect(res.headers()["cache-control"]).toContain("no-store")
  })

  test("includes mobile-native viewport, apple-web-app, and dynamic theme-color", async ({ page }) => {
    await page.goto("/")

    const viewport = await page.locator('meta[name="viewport"]').getAttribute("content")
    expect(viewport).toContain("viewport-fit=cover")
    expect(viewport).toContain("interactive-widget=resizes-content")
    expect(viewport).not.toContain("user-scalable=no")
    expect(viewport).not.toContain("maximum-scale=1")

    const webAppCapable = await page
      .locator('meta[name="mobile-web-app-capable"], meta[name="apple-mobile-web-app-capable"]')
      .first()
      .getAttribute("content")
    expect(webAppCapable).toBe("yes")

    const appleTouchIcon = await page.locator('link[rel="apple-touch-icon"]').getAttribute("href")
    expect(appleTouchIcon).toBe("/icons/apple-touch-icon.png")

    // Verify theme-color syncs when toggling theme
    const toggle = page.getByRole("button", { name: /Switch to the (light|dark) theme/i })
    await toggle.click()
    await expect(page.locator('meta[name="theme-color"]:not([media])')).toHaveAttribute("content", "#F4F6F2")
    await toggle.click()
    await expect(page.locator('meta[name="theme-color"]:not([media])')).toHaveAttribute("content", "#0B1210")
  })

  test("registers service worker and renders offline fallback cleanly", async ({ page }) => {
    await page.goto("/")
    const swState = await page.evaluate(async () => {
      if (!("serviceWorker" in navigator)) return "unsupported"
      const reg = await navigator.serviceWorker.ready
      return reg.active?.state ?? "pending"
    })
    expect(["activated", "activating"]).toContain(swState)

    await page.goto("/offline")
    await expect(page.getByRole("heading", { name: "You are offline" })).toBeVisible()
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(over).toBeLessThanOrEqual(0)
  })
})
