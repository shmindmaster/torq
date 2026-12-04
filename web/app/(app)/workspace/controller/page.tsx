import { Suspense } from "react"

import { SkeletonRows } from "@/components/shared/states"
import { ControllerView } from "@/components/workspace/controller-view"

export const metadata = { title: "Controller view" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <ControllerView />
    </Suspense>
  )
}
