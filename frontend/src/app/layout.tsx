import type { Metadata, Viewport } from "next"
import localFont from "next/font/local"
import { ThemeProvider } from "next-themes"
import type { ReactNode } from "react"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { QueryProvider } from "@/lib/api/query"
import "@/styles/globals.css"

/** F6 Public Record, committed as woff2 in ./fonts (scripts/fetch-fonts.mjs refreshes them): the build and the demo need no network. */
const ui = localFont({ src: [{ path: "./fonts/public-sans-latin.woff2", weight: "100 900", style: "normal" }], variable: "--nf-ui", display: "swap" })
const bn = localFont({ src: [{ path: "./fonts/noto-sans-bengali-bengali.woff2", weight: "100 900", style: "normal" }], variable: "--nf-bn", display: "swap" })
const mono = localFont({ src: [{ path: "./fonts/jetbrains-mono-latin.woff2", weight: "100 800", style: "normal" }], variable: "--nf-mono", display: "swap" })

export const metadata: Metadata = {
  title: { default: "DuiPata", template: "%s · DuiPata" },
  description: "A bounded AI incident commander. The sardar works; the owner decides.",
  icons: { icon: "/dp/icons/favicon.svg" },
}
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0B1210" }

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning className={`${ui.variable} ${bn.variable} ${mono.variable}`}>
      <body>
        <ThemeProvider attribute="data-theme" defaultTheme="dark" enableSystem={false} disableTransitionOnChange>
          <QueryProvider>
            <TooltipProvider delayDuration={150}>{children}</TooltipProvider>
            <Toaster position="bottom-right" />
          </QueryProvider>
        </ThemeProvider>
      </body>
    </html>
  )
}
