"use client"

import { useRouter } from "next/navigation"

import { OpenRecord } from "@/components/records/open-record"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { useApiQuery } from "@/lib/api/hooks"
import { plantOfSite, profileSchema, type Profile, type ProfileAsset } from "@/lib/api/settings"

type Row = ProfileAsset & { plantName: string }

const h = gridColumns<Row>()

const columns = h.columns([
  h.accessor((r) => r.tag, { id: "tag", header: "Asset", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.tag}</Mono> }),
  h.accessor((r) => r.description ?? "", { id: "description", header: "Description", cell: ({ row }) => row.original.description || "n/a" }),
  h.accessor((r) => r.unit ?? "", { id: "unit", header: "Unit", cell: ({ row }) => row.original.unit || "n/a" }),
  h.accessor((r) => r.plantName, { id: "plant", header: "Plant", cell: ({ row }) => row.original.plantName || "n/a" }),
  h.accessor((r) => r.site ?? "", { id: "site", header: "Maximo site", cell: ({ row }) => <Mono>{row.original.site ?? "n/a"}</Mono> }),
  h.accessor((r) => r.criticality ?? "", { id: "criticality", header: "Criticality", cell: ({ row }) => <CriticalityBadge value={row.original.criticality} /> }),
])

function toRows(profile: Profile): Row[] {
  return (profile.assets ?? []).map((a) => ({ ...a, plantName: plantOfSite(profile, a.site)?.name ?? "" }))
}

export function AssetsList() {
  const router = useRouter()
  const q = useApiQuery("/profile", profileSchema)
  return (
    <Page
      title="Assets"
      description="Equipment registered at the customer's plants, from the customer profile. Open an asset for its work orders and spare parts."
      actions={<OpenRecord basePath="/records/assets" placeholder="P-207A" label="Open asset by tag" />}
    >
      <Query
        q={q}
        isEmpty={(d) => (d.assets ?? []).length === 0}
        empty={<EmptyPanel title="No assets in the customer profile" hint="GET /api/profile returned no assets." />}
      >
        {(d) => (
          <DataGrid
            data={toRows(d)}
            columns={columns}
            getRowId={(r) => r.tag}
            urlKey="asset"
            searchPlaceholder="Search assets"
            searchText={(r) => `${r.tag} ${r.description ?? ""} ${r.unit ?? ""} ${r.plantName}`}
            facets={[
              { id: "plant", label: "Plant", value: (r) => r.plantName },
              { id: "criticality", label: "Criticality", value: (r) => r.criticality },
              { id: "unit", label: "Unit", value: (r) => r.unit },
            ]}
            initialSort={[{ id: "criticality", desc: false }]}
            onRowClick={(r) => router.push(`/records/assets/${encodeURIComponent(r.tag)}`)}
          />
        )}
      </Query>
    </Page>
  )
}
