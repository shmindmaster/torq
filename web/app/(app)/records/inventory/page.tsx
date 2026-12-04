import { Suspense } from "react"

import { InventoryList } from "@/components/records/inventory-list"
import { SkeletonRows } from "@/components/shared/states"

export const metadata = { title: "Inventory" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <InventoryList />
    </Suspense>
  )
}
