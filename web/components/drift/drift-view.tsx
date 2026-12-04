"use client"

import { DriftTable } from "@/components/drift/drift-table"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { driftResponse, type DriftResponse } from "@/lib/api/drift"
import { useApiQuery } from "@/lib/api/hooks"
import { fmtInt } from "@/lib/fmt"

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="flex flex-col gap-1 px-4 py-3">
      <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="text-3xl font-semibold tabular-nums">{value}</div>
      {hint ? <div className="text-xs text-muted-foreground">{hint}</div> : null}
    </div>
  )
}

function Body({ data }: { data: DriftResponse }) {
  const s = data.summary
  return (
    <div className="flex flex-col gap-6">
      <div className="grid grid-cols-2 divide-x rounded-lg border sm:grid-cols-4">
        <Stat label="Compared" value={fmtInt(s.compared)} hint={`Tolerance ${data.tolerance}${data.as_of ? `, as of ${data.as_of}` : ""}`} />
        <Stat label="In agreement" value={fmtInt(s.in_agreement)} />
        <Stat label="Drift" value={fmtInt(s.drift)} hint="Difference above tolerance" />
        <Stat label="SAP quantity absent" value={fmtInt(s.sap_absent)} />
      </div>
      <DriftTable rows={data.rows} />
    </div>
  )
}

export function DriftView() {
  const q = useApiQuery("/drift", driftResponse)
  return (
    <Page
      title="Drift"
      description="SAP and Maximo balances side by side per material and storeroom. A row drifts when the difference is above the policy tolerance. Fixing drift is the reconcile proposal, reached through its link."
    >
      <Query q={q} isEmpty={(d) => d.rows.length === 0} empty={<EmptyPanel title="No balances to compare" hint="Maximo returned no inventory records at a mapped storeroom." />}>
        {(d) => <Body data={d} />}
      </Query>
    </Page>
  )
}
