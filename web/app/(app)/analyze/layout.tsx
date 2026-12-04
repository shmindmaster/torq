import { AnalyzeNav } from "@/components/analyze/analyze-nav"

export default function AnalyzeLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <AnalyzeNav />
      {children}
    </>
  )
}
