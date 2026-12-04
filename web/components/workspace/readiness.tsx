import { StatusBadge } from "@/components/shared/status-badge"

/** Material readiness colours come from the shared status vocabulary: green is posted, amber pending, red failed. */
const MAP: Record<string, { status: string; label: string }> = {
  green: { status: "ok", label: "Ready" },
  amber: { status: "pending", label: "At risk" },
  red: { status: "failed", label: "Short" },
}

export const READINESS_LABEL: Record<string, string> = { green: "Ready", amber: "At risk", red: "Short" }

export function ReadinessBadge({ value }: { value: string | null | undefined }) {
  const def = MAP[value ?? ""]
  return <StatusBadge status={def?.status ?? "skipped"} label={def?.label ?? "Unknown"} />
}
