// Optional: download the F6 woff2 files for a build with no network at all.
// next/font/google already self-hosts at build time; use this when even the build machine is offline.
// Usage: node scripts/fetch-fonts.mjs   (writes public/fonts/*.woff2 and public/fonts/fonts.css)
import { mkdir, writeFile } from "node:fs/promises"

const HREF =
  "https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700&family=Noto+Sans+Bengali:wght@400;500;600&family=JetBrains+Mono:wght@400;500;600&display=swap"
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

const css = await (await fetch(HREF, { headers: { "User-Agent": UA } })).text()
await mkdir("public/fonts", { recursive: true })
let out = css
const urls = [...new Set([...css.matchAll(/url\((https:[^)]+\.woff2)\)/g)].map((m) => m[1]))]
for (const [i, u] of urls.entries()) {
  const name = `f6-${String(i).padStart(2, "0")}.woff2`
  await writeFile(`public/fonts/${name}`, Buffer.from(await (await fetch(u)).arrayBuffer()))
  out = out.replaceAll(u, `/fonts/${name}`)
}
await writeFile("public/fonts/fonts.css", out)
console.log(`wrote ${urls.length} font files to public/fonts`)
