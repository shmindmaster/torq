"use client"

import { AlertTriangleIcon, RefreshCwIcon } from "lucide-react"

import { Button } from "@/components/ui/button"

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="flex min-h-svh items-center justify-center p-6">
      <div role="alert" className="flex w-full max-w-md flex-col items-center gap-3 rounded-lg border border-red-500/30 bg-red-500/5 px-6 py-10 text-center">
        <AlertTriangleIcon className="size-6 text-red-600 dark:text-red-400" />
        <h1 className="text-base font-semibold">Something went wrong</h1>
        <p className="text-sm text-muted-foreground">The page failed to render. Your data is unchanged. Try again, and if it keeps happening, reload the page.</p>
        {error.digest ? <p className="font-mono text-xs text-muted-foreground">{`Reference ${error.digest}`}</p> : null}
        <Button size="sm" variant="outline" onClick={() => reset()}>
          <RefreshCwIcon data-icon="inline-start" />
          Try again
        </Button>
      </div>
    </div>
  )
}
