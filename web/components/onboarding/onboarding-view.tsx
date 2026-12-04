"use client"

import * as React from "react"
import { InfoIcon, RocketIcon } from "lucide-react"

import { StepMapping } from "@/components/onboarding/step-mapping"
import { StepMaterials } from "@/components/onboarding/step-materials"
import { StepMaximo } from "@/components/onboarding/step-maximo"
import { StepPolicy } from "@/components/onboarding/step-policy"
import { StepSap } from "@/components/onboarding/step-sap"
import { StepScanSave } from "@/components/onboarding/step-scan-save"
import { Stepper, type StepInfo } from "@/components/onboarding/stepper"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { ApiError } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import {
  onboardingStateSchema,
  type Draft,
  type MaximoTest,
  type OnboardingState,
  type SapTest,
  type SaveResult,
} from "@/lib/api/onboarding"

const STEPS: StepInfo[] = [
  { title: "Connect SAP", hint: "Address, client and a test call" },
  { title: "Connect Maximo", hint: "Address, sites and storerooms" },
  { title: "Map plants", hint: "Storerooms to plants and locations" },
  { title: "Match materials", hint: "Maximo items to SAP materials" },
  { title: "Review policy", hint: "Thresholds and approvers" },
  { title: "Dry run and save", hint: "Findings, value, then save" },
]

function initialDraft(s: OnboardingState): Draft {
  const client = s.connections?.sap?.client
  return {
    connections: {
      sap: {
        base_url: s.connections?.sap?.base_url ?? "",
        client: client === null || client === undefined ? "" : String(client),
        mode: s.connections?.sap?.mode === "real" ? "real" : "mock",
      },
      maximo: { base_url: s.connections?.maximo?.base_url ?? "" },
    },
    mapping: [],
    policy: {},
    material_map: {},
    match_rate: null,
  }
}

function Wizard({ initial }: { initial: OnboardingState }) {
  const [step, setStep] = React.useState(0)
  const [maxStep, setMaxStep] = React.useState(0)
  const [done, setDone] = React.useState<boolean[]>(() => STEPS.map(() => false))
  const [draft, setDraft] = React.useState<Draft>(() => initialDraft(initial))
  const [sap, setSap] = React.useState<SapTest | null>(null)
  const [maximo, setMaximo] = React.useState<MaximoTest | null>(null)
  const [saved, setSaved] = React.useState<SaveResult | null>(null)

  const advance = (from: number) => {
    setDone((d) => d.map((x, i) => (i === from ? true : x)))
    setMaxStep((m) => Math.max(m, from + 1))
    setStep(from + 1)
  }
  const back = (from: number) => () => setStep(Math.max(0, from - 1))
  const doneWithSave = saved !== null ? done.map((x, i) => (i === STEPS.length - 1 ? true : x)) : done

  return (
    <div className="grid gap-8 lg:grid-cols-[17rem_1fr]">
      <aside className="lg:sticky lg:top-6 lg:self-start">
        <Stepper steps={STEPS} current={step} maxReached={maxStep} done={doneWithSave} onGo={setStep} />
      </aside>
      <div className="min-w-0 space-y-4">
        <Alert>
          <InfoIcon className="size-4" />
          <AlertTitle>Nothing is written until you save</AlertTitle>
          <AlertDescription>
            Your answers are held in this page while you work through the steps. The console&apos;s configuration changes only when you press Save in step 6.
          </AlertDescription>
        </Alert>
        <div className="rounded-lg border bg-card p-6">
          <div hidden={step !== 0}>
            <StepSap draft={draft} setDraft={setDraft} result={sap} setResult={setSap} onNext={() => advance(0)} />
          </div>
          <div hidden={step !== 1}>
            <StepMaximo draft={draft} setDraft={setDraft} result={maximo} setResult={setMaximo} onBack={back(1)} onNext={() => advance(1)} />
          </div>
          <div hidden={step !== 2}>
            <StepMapping active={step === 2} draft={draft} setDraft={setDraft} onBack={back(2)} onNext={() => advance(2)} />
          </div>
          <div hidden={step !== 3}>
            <StepMaterials draft={draft} setDraft={setDraft} onBack={back(3)} onNext={() => advance(3)} />
          </div>
          <div hidden={step !== 4}>
            <StepPolicy initial={initial} setDraft={setDraft} onBack={back(4)} onNext={() => advance(4)} />
          </div>
          <div hidden={step !== 5}>
            <StepScanSave draft={draft} saved={saved} setSaved={setSaved} onBack={back(5)} />
          </div>
        </div>
      </div>
    </div>
  )
}

export function OnboardingView() {
  const q = useApiQuery("/onboarding/state", onboardingStateSchema)
  const missing = q.isError && q.error instanceof ApiError && q.error.status === 404
  return (
    <Page
      title="Site onboarding"
      description="Connect SAP and Maximo, map storerooms to plants, match materials, review the approval policy and check the result with a dry run before anything is saved."
    >
      {missing ? (
        <EmptyPanel
          icon={<RocketIcon className="size-6" />}
          title="This console does not have the onboarding routes"
          hint="The onboarding API ships on the onboarding branch of the console and is not in this build. Merge that branch or run the console from it, then reload this page."
        />
      ) : (
        <Query q={q}>{(d) => <Wizard initial={d} />}</Query>
      )}
    </Page>
  )
}
