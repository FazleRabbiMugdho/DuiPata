import AxeBuilder from "@axe-core/playwright"
import { expect, test } from "@playwright/test"

const VIEWPORTS = [
  { name: "360x800", width: 360, height: 800 },
  { name: "1440x900", width: 1440, height: 900 },
]

for (const vp of VIEWPORTS) {
  test.describe(`/design at ${vp.name}`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } })

    for (const theme of ["dark", "light"] as const) {
      test(`${theme} frame: no WCAG AA violations`, async ({ page }) => {
        await page.goto("/design")
        await page.locator(`[data-testid=frame-${theme}]`).waitFor()
        const results = await new AxeBuilder({ page })
          .include(`[data-testid=frame-${theme}]`)
          .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
          .analyze()
        const summary = results.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`)
        expect(summary).toEqual([])
      })
    }

    test("nothing overflows horizontally", async ({ page }) => {
      await page.goto("/design")
      await page.locator("[data-testid=frame-dark]").waitFor()
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(over).toBeLessThanOrEqual(0)
    })

    test("interactive targets are at least 44 px", async ({ page }) => {
      await page.goto("/design")
      await page.locator("[data-testid=frame-dark]").waitFor()
      const small = await page.evaluate(() => {
        const out: string[] = []
        document.querySelectorAll<HTMLElement>("[data-testid=frame-dark] button, [data-testid=frame-dark] a[href]").forEach((el) => {
          // the hit area may extend past the box with a pseudo-element, so measure the box plus the ::after reach
          const r = el.getBoundingClientRect()
          const after = getComputedStyle(el, "::after")
          const grow = after.position === "absolute" ? Math.abs(parseFloat(after.top) || 0) * 2 : 0
          if (r.height + grow < 43.5 && r.width + grow < 43.5 && r.height > 0) out.push(`${el.textContent?.trim().slice(0, 24)} ${Math.round(r.width)}x${Math.round(r.height)}`)
        })
        return out
      })
      expect(small).toEqual([])
    })
  })
}

test("fonts: Public Sans for the UI, JetBrains Mono for data, self-hosted (no request leaves the machine)", async ({ page }) => {
  const external: string[] = []
  page.on("request", (r) => { if (/fonts\.(googleapis|gstatic)\.com/.test(r.url())) external.push(r.url()) })
  await page.goto("/design")
  await page.locator("[data-testid=frame-dark]").waitFor()
  await page.evaluate(() => document.fonts.ready)
  const loaded = await page.evaluate(() => [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family))
  // next/font/local registers the faces under their variable names: ui = Public Sans, bn = Noto Sans Bengali, mono = JetBrains Mono
  expect(loaded).toEqual(expect.arrayContaining(["ui", "bn", "mono"]))
  expect(external).toEqual([])
})

test("no raw colour is needed: decision-source tags differ by outline style, not colour alone", async ({ page }) => {
  await page.goto("/design")
  const styles = await page.locator("[data-testid=frame-dark] [data-source]").evaluateAll((els) =>
    els.map((e) => ({ src: e.getAttribute("data-source"), style: getComputedStyle(e).borderTopStyle, bg: getComputedStyle(e).backgroundImage !== "none" })),
  )
  const by = Object.fromEntries(styles.map((s) => [s.src, s]))
  expect(by.ai_proposed.style).toBe("dotted")
  expect(by.rule_decided.style).toBe("solid")
  expect(by.system_refused.bg).toBe(true)
  expect(new Set(styles.map((s) => `${s.style}/${s.bg}`)).size).toBeGreaterThanOrEqual(3)
})
