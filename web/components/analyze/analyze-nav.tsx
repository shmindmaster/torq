"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"

import { cn } from "@/lib/utils"

const TABS = [
  { href: "/analyze/performance", label: "Performance" },
  { href: "/analyze/breakdown", label: "Breakdown" },
  { href: "/analyze/runs", label: "Runs" },
  { href: "/analyze/alerts", label: "Alerts" },
]

export function AnalyzeNav() {
  const pathname = usePathname() ?? ""
  return (
    <nav aria-label="Analyze sections" className="border-b bg-background px-6">
      <div className="mx-auto flex max-w-[1600px] items-center gap-1">
        {TABS.map((t) => {
          const active = pathname === t.href || pathname.startsWith(`${t.href}/`)
          return (
            <Link
              key={t.href}
              href={t.href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "-mb-px border-b-2 px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                active
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              )}
            >
              {t.label}
            </Link>
          )
        })}
      </div>
    </nav>
  )
}
