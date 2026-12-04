import type { Metadata, Viewport } from "next"
import localFont from "next/font/local"
import { ThemeProvider } from "next-themes"
import type { ReactNode } from "react"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { PwaManager } from "@/components/domain/PwaManager"
import { QueryProvider } from "@/lib/api/query"
import "@/styles/globals.css"

/** KendraFi F-pairing (Plus Jakarta Sans / Hind Siliguri + Tiro Bangla / IBM Plex Mono), self-hosted in ./fonts: zero external network requests. */
const ui = localFont({ src: [{ path: "./fonts/plus-jakarta-sans-latin.woff2", weight: "400 800", style: "normal" }], variable: "--nf-ui", display: "swap" })
const bn = localFont({
  src: [
    { path: "./fonts/hind-siliguri-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/hind-siliguri-500.woff2", weight: "500", style: "normal" },
    { path: "./fonts/hind-siliguri-600.woff2", weight: "600", style: "normal" },
    { path: "./fonts/hind-siliguri-700.woff2", weight: "700", style: "normal" },
  ],
  variable: "--nf-bn",
  display: "swap",
})
const bnSerif = localFont({ src: [{ path: "./fonts/tiro-bangla-400.woff2", weight: "400", style: "normal" }], variable: "--nf-bn-serif", display: "swap" })
const mono = localFont({
  src: [
    { path: "./fonts/ibm-plex-mono-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-mono-500.woff2", weight: "500", style: "normal" },
    { path: "./fonts/ibm-plex-mono-600.woff2", weight: "600", style: "normal" },
    { path: "./fonts/ibm-plex-mono-700.woff2", weight: "700", style: "normal" },
  ],
  variable: "--nf-mono",
  display: "swap",
})

export const metadata: Metadata = {
  title: { default: "DuiPata", template: "%s · DuiPata" },
  description: "A bounded AI incident commander. The sardar works; the owner decides.",
  applicationName: "DuiPata",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/dp/icons/favicon.svg", type: "image/svg+xml" },
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "DuiPata",
  },
  formatDetection: {
    telephone: false,
  },
}
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#0B1210" },
    { media: "(prefers-color-scheme: light)", color: "#EFF3F0" },
  ],
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning className={`${ui.variable} ${bn.variable} ${bnSerif.variable} ${mono.variable}`}>
      <body>
        <ThemeProvider attribute="data-theme" defaultTheme="dark" enableSystem={false} disableTransitionOnChange>
          <QueryProvider>
            <TooltipProvider delayDuration={150}>{children}</TooltipProvider>
            <Toaster position="bottom-right" />
            <PwaManager />
          </QueryProvider>
        </ThemeProvider>
      </body>
    </html>
  )
}
