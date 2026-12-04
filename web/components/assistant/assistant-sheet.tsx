"use client"

import * as React from "react"
import { usePathname } from "next/navigation"
import { ArrowUpIcon, BotIcon, Trash2Icon } from "lucide-react"

import { Conversation, ConversationContent, ConversationScrollButton } from "@/components/ai-elements/conversation"
import { Shimmer } from "@/components/ai-elements/shimmer"
import { Suggestion } from "@/components/ai-elements/suggestion"
import { AnswerView } from "@/components/assistant/answer-view"
import { useApp } from "@/components/shell/providers"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import {
  assistantAnswerSchema,
  assistantStatusSchema,
  assistantSuggestionsSchema,
  contextFromPath,
  type AssistantAnswer,
  type AssistantContext,
  type AssistantDraft,
} from "@/lib/api/assistant"
import { ApiError, apiPost, qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"

const MAX_QUESTION = 2000
const UNAVAILABLE = "The assistant service is not available on this console."

type Msg =
  | { id: number; role: "user"; text: string }
  | { id: number; role: "assistant"; answer: AssistantAnswer }
  | { id: number; role: "error"; text: string }

function isNotFound(e: unknown) {
  return e instanceof ApiError && e.status === 404
}

function errorText(e: unknown): string {
  if (isNotFound(e)) return UNAVAILABLE
  if (e instanceof ApiError && e.message === "too_long") return `That is too long: keep it under ${MAX_QUESTION} characters.`
  if (e instanceof ApiError && e.message === "empty") return "Ask a question about proposals, parts, executions, value or connections."
  return e instanceof Error ? e.message : "The assistant could not answer."
}

function lastContext(messages: Msg[]): AssistantContext {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i]
    if (m.role === "assistant" && m.answer.context) {
      const c = m.answer.context
      const out: AssistantContext = {}
      if (typeof c.proposal === "string" && c.proposal) out.proposal = c.proposal
      if (typeof c.item === "string" && c.item) out.item = c.item
      return out
    }
  }
  return {}
}

