import { cn } from "@/lib/utils"

/** Standard page frame: title, optional description and actions, then the content. */
export function Page({ title, description, actions, children, className, wide }: {
  title: string
  description?: React.ReactNode
  actions?: React.ReactNode
  children: React.ReactNode
  className?: string
  wide?: boolean
}) {
  return (
    <div className={cn("mx-auto flex w-full flex-col gap-6 px-6 py-6", wide ? "max-w-none" : "max-w-[1600px]", className)}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {description ? <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </div>
  )
}
