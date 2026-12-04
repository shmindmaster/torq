import type { Viewport } from "next"

/** The phone group sits under the root layout (providers, toaster) and has no sidebar or topbar. */
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#09090b" },
  ],
}

export default function PhoneLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-muted/30">
      <div className="mx-auto min-h-dvh w-full max-w-md bg-background pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] sm:border-x">{children}</div>
    </div>
  )
}
