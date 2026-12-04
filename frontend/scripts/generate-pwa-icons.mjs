import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const outDir = path.resolve("public/icons");
fs.mkdirSync(outDir, { recursive: true });

// Exact DuiPata two-leaf + bud mark from public/dp/icons/favicon.svg
const leafPaths = `
  <path fill="#6FBF8E" d="M11.4 21.2C6.3 20.4 3.4 15.6 4.6 8.6c4.5 1.2 7.4 5.4 6.8 12.6Z"/>
  <path fill="#6FBF8E" d="M12.6 21.2c5.1-.8 8-5.6 6.8-12.6-4.5 1.2-7.4 5.4-6.8 12.6Z"/>
  <path fill="#E3A44A" d="M12 2.4c2.1 2 2.6 5 0 7.6-2.6-2.6-2.1-5.6 0-7.6Z"/>
`;

const targets = [
  { name: "icon-192.png", size: 192, padding: 0, rounded: true },
  { name: "icon-512.png", size: 512, padding: 0, rounded: true },
  // Maskable icons require >= 10% safe-zone margin (20% total inset) and opaque square background
  { name: "icon-maskable-512.png", size: 512, padding: 64, rounded: false },
  // iOS apple-touch-icon (180x180, opaque square background — iOS applies its own squircle mask)
  { name: "apple-touch-icon.png", size: 180, padding: 16, rounded: false },
];

const browser = await chromium.launch();
try {
  for (const t of targets) {
    const page = await browser.newPage({
      viewport: { width: t.size, height: t.size },
      deviceScaleFactor: 1,
    });
    const innerSize = t.size - t.padding * 2;
    const html = `<!doctype html>
      <html>
        <body style="margin:0;padding:0;width:${t.size}px;height:${t.size}px;background:${t.rounded ? "transparent" : "#0B1210"};display:flex;align-items:center;justify-content:center;overflow:hidden;">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${innerSize}" height="${innerSize}">
            ${t.rounded ? '<rect width="24" height="24" rx="5" fill="#0B1210"/>' : ""}
            ${leafPaths}
          </svg>
        </body>
      </html>`;
    await page.setContent(html);
    await page.screenshot({
      path: path.join(outDir, t.name),
      omitBackground: t.rounded,
    });
    await page.close();
    console.log("Generated", t.name);
  }
} finally {
  await browser.close();
}
