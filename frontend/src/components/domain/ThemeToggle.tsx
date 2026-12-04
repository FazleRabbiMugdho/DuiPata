"use client"

import { Moon, Sun } from "lucide-react"
import { useTheme } from "next-themes"
import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"

export function ThemeToggle() {
  const { theme, resolvedTheme, setTheme } = useTheme()
  const [mounted, setMounted] = useState(false)
  useEffect(() => setMounted(true), [])
  useEffect(() => {
    if (mounted && theme === "system") setTheme("dark")
  }, [mounted, theme, setTheme])
  const dark = !mounted || resolvedTheme !== "light"
  return (
    <Button
      variant="outline"
      size="icon"
      className="size-11 icon-btn border-line bg-surface hover:bg-surface-2 dark:border-line dark:bg-surface dark:hover:bg-surface-2"
      onClick={() => setTheme(dark ? "light" : "dark")}
      aria-label={dark ? "Switch to the light theme" : "Switch to the dark theme"}
    >
      {dark ? <Sun className="size-5" aria-hidden /> : <Moon className="size-5" aria-hidden />}
    </Button>
  )
}
