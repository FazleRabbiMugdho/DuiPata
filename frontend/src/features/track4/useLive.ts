"use client"

import { useQuery } from "@tanstack/react-query"
import type { Result } from "@/lib/api/client"

/**
 * Poll a route and fall back to a typed sample while Tracks 1-3 still answer 501.
 * `sample` stays true whenever the rendered data is not live, so the screen can say so.
 */
export function useLive<T>(
  key: readonly unknown[],
  call: () => Promise<Result<T>>,
  fallback: T,
  interval = 2000,
) {
  const query = useQuery({
    queryKey: key as unknown[],
    queryFn: async () => (await call()).data,
    refetchInterval: interval,
    retry: 1,
  })
  return {
    data: query.data ?? fallback,
    sample: query.isError || query.isPlaceholderData || query.data === undefined,
    error: query.error as Error | null,
  }
}
