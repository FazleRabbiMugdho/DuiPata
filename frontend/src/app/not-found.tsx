import Link from "next/link"
import { EmptyState } from "@/components/domain/EmptyState"
import { Voice } from "@/components/domain/Voice"

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center px-4 py-12">
      <h1 className="mb-4 text-2xl font-semibold"><Voice tone="refusal">404.</Voice> <Voice tone="human">That row is not on this estate.</Voice></h1>
      <EmptyState title="Page not found" next="Check the address, or go back to the command center.">
        <Link href="/" className="inline-flex min-h-11 items-center rounded-md bg-brand px-4 font-medium text-on-brand no-underline">Command center</Link>
      </EmptyState>
    </main>
  )
}
