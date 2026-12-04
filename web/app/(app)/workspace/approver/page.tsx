import { Suspense } from "react"

import { SkeletonRows } from "@/components/shared/states"
import { ApproverView } from "@/components/workspace/approver-view"

export const metadata = { title: "Approver workspace" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <ApproverView />
    </Suspense>
  )
}
