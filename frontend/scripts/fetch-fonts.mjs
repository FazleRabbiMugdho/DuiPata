// Download the F6 Public Record fonts into src/app/fonts/ so the build needs NO network (next/font/local reads them).
// The woff2 files are committed; run this only to refresh them.   Usage: node scripts/fetch-fonts.mjs
import { mkdir, writeFile } from "node:fs/promises"

const HREF =
  "https://fonts.googleapis.com/css2?family=Public+Sans:wght@100..900&family=Noto+Sans+Bengali:wght@100..900&family=JetBrains+Mono:wght@100..800&display=swap"
const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
const WANT = new Set(["Public Sans/latin", "Noto Sans Bengali/bengali", "JetBrains Mono/latin"]) // the subsets the UI actually needs

const css = await (await fetch(HREF, { headers: { "User-Agent": UA } })).text()
await mkdir("src/app/fonts", { recursive: true })
const done = new Set()
for (const m of css.matchAll(/\/\*\s*([\w-]+)\s*\*\/\s*@font-face\s*\{[^}]*font-family:\s*'([^']+)'[^}]*src:\s*url\((https:[^)]+\.woff2)\)/g)) {
  const [, subset, family, url] = m
  if (!WANT.has(`${family}/${subset}`)) continue
  const name = `${family.toLowerCase().replaceAll(" ", "-")}-${subset}.woff2`
  if (done.has(name)) continue
  done.add(name)
  await writeFile(`src/app/fonts/${name}`, Buffer.from(await (await fetch(url)).arrayBuffer()))
  console.log("wrote", name)
}
if (done.size !== WANT.size) throw new Error(`expected ${WANT.size} font files, got ${done.size}`)
