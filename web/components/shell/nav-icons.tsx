import {
  ActivityIcon, ArrowLeftRightIcon, BellIcon, BoxesIcon, ClipboardListIcon, FactoryIcon, GaugeIcon, GitMergeIcon,
  InboxIcon, LayoutDashboardIcon, ListChecksIcon, PlugIcon, RocketIcon, ScaleIcon, ScrollTextIcon, SettingsIcon, ShieldCheckIcon,
  Table2Icon, TrendingUpIcon, WorkflowIcon, type LucideIcon,
} from "lucide-react"

const MAP: Record<string, LucideIcon> = {
  activity: ActivityIcon,
  "arrow-left-right": ArrowLeftRightIcon,
  bell: BellIcon,
  boxes: BoxesIcon,
  "clipboard-list": ClipboardListIcon,
  factory: FactoryIcon,
  gauge: GaugeIcon,
  "git-merge": GitMergeIcon,
  inbox: InboxIcon,
  "layout-dashboard": LayoutDashboardIcon,
  "list-checks": ListChecksIcon,
  plug: PlugIcon,
  rocket: RocketIcon,
  scale: ScaleIcon,
  "scroll-text": ScrollTextIcon,
  settings: SettingsIcon,
  "shield-check": ShieldCheckIcon,
  "table-2": Table2Icon,
  "trending-up": TrendingUpIcon,
  workflow: WorkflowIcon,
}

export function NavIcon({ name, className }: { name: string; className?: string }) {
  const Icon = MAP[name] ?? InboxIcon
  return <Icon className={className} />
}
