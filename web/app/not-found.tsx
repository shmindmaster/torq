import Link from "next/link"
import { CompassIcon } from "lucide-react"

import { Button } from "@/components/ui/button"

export const metadata = { title: "Page not found" }

export default function NotFound() {
  return (
    <div className="flex min-h-svh items-center justify-center p-6">
      <div className="flex w-full max-w-md flex-col items-center gap-3 rounded-lg border border-dashed px-6 py-12 text-center">
        <CompassIcon className="size-6 text-muted-foreground" />
        <h1 className="text-base font-semibold">Page not found</h1>
        <p className="text-sm text-muted-foreground">There is nothing at this address. It may have moved, or the link may be mistyped.</p>
        <Button asChild size="sm">
          <Link href="/">Go to Overview</Link>
        </Button>
      </div>
    </div>
  )
}
