import { z } from "zod"

/** Error raised for any failed API call: HTTP errors carry the console's `{"error": "..."}` message. */
export class ApiError extends Error {
  status: number
  path: string
  constructor(message: string, status: number, path: string) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.path = path
  }
}

async function request<T>(
  method: "GET" | "POST",
  path: string,
  schema: z.ZodType<T>,
  body?: unknown,
  signal?: AbortSignal
): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e
    throw new ApiError("The console is not reachable. Check that it is running.", 0, path)
  }
  const text = await res.text()
  let json: unknown = null
  try {
    json = text ? JSON.parse(text) : null
  } catch {
    json = null
  }
  if (!res.ok) {
    // Behind the Next rewrite a down console answers 500/502/503/504 with an empty or non-JSON body.
    const noJsonBody = json === null || typeof json !== "object"
    if ([500, 502, 503, 504].includes(res.status) && noJsonBody) {
      throw new ApiError("The console is not reachable. Check that it is running.", res.status, path)
    }
    const msg =
      json && typeof json === "object" && "error" in json
        ? String((json as { error: unknown }).error)
        : `Request failed (${res.status})`
    throw new ApiError(msg, res.status, path)
  }
  const parsed = schema.safeParse(json)
  if (!parsed.success) {
    // A write already happened: report success, so callers still run their invalidation, and flag the mismatch.
    if (method === "POST") {
      console.warn(`Response from ${path} did not match its schema`, parsed.error.issues)
      return json as T
    }
    throw new ApiError(`Unexpected response shape from ${path}`, res.status, path)
  }
  return parsed.data
}

/** GET /api<path>. `path` starts with a slash and excludes the /api prefix. */
export function apiGet<T>(path: string, schema: z.ZodType<T>, signal?: AbortSignal) {
  return request("GET", path, schema, undefined, signal)
}

/** POST /api<path> with a JSON body. */
export function apiPost<T>(path: string, body: unknown, schema: z.ZodType<T>) {
  return request("POST", path, schema, body ?? {})
}

/** Build a query string, skipping empty values. */
export function qs(params: Record<string, string | number | boolean | null | undefined>) {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue
    u.set(k, String(v))
  }
  const s = u.toString()
  return s ? `?${s}` : ""
}

/** Schema that accepts any JSON; use only where the shape is genuinely free-form (payloads, diffs). */
export const anyJson = z.any()
export const loose = z.looseObject

export const num = z.number()
export const str = z.string()
