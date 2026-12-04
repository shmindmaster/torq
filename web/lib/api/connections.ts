import { z } from "zod"

import { loose } from "@/lib/api/core"

const nn = z.number().nullish()
const ns = z.string().nullish()

/* ------------------------------------------------------------------ connectors */

export const capabilityOpSchema = loose({
  name: z.string(),
  group: ns,
  summary: ns,
  params: z.record(z.string(), z.string()).nullish(),
  required: z.array(z.string()).nullish(),
  reversal: ns,
  reverses: z.array(z.string()).nullish(),
  example: z.record(z.string(), z.unknown()).nullish(),
})
export type CapabilityOp = z.infer<typeof capabilityOpSchema>

const sampleSchema = loose({
  request: loose({
    method: ns,
    path: ns,
    headers: z.record(z.string(), z.unknown()).nullish(),
  }).nullish(),
  response: loose({ status: z.union([z.string(), z.number()]).nullish(), body: z.unknown() }).nullish(),
})

export const connectorSchema = loose({
  name: z.string(),
  system: z.string(),
  auth_mode: ns,
  description: ns,
  capabilities: loose({
    triggers: z.array(capabilityOpSchema).nullish(),
    reads: z.array(capabilityOpSchema).nullish(),
    writes: z.array(capabilityOpSchema).nullish(),
    reversals: z.array(capabilityOpSchema).nullish(),
  }).nullish(),
  samples: z.record(z.string(), sampleSchema).nullish(),
  problems: z.array(z.unknown()).nullish(),
})
export type Connector = z.infer<typeof connectorSchema>

export const connectorsSchema = loose({
  connectors: z.array(connectorSchema),
  queue: loose({ queued: nn, done: nn, failed: nn }).nullish(),
  webhook: loose({ path: ns, header: ns }).nullish(),
  mode: z.record(z.string(), z.unknown()).nullish(),
})

export type CapabilityKind = "triggers" | "reads" | "writes" | "reversals"
export const CAPABILITY_KINDS: { key: CapabilityKind; label: string }[] = [
  { key: "triggers", label: "Triggers" },
  { key: "reads", label: "Reads" },
  { key: "writes", label: "Writes" },
  { key: "reversals", label: "Reversals" },
]

export function opsOf(c: Connector, kind: CapabilityKind): CapabilityOp[] {
  return c.capabilities?.[kind] ?? []
}

/* ------------------------------------------------------------------ health */

const connectorError = loose({
  system: ns,
  message_class: ns,
  message_number: z.union([z.string(), z.number()]).nullish(),
  message: ns,
  retryable: z.boolean().nullish(),
  status: z.union([z.string(), z.number()]).nullish(),
  at: ns,
})
export type ConnectorError = z.infer<typeof connectorError>

export const healthSchema = loose({
  health: z.record(
    z.string(),
    loose({
      healthy: z.boolean().nullish(),
      latency_ms: nn,
      detail: ns,
      checked_at: ns,
      last_error: connectorError.nullish(),
    })
  ),
})
export type ConnectorHealth = z.infer<typeof healthSchema>["health"][string]

/* ------------------------------------------------------------------ test call */

export const testResultSchema = loose({
  ok: z.boolean().nullish(),
  connector: ns,
  operation: ns,
  request: z.unknown(),
  latency_ms: nn,
  response: z.unknown(),
  error: z.union([connectorError, z.string()]).nullish(),
})
export type TestResult = z.infer<typeof testResultSchema>

/** One readable message from a test result's `error` (object or string). */
export function testErrorText(e: TestResult["error"]): string {
  if (!e) return ""
  if (typeof e === "string") return e
  const parts = [e.message_class, e.message_number !== undefined && e.message_number !== null ? String(e.message_number) : null]
    .filter(Boolean)
    .join(" ")
  return [parts, e.message].filter(Boolean).join(": ")
}

/* ------------------------------------------------------------------ scan queue */

export const scanQueueSchema = loose({
  summary: loose({ queued: nn, done: nn, failed: nn }).nullish(),
  entries: z
    .array(
      loose({
        id: z.union([z.string(), z.number()]),
        items: z.array(z.string()).nullish(),
        source: ns,
        reason: ns,
        requested_by: ns,
        ref: ns,
        status: ns,
        created_at: ns,
        done_at: ns,
        result: loose({
          proposals: z.array(z.unknown()).nullish(),
          scanned_items: z.array(z.unknown()).nullish(),
        }).nullish(),
      })
    )
    .nullish(),
})
export type ScanEntry = NonNullable<z.infer<typeof scanQueueSchema>["entries"]>[number]

