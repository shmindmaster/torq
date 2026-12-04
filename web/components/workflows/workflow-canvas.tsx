"use client"

import "@xyflow/react/dist/style.css"

import * as React from "react"
import * as dagre from "@dagrejs/dagre"
import {
  Background,
  BaseEdge,
  Controls,
  EdgeLabelRenderer,
  getBezierPath,
  Handle,
  MarkerType,
  MiniMap,
  Panel,
  Position,
  ReactFlow,
  useReactFlow,
  type Edge,
  type EdgeProps,
  type EdgeTypes,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react"
import {
  BellIcon,
  CircleCheckIcon,
  CogIcon,
  FlagIcon,
  GitBranchIcon,
  ScanSearchIcon,
  ShieldCheckIcon,
  Undo2Icon,
  UserCheckIcon,
  type LucideIcon,
} from "lucide-react"

import { AnimatedSvgEdge } from "@/components/animated-svg-edge"
import { BaseNode } from "@/components/base-node"
import { NodeStatusIndicator, type NodeStatus } from "@/components/node-status-indicator"
import { SystemBadge } from "@/components/shared/system-badge"
import { ZoomSlider } from "@/components/zoom-slider"
import type { SimResult, WfNode, WorkflowDetail, WorkflowMeta } from "@/lib/api/workflows"
import { cn } from "@/lib/utils"

type TypeStyle = { icon: LucideIcon; border: string; color: string; label: string }

const TYPE_STYLE: Record<string, TypeStyle> = {
  trigger: { icon: FlagIcon, border: "border-l-slate-500", color: "#64748b", label: "Trigger" },
  detect: { icon: ScanSearchIcon, border: "border-l-sky-500", color: "#0ea5e9", label: "Detect" },
  gate: { icon: GitBranchIcon, border: "border-l-amber-500", color: "#f59e0b", label: "Gate" },
  approval: { icon: UserCheckIcon, border: "border-l-violet-500", color: "#8b5cf6", label: "Approval" },
  action: { icon: CogIcon, border: "border-l-blue-600", color: "#2563eb", label: "Action" },
  reconcile: { icon: ShieldCheckIcon, border: "border-l-teal-500", color: "#14b8a6", label: "Reconcile" },
  compensation: { icon: Undo2Icon, border: "border-l-red-500", color: "#ef4444", label: "Compensation" },
  notify: { icon: BellIcon, border: "border-l-pink-500", color: "#ec4899", label: "Notify (draft)" },
}
const FALLBACK_STYLE: TypeStyle = { icon: CircleCheckIcon, border: "border-l-border", color: "#94a3b8", label: "Node" }
const styleOf = (type: string) => TYPE_STYLE[type] ?? FALLBACK_STYLE

type WfNodeData = {
  node: WfNode
  system: string | null
  status: NodeStatus
  order: number | null
  dim: boolean
  fail: boolean
}

function WfNodeView({ data }: NodeProps<Node<WfNodeData, "wf">>) {
  const t = styleOf(data.node.type)
  const Icon = t.icon
  const label = data.node.label ?? data.node.id
  return (
    <NodeStatusIndicator status={data.status} variant="border">
      <Handle type="target" position={Position.Left} className="size-1.5! border-0! bg-muted-foreground/50!" />
      <BaseNode className={cn("h-[58px] w-[156px] overflow-hidden border-l-4", t.border, data.dim && "opacity-40", data.fail && "outline-2 outline-dashed outline-offset-2 outline-red-500")} aria-label={`${t.label}: ${label}`}>
        <div className="flex h-full flex-col justify-center gap-0.5 px-2.5">
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Icon className="size-3.5 shrink-0" />
            <span>{t.label}</span>
            {data.system ? <SystemBadge system={data.system} className="py-0 text-[11px]" /> : null}
            {data.order !== null ? (
              <span className="ml-auto flex size-5 items-center justify-center rounded-full bg-primary font-mono text-[11px] font-semibold text-primary-foreground tabular-nums">{data.order}</span>
            ) : null}
          </div>
          <div className="truncate text-[13px] leading-tight font-medium" title={label}>
            {label}
          </div>
        </div>
      </BaseNode>
      <Handle type="source" position={Position.Right} className="size-1.5! border-0! bg-muted-foreground/50!" />
    </NodeStatusIndicator>
  )
}

type WfEdgeData = { d: string | null; lx: number | null; ly: number | null; condition: string; tone: "normal" | "dim" | "fail"; labelOnly: boolean }

const GOOD = new Set(["pass", "approved", "success", "match"])
const BAD_COND = new Set(["fail", "rejected", "failure", "mismatch"])

function WfEdgeView({ id, data, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd }: EdgeProps<Edge<WfEdgeData, "wf">>) {
  const [fallback, fx, fy] = getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition })
  const cond = data?.condition ?? ""
  const lx = data?.lx ?? fx
  const ly = data?.ly ?? fy
  const stroke = data?.tone === "fail" ? "#ef4444" : "var(--muted-foreground)"
  return (
    <>
      {data?.labelOnly ? null : (
        <BaseEdge
          id={id}
          path={data?.d ?? fallback}
          markerEnd={markerEnd}
          style={{ stroke, strokeWidth: 1.4, strokeOpacity: data?.tone === "dim" ? 0.25 : 0.7, strokeDasharray: data?.tone === "fail" ? "5 4" : undefined }}
        />
      )}
      {cond && cond !== "always" ? (
        <EdgeLabelRenderer>
          <span
            className={cn(
              "nodrag nopan pointer-events-none absolute rounded border bg-background px-1 font-mono text-[11px] leading-4",
              GOOD.has(cond) ? "border-emerald-500/50 text-emerald-700 dark:text-emerald-300" : BAD_COND.has(cond) ? "border-red-500/50 text-red-700 dark:text-red-300" : "text-muted-foreground",
              data?.tone === "dim" && "opacity-40"
            )}
            style={{ transform: `translate(-50%, -50%) translate(${lx}px,${ly}px)` }}
          >
            {cond}
          </span>
        </EdgeLabelRenderer>
      ) : null}
    </>
  )
}

