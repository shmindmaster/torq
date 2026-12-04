import { Suspense } from "react"

import { AssetsList } from "@/components/records/assets-list"
import { SkeletonRows } from "@/components/shared/states"

export const metadata = { title: "Assets" }

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6"><SkeletonRows /></div>}>
      <AssetsList />
    </Suspense>
  )
}