export const drainSchema = loose({
  drained: nn,
  entries: z.array(z.unknown()).nullish(),
})

export type DrainResult = z.infer<typeof drainSchema>

/* ------------------------------------------------------------------ webhook events */

export const webhookEventsSchema = loose({
  events: z.array(
    loose({
      ts: ns,
      eventid: z.union([z.string(), z.number()]).nullish(),
      wonum: ns,
      status: ns,
      outcome: ns,
      scan: z.unknown(),
    })
  ),
})
export type WebhookEvent = z.infer<typeof webhookEventsSchema>["events"][number]

export const simulateSchema = loose({
  queued: z.unknown(),
  scan: loose({
    id: z.union([z.string(), z.number()]).nullish(),
    items: z.array(z.string()).nullish(),
    ref: ns,
    status: ns,
  }).nullish(),
})

export type SimulateResult = z.infer<typeof simulateSchema>

/* ------------------------------------------------------------------ notifications */

export const notificationsSchema = loose({
  drafts: z.array(
    loose({
      id: z.union([z.string(), z.number()]),
      template: ns,
      proposal: ns,
      created_at: ns,
      status: ns,
      sent: z.boolean().nullish(),
      recipients: z.array(z.unknown()).nullish(),
    })
  ),
})
export type NotificationDraft = z.infer<typeof notificationsSchema>["drafts"][number]

/** Recipients can be strings or objects with a name, role or email. */
export function recipientText(r: unknown): string {
  if (typeof r === "string") return r
  if (r && typeof r === "object") {
    const o = r as Record<string, unknown>
    const name = o.name ?? o.role ?? o.email
    if (typeof name === "string") return name
  }
  return ""
}

/* ------------------------------------------------------------------ MCP tools (static, from mcp_server/tools.py) */

export type McpTool = {
  name: string
  kind: "read" | "gated write"
  summary: string
  inputs: { name: string; type: string; note: string }[]
}

/** The tools the Torq MCP server registers, as defined in mcp_server/tools.py. */
export const MCP_TOOLS: McpTool[] = [
  {
    name: "list_proposals",
    kind: "read",
    summary: "List proposals, optionally filtered by status or type.",
    inputs: [
      { name: "status", type: "string", note: "Optional status filter." },
      { name: "type", type: "string", note: "Optional proposal type filter." },
      { name: "limit", type: "integer", note: "1 to 200, default 50." },
    ],
  },
  {
    name: "get_proposal",
    kind: "read",
    summary: "Read one proposal with its evidence and decision history.",
    inputs: [{ name: "proposal_id", type: "string", note: "Required." }],
  },
  {
    name: "material_lookup",
    kind: "read",
    summary: "Look up a material or item by number, description or part number.",
    inputs: [{ name: "query", type: "string", note: "Required." }],
  },
  {
    name: "execution_trace",
    kind: "read",
    summary: "Read the step trace of an execution for a proposal.",
    inputs: [
      { name: "proposal_id", type: "string", note: "Required." },
      { name: "include_http", type: "boolean", note: "Include the HTTP calls. Default false." },
    ],
  },
  {
    name: "value_summary",
    kind: "read",
    summary: "Summarise recommended and executed value.",
    inputs: [],
  },
  {
    name: "connection_health",
    kind: "read",
    summary: "Report the health of every connector.",
    inputs: [],
  },
  {
    name: "request_scan",
    kind: "gated write",
    summary:
      "Queue items for a scan. It only appends to the scan queue: it never scans, approves or executes. A person runs the queue from this page.",
    inputs: [
      { name: "items", type: "string[]", note: "1 to 50 items. Required." },
      { name: "reason", type: "string", note: "Why the scan is requested. Required." },
      { name: "confirm", type: "boolean", note: "Must be true or the call is refused." },
    ],
  },
]

export const MCP_SERVER = {
  name: "mro-parts-agent",
  title: "Torq",
  version: "1.0.0",
  protocol: "2025-06-18",
  transport: "stdio JSON-RPC",
  register: "claude mcp add mro-parts-agent -- python -I <repo>/mcp_server/server.py",
}