export function AssistantSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { actor } = useApp()
  const pathname = usePathname()
  const pageContext = React.useMemo(() => contextFromPath(pathname), [pathname])

  const [messages, setMessages] = React.useState<Msg[]>([])
  const [input, setInput] = React.useState("")
  const [pending, setPending] = React.useState(false)
  const idRef = React.useRef(0)

  const suggestionsQuery = useApiQuery(
    `/assistant/suggestions${qs({ proposal: pageContext.proposal })}`,
    assistantSuggestionsSchema,
    { enabled: open, retry: false }
  )
  const statusQuery = useApiQuery("/assistant/status", assistantStatusSchema, { enabled: open, retry: false })
  const unavailable = isNotFound(suggestionsQuery.error) || isNotFound(statusQuery.error)

  const history = lastContext(messages)
  const context: AssistantContext = pageContext.proposal || pageContext.item ? pageContext : history
  const contextLabel = context.proposal ? `Proposal ${context.proposal}` : context.item ? `Item ${context.item}` : null

  const send = React.useCallback(
    async (raw: string) => {
      const q = raw.trim()
      if (!q || pending) return
      setInput("")
      const userId = ++idRef.current
      setMessages((m) => [...m, { id: userId, role: "user", text: q }])
      setPending(true)
      const ctx: AssistantContext = pageContext.proposal || pageContext.item ? pageContext : lastContext(messages)
      try {
        const answer = await apiPost("/assistant/ask", { question: q, context: ctx }, assistantAnswerSchema)
        const replyId = ++idRef.current
        setMessages((m) => [...m, { id: replyId, role: "assistant", answer }])
      } catch (e) {
        const errId = ++idRef.current
        setMessages((m) => [...m, { id: errId, role: "error", text: errorText(e) }])
      } finally {
        setPending(false)
      }
    },
    [pending, pageContext, messages]
  )

  const updateDraft = React.useCallback((messageId: number, draft: AssistantDraft) => {
    setMessages((all) =>
      all.map((m) =>
        m.id === messageId && m.role === "assistant"
          ? { ...m, answer: { ...m.answer, drafts: (m.answer.drafts ?? []).map((d) => (d.id === draft.id ? draft : d)) } }
          : m
      )
    )
  }, [])

  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id
  const starters = suggestionsQuery.data?.suggestions ?? []

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="gap-0 p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-[640px]">
        <SheetHeader className="border-b pr-12">
          <div className="flex flex-wrap items-center gap-2">
            <SheetTitle>Assistant</SheetTitle>
            {statusQuery.data?.mode ? (
              <Badge variant="outline">{statusQuery.data.mode === "llm" ? "Model-assisted" : "Rule-based"}</Badge>
            ) : null}
            {contextLabel ? <Badge variant="secondary">{contextLabel}</Badge> : null}
          </div>
          <SheetDescription>
            Reads the workspace and cites its sources. Approvals, rejections and scans come back as drafts that you submit.
          </SheetDescription>
        </SheetHeader>

        <Conversation className="min-h-0">
          <ConversationContent>
            {messages.length === 0 ? (
              <div className="flex flex-col items-center gap-4 py-8 text-center">
                <BotIcon className="size-7 text-muted-foreground" />
                {unavailable ? (
                  <div className="flex flex-col gap-1">
                    <div className="text-sm font-medium">Assistant not available</div>
                    <div className="max-w-sm text-sm text-muted-foreground">{UNAVAILABLE}</div>
                  </div>
                ) : (
                  <>
                    <div className="flex flex-col gap-1">
                      <div className="text-sm font-medium">Ask about proposals, parts, executions, value or connections</div>
                      <div className="max-w-sm text-sm text-muted-foreground">{`It only reads. You submit any draft as ${actor}.`}</div>
                    </div>
                    {suggestionsQuery.isPending ? (
                      <div className="flex w-full flex-col gap-2" aria-busy="true" aria-label="Loading">
                        <Skeleton className="h-8 w-full" />
                        <Skeleton className="h-8 w-4/5" />
                        <Skeleton className="h-8 w-3/5" />
                      </div>
                    ) : suggestionsQuery.isError ? (
                      <div className="text-sm text-muted-foreground">{`Suggestions could not be loaded: ${suggestionsQuery.error.message}`}</div>
                    ) : (
                      <div className="flex flex-wrap justify-center gap-2">
                        {starters.map((s) => (
                          <Suggestion key={s} suggestion={s} onClick={send} className="h-auto whitespace-normal px-3 py-1.5 text-left text-xs" />
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            ) : (
              messages.map((m) => {
                if (m.role === "user") {
                  return (
                    <div key={m.id} className="ml-auto max-w-[85%] whitespace-pre-wrap rounded-lg bg-primary px-3 py-2 text-sm text-primary-foreground">
                      {m.text}
                    </div>
                  )
                }
                if (m.role === "error") {
                  return (
                    <div key={m.id} role="alert" className="rounded-lg border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm">
                      {m.text}
                    </div>
                  )
                }
                return (
                  <AnswerView
                    key={m.id}
                    answer={m.answer}
                    showFollowUps={m.id === lastAssistantId && !pending}
                    onDraftChange={(d) => updateDraft(m.id, d)}
                    onAsk={send}
                  />
                )
              })
            )}
            {pending ? (
              <div aria-busy="true" aria-label="Thinking">
                <Shimmer className="text-sm">Looking this up in SAP and Maximo...</Shimmer>
              </div>
            ) : null}
          </ConversationContent>
          <ConversationScrollButton />
        </Conversation>

        <div className="flex flex-col gap-2 border-t p-3">
          <div className="flex items-end gap-2">
            <Textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  void send(input)
                }
              }}
              maxLength={MAX_QUESTION}
              placeholder="Ask about a proposal, part or execution"
              aria-label="Ask the assistant"
              className="max-h-40 min-h-11 resize-none text-sm"
              disabled={unavailable}
              autoFocus
            />
            <Button size="icon" onClick={() => void send(input)} disabled={pending || unavailable || !input.trim()} aria-label="Send">
              <ArrowUpIcon />
            </Button>
          </div>
          <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1.5">
              <Kbd>Enter</Kbd> to send <Kbd>Shift</Kbd>+<Kbd>Enter</Kbd> for a new line
            </span>
            {messages.length > 0 ? (
              <Button variant="ghost" size="xs" onClick={() => setMessages([])} disabled={pending}>
                <Trash2Icon data-icon="inline-start" />
                Clear
              </Button>
            ) : null}
          </div>
        </div>
      </SheetContent>
    </Sheet>
  )
}
