const SENSITIVE = /pass(word)?|secret|token|api[-_]?key|authorization|cookie|credential/i

function maskValue(s: string): string {
  return s.length <= 4 ? "****" : `****${s.slice(-4)}`
}

/** Copy of a payload with every credential-looking value masked to its last four characters. */
export function maskDeep(value: unknown, key = ""): unknown {
  if (value !== null && typeof value !== "object" && SENSITIVE.test(key)) return maskValue(String(value))
  if (Array.isArray(value)) return value.map((x) => maskDeep(x, key))
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value as Record<string, unknown>).map(([k, v]) => [k, maskDeep(v, k)]))
  }
  return value
}