const nodeTypes = Object.fromEntries([...Object.keys(TYPE_STYLE), "wf"].map((k) => [k, WfNodeView])) as unknown as NodeTypes
const edgeTypes = { wf: WfEdgeView, "animated-svg": AnimatedSvgEdge } as unknown as EdgeTypes

/** Keeps the whole graph in view when the container is resized. */
function FitOnResize() {
  const rf = useReactFlow()
  React.useEffect(() => {
    const el = document.querySelector<HTMLElement>(".react-flow")
    if (!el || typeof ResizeObserver === "undefined") return
    let timer: ReturnType<typeof setTimeout> | undefined
    const ro = new ResizeObserver(() => {
      clearTimeout(timer)
      timer = setTimeout(() => void rf.fitView({ padding: 0.15, minZoom: 0.4, maxZoom: 1 }), 120)
    })
    ro.observe(el)
    // Fit again once layout and node measurement have settled.
    const settle = setTimeout(() => void rf.fitView({ padding: 0.15, minZoom: 0.4, maxZoom: 1 }), 400)
    return () => {
      clearTimeout(settle)
      clearTimeout(timer)
      ro.disconnect()
    }
  }, [rf])
  return null
}

export function WorkflowCanvas({
  detail,
  meta,
  result,
  failNodes,
  selected,
  onSelect,
}: {
  detail: WorkflowDetail
  meta: WorkflowMeta | undefined
  /** The simulated result to highlight, when it ran through this workflow. */
  result: SimResult | null
  failNodes: string[]
  selected: string | null
  onSelect: (id: string) => void
}) {
  const wf = detail.workflow
  const layout = detail.layout

  const { nodes, edges } = React.useMemo(() => {
    const order = new Map<string, number>()
    const cond = new Map<string, string | null | undefined>()
    result?.steps.forEach((s, i) => {
      if (!order.has(s.node)) order.set(s.node, i + 1)
      cond.set(s.node, s.condition)
    })
    const byId = new Map(wf.nodes.map((n) => [n.id, n]))
    const lookup = result ? new Set((result.edges ?? []).map((e) => `${e[0]}>${e[1]}`)) : null

    // Left-to-right layout so a 20-node workflow reads at a legible zoom on a wide screen.
    const g = new dagre.graphlib.Graph()
    g.setGraph({ rankdir: "LR", ranksep: 44, nodesep: 20, marginx: 10, marginy: 10 })
    g.setDefaultEdgeLabel(() => ({}))
    wf.nodes.forEach((n) => g.setNode(n.id, { width: 156, height: 58 }))
    wf.edges.forEach((e) => {
      if (byId.has(e.from) && byId.has(e.to)) g.setEdge(e.from, e.to)
    })
    dagre.layout(g)

    const nodes: Node[] = wf.nodes.map((n, i) => {
      const gp = g.node(n.id)
      const pos = gp ? { x: gp.x - 78, y: gp.y - 29 } : undefined
      const onPath = order.has(n.id)
      let status: NodeStatus = "initial"
      if (onPath) status = n.type === "compensation" || cond.get(n.id) === "failure" || cond.get(n.id) === "mismatch" ? "error" : "success"
      const action = typeof n.action === "string" ? n.action : null
      const system = n.type === "action" && action ? (meta?.actions?.[action]?.system ?? null) : null
      const known = n.type in TYPE_STYLE
      const data: WfNodeData = { node: n, system, status, order: order.get(n.id) ?? null, dim: !!result && !onPath, fail: failNodes.includes(n.id) }
      return {
        id: n.id,
        type: known ? n.type : "wf",
        position: pos ? { x: pos.x, y: pos.y } : { x: (i % 4) * 220, y: Math.floor(i / 4) * 100 },
        data,
        selected: selected === n.id,
        draggable: false,
        connectable: false,
      }
    })

    const edges: Edge[] = []
    const laid: { from: string; to: string; condition?: string | null; d?: string | null; lx?: number | null; ly?: number | null }[] =
      layout?.edges ?? wf.edges.map((e) => ({ from: e.from, to: e.to, condition: e.condition }))
    laid.forEach((e, i) => {
      const c = e.condition ?? ""
      const hot = !!lookup?.has(`${e.from}>${e.to}`) && (cond.get(e.from) === undefined || cond.get(e.from) === null || cond.get(e.from) === c)
      const toComp = byId.get(e.to)?.type === "compensation" || byId.get(e.from)?.type === "compensation"
      const fail = BAD_COND.has(c)
      const base = { lx: null, ly: null, condition: c }
      const key = `${e.from}>${e.to}:${c}:${i}`
      if (hot) {
        edges.push({
          id: `${key}:anim`,
          source: e.from,
          target: e.to,
          type: "animated-svg",
          data: { duration: 2.2, shape: "circle", path: "smoothstep" },
          style: { stroke: toComp ? "#ef4444" : "#2563eb", strokeWidth: 2.6 },
          markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: toComp ? "#ef4444" : "#2563eb" },
          zIndex: 5,
        })
        edges.push({ id: `${key}:label`, source: e.from, target: e.to, type: "wf", data: { ...base, d: null, tone: "normal", labelOnly: true }, zIndex: 6 })
      } else {
        edges.push({
          id: key,
          source: e.from,
          target: e.to,
          type: "wf",
          data: { ...base, d: null, tone: result ? "dim" : fail ? "fail" : "normal", labelOnly: false },
          markerEnd: { type: MarkerType.ArrowClosed, width: 12, height: 12, color: fail && !result ? "#ef4444" : "#94a3b8" },
        })
      }
    })
    return { nodes, edges }
  }, [wf, layout, meta, result, failNodes, selected])

  if (!layout) {
    return <div className="flex h-full items-center justify-center text-sm text-muted-foreground">The console returned no layout for this workflow.</div>
  }

  return (
    <ReactFlow
      key={wf.id}
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      fitView
      fitViewOptions={{ padding: 0.15, minZoom: 0.4, maxZoom: 1 }}
      minZoom={0.25}
      maxZoom={1.6}
      nodesDraggable={false}
      nodesConnectable={false}
      onNodeClick={(_, n) => onSelect(n.id)}
    >
      <FitOnResize />
      <Background gap={20} />
      <MiniMap pannable zoomable nodeColor={(n) => styleOf(String(n.type)).color} className="bg-background!" />
      <Controls showInteractive={false} position="top-right" />
      <ZoomSlider position="bottom-left" />
      <Panel position="top-left" className="m-2 flex max-w-[70%] flex-wrap gap-1.5 rounded-md border bg-background/90 p-1.5 backdrop-blur-sm">
        {Object.entries(TYPE_STYLE).map(([k, t]) => (
          <span key={k} className="flex items-center gap-1 text-xs text-muted-foreground">
            <span className="size-2.5 rounded-sm" style={{ background: t.color }} />
            {t.label}
          </span>
        ))}
      </Panel>
    </ReactFlow>
  )
}
