import { Suspense } from "react"

import { WorkOrdersList } from "@/components/records/work-orders-list"
import { SkeletonRows } from "@/components/shared/states"

export const metadata = { title: "Work orders" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <WorkOrdersList />
    </Suspense>
  )
}
