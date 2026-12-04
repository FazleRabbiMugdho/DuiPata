"use client"

import { useQuery } from "@tanstack/react-query"
import type { Result } from "@/lib/api/client"

/**
 * Poll a live route and expose React Query loading / error state without mock fallbacks.
 */
export function useLive<T>(
  key: readonly unknown[],
  call: () => Promise<Result<T>>,
  options?: { interval?: number; enabled?: boolean } | number,
) {
  const opts = typeof options === "number" ? { interval: options } : options
  const query = useQuery({
    queryKey: key as unknown[],
    queryFn: async () => (await call()).data,
    refetchInterval: opts?.interval ?? 2000,
    enabled: opts?.enabled ?? true,
    retry: 1,
  })
  return {
    data: query.data,
    isLoading: query.isLoading,
    isError: query.isError,
    error: query.error as Error | null,
  }
}
