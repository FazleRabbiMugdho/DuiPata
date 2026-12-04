/** Everything is stored in UTC and displayed in BST (UTC+6, Asia/Dhaka). */
const TZ = "Asia/Dhaka"

const clock = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
})
const full = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ, day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
})

export function toDate(iso: string | Date): Date {
  return iso instanceof Date ? iso : new Date(iso)
}

/** "02:05:00 BST" */
export function bst(iso: string | Date): string {
  return `${clock.format(toDate(iso))} BST`
}

/** "03 Dec 2026, 02:05:00 BST" (goes in the title attribute) */
export function bstFull(iso: string | Date): string {
  return `${full.format(toDate(iso))} BST`
}

export function minutesAgo(iso: string | Date, now: Date = new Date()): number {
  return Math.max(0, Math.round((now.getTime() - toDate(iso).getTime()) / 60000))
}
