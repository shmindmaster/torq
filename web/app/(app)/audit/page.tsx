import { Suspense } from "react"

import { AuditView } from "@/components/audit/audit-view"

export const metadata = { title: "Audit" }

export default function AuditPage() {
  // The grid and the proposal filter read the URL, which needs a Suspense boundary during prerender.
  return (
    <Suspense>
      <AuditView />
    </Suspense>
  )
}
