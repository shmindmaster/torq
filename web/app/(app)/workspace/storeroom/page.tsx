import { Suspense } from "react"

import { SkeletonRows } from "@/components/shared/states"
import { StoreroomView } from "@/components/workspace/storeroom-view"

export const metadata = { title: "Storeroom workspace" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <StoreroomView />
    </Suspense>
  )
}
