import { Suspense } from "react"

import { UsageList } from "@/components/records/usage-list"
import { SkeletonRows } from "@/components/shared/states"

export const metadata = { title: "Inventory usage" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <UsageList />
    </Suspense>
  )
}
