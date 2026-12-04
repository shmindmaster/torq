import Link from "next/link"
import { CompassIcon } from "lucide-react"

import { EmptyPanel } from "@/components/shared/states"
import { Page } from "@/components/shared/page-header"
import { Button } from "@/components/ui/button"

export const metadata = { title: "Not found" }

export default function AppNotFound() {
  return (
    <Page title="Not found" description="There is no record or page at this address.">
      <EmptyPanel
        className="mx-auto w-full max-w-xl"
        icon={<CompassIcon className="size-6" />}
        title="Nothing here"
        hint="The proposal, record or page may not exist on this console, or the link may be mistyped."
        action={
          <Button asChild size="sm" variant="outline">
            <Link href="/proposals">Open proposals</Link>
          </Button>
        }
      />
    </Page>
  )
}
