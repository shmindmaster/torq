import { Suspense } from "react"

import { ProposalsView } from "@/components/proposals/proposals-view"

export const metadata = { title: "Proposals" }

export default function ProposalsPage() {
  // DataGrid reads filters from the URL, which needs a Suspense boundary during prerender.
  return (
    <Suspense>
      <ProposalsView />
    </Suspense>
  )
}
