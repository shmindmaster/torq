# Components used in web/

What is installed and used by the screens, where it came from, and what was considered and left out. The shadcn preset is b1YnRGO4O (Nova, Zinc, Blue, Geist, Radix, Lucide); Next.js 16, React 19, Tailwind 4.

## Data and state

| Piece | Used for |
|---|---|
| TanStack Query 5 | All API reads and writes (`lib/api/hooks.ts`). Screens poll with `refetchInterval` (15 to 30 s for lists and charts, faster while a run is active). |
| zod 4 | One lenient (`looseObject`) schema per API area in `lib/api/*.ts`. An unknown field never breaks a screen. A reply that does not match a schema fails a read and is logged for a write. |
| TanStack Table v9 | `components/shared/data-grid.tsx`: search, faceted filters, column visibility, pagination and selection, with filter state in the URL. |
| next-themes | Light and dark theme (`components/theme-provider.tsx`). |

## Shell and shared pieces (written for this app)

`components/shell/` (providers with persona and site, sidebar, topbar, command palette), `components/shared/` (status badge, glossary abbreviations, system badges, page header, loading/empty/error states, data grid). Layout primitives are shadcn `sidebar`, `command` (cmdk), `sheet`, `drawer` (vaul, phone view), `resizable`, `tabs`, `dialog`, `alert-dialog`, `sonner`.

## Charts and numbers

| Piece | Used by |
|---|---|
| `ui/chart` (recharts 3.11) | Value and Analyze charts, and the Overview KPI tiles. |
| `ui/trend-chart`, `ui/composed-chart`, `ui/heatmap-chart`, `ui/sparkline` | Dashboardcn registry components: trends, recommended versus executed, run heatmap, KPI sparklines. |
| `@number-flow/react` | Rolling digits on KPI tiles and the live elapsed timer. |
| `motion` | Step and state transitions on mission control. |
| `diff` | Word diff on Harmonize and the JSON diff on the audit view. |

## Workflows canvas

React Flow (`@xyflow/react`) with React Flow UI parts `base-node`, `node-status-indicator`, `animated-svg-edge` and `zoom-slider`, laid out left to right with `@dagrejs/dagre`. The canvas fits the whole graph on load and re-fits on resize. It is read-only.

## Assistant (AI Elements)

`components/ai-elements/`: `conversation`, `tool`, `confirmation`, `sources`, `suggestion`, `shimmer`, `chain-of-thought`, `checkpoint`, `test-results`, `code-block`. The panel talks to the console's `/api/assistant/*` routes; the `ai` package is used for types only, with no model runtime in the browser.

## Installed with the preset, not used yet

`ui/aspect-ratio`, `button-group`, `combobox`, `context-menu`, `delta-badge`, `direction`, `empty`, `item`, `metric-value`, `pagination`, `toggle-group`. They are small primitives that came with the preset and are kept for the next pass (empty states and list rows will use `empty` and `item`).

## Considered and not used

| Item | Reason |
|---|---|
| `sidebar-15` (left and right sidebars) | The assistant is a sheet opened from the topbar, so a second sidebar added nothing. |
| Tiptap notes editor | No screen needs rich text. Notes and reasons are plain text fields. |
| `@dashboardcn/sankey-chart` | Recommended to executed to reconciled reads clearly as the composed bar and line chart. |
| `@ai-elements/inline-citation`, `prompt-input` | The assistant uses a plain textarea and source chips from `sources`. |
| `@drift-ui/stepper` | Onboarding uses its own step rail inside the wizard component. |
| `@ai-elements/queue`, `task`, `terminal`, `stack-trace` | Mission control uses its own step timeline and notification list; error payloads render in `code-block`. |
| Official `trace`, `message`, `message-scroller`, `bubble`, `attachment`, `questionnaire`, `marker`, `calendar`, `carousel`, `input-otp`, `menubar`, `navigation-menu`, `kpi-card`, `button-edge` | Removed from the scaffold: no screen uses them. |
| Hold-to-approve (spotcheck) | The phone approval is a one-tap action by design. |

## Notes

- The Next.js rewrite of `/api/*` to the console reads `MRO_API_URL` at build time.
- The persona and site selections live in `localStorage`; the UI renders after they are read, so a write is never recorded for the wrong approver.
