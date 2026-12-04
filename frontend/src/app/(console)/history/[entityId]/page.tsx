import type { Metadata } from "next"
import { AuditHistory } from "@/features/remediation/AuditHistory"

export const metadata: Metadata = { title: "History" }
export default function Page() {
  return <AuditHistory />
}
