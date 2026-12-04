"use client"

import { ErrorPanel } from "@/components/shared/states"
import { Page } from "@/components/shared/page-header"

export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <Page title="Something went wrong" description="This screen failed to render. The rest of the app is unaffected.">
      <ErrorPanel error={new Error(error.digest ? `${error.message} (reference ${error.digest})` : error.message)} onRetry={() => reset()} className="mx-auto w-full max-w-xl" />
    </Page>
  )
}
