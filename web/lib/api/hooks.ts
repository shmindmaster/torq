"use client"

import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
  type UseQueryOptions,
} from "@tanstack/react-query"
import type { z } from "zod"

import { apiGet, apiPost } from "./core"

type Opts<T> = Omit<UseQueryOptions<T, Error, T, QueryKey>, "queryKey" | "queryFn">

/** GET query. `key` is the cache key (usually the path); pass `refetchInterval` for polling. */
export function useApiQuery<T>(path: string, schema: z.ZodType<T>, opts: Opts<T> = {}) {
  return useQuery<T, Error, T, QueryKey>({
    queryKey: ["api", path],
    queryFn: ({ signal }) => apiGet(path, schema, signal),
    refetchIntervalInBackground: false,
    ...opts,
  })
}

/** POST mutation that invalidates every query whose path starts with one of `invalidate`. */
export function useApiMutation<TBody, TResult>(
  pathOf: string | ((body: TBody) => string),
  schema: z.ZodType<TResult>,
  invalidate: string[] = []
) {
  const qc = useQueryClient()
  return useMutation<TResult, Error, TBody>({
    mutationFn: (body) => apiPost(typeof pathOf === "function" ? pathOf(body) : pathOf, body, schema),
    onSuccess: () => {
      for (const prefix of invalidate) {
        qc.invalidateQueries({
          predicate: (q) => typeof q.queryKey[1] === "string" && (q.queryKey[1] as string).startsWith(prefix),
        })
      }
    },
  })
}
