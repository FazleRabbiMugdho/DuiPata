import type { Metadata, Viewport } from "next"
import { JetBrains_Mono, Noto_Sans_Bengali, Public_Sans } from "next/font/google"
import { ThemeProvider } from "next-themes"
import type { ReactNode } from "react"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { QueryProvider } from "@/lib/api/query"
import "@/styles/globals.css"

/** F6 Public Record. next/font self-hosts the files at build time, so judging works with no network. */
const ui = Public_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--nf-ui", display: "swap" })
const bn = Noto_Sans_Bengali({ subsets: ["bengali", "latin"], weight: ["400", "500", "600"], variable: "--nf-bn", display: "swap" })
const mono = JetBrains_Mono({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--nf-mono", display: "swap" })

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
