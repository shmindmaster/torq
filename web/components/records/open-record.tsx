"use client"

import * as React from "react"
import { useRouter } from "next/navigation"
import { ArrowRightIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

/** Jump to a record by its number. The console has no list route for records, so any known id can be opened here. */
export function OpenRecord({ basePath, placeholder, label }: { basePath: string; placeholder: string; label: string }) {
  const router = useRouter()
  const [value, setValue] = React.useState("")
  function go(e: React.FormEvent) {
    e.preventDefault()
    const id = value.trim()
    if (id) router.push(`${basePath}/${encodeURIComponent(id)}`)
  }
  return (
    <form onSubmit={go} className="flex items-center gap-2" role="search" aria-label={label}>
      <Input value={value} onChange={(e) => setValue(e.target.value)} placeholder={placeholder} aria-label={label} className="w-52 font-mono" />
      <Button type="submit" variant="outline" disabled={!value.trim()}>
        Open
        <ArrowRightIcon data-icon="inline-end" />
      </Button>
    </form>
  )
}
