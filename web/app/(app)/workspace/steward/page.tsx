import { Suspense } from "react"

import { SkeletonRows } from "@/components/shared/states"
import { StewardView } from "@/components/workspace/steward-view"

export const metadata = { title: "Steward workbench" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <StewardView />
    </Suspense>
  )
}
