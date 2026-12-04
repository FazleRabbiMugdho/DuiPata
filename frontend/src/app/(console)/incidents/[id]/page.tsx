import type { Metadata } from "next"
import { IncidentShell } from "@/features/platform/IncidentShell"

export const metadata: Metadata = { title: "Incident" }
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  return <IncidentShell id={id} />
}
