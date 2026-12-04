import { Suspense } from "react"

import { SkeletonRows } from "@/components/shared/states"
import { PlannerView } from "@/components/workspace/planner-view"

export const metadata = { title: "Planner workspace" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <PlannerView />
    </Suspense>
  )
}
