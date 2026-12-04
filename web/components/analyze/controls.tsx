"use client"

import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"

export type SelectOption = { value: string; label: string; disabled?: boolean }

/** A small label above a native select, used for the pivot builder and filters. */
export function LabeledSelect({
  label,
  value,
  onChange,
  options,
  anyLabel,
  className,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  options: SelectOption[]
  /** When set, adds an empty first option with this text (for optional filters). */
  anyLabel?: string
  className?: string
}) {
  const id = `sel-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-muted-foreground">
        {label}
      </label>
      <NativeSelect id={id} size="sm" className="w-full" value={value} onChange={(e) => onChange(e.target.value)}>
        {anyLabel !== undefined ? <NativeSelectOption value="">{anyLabel}</NativeSelectOption> : null}
        {options.map((o) => (
          <NativeSelectOption key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </NativeSelectOption>
        ))}
      </NativeSelect>
    </div>
  )
}
