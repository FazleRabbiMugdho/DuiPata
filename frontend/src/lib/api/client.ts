import createClient, { type Middleware } from "openapi-fetch"
import type { paths } from "./schema"
import { useStore } from "@/store"

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8080"

export type ErrorBody = { error: string; message: string; detail: Record<string, unknown> }

/** Every non-2xx answer is {error, message, detail} (§12). */
export class ApiError extends Error {
  constructor(
    public status: number,
    public error: string,
    message: string,
    public detail: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = "ApiError"
  }
}

/** The role and actor go on every request, so the server can answer 403 FORBIDDEN naming the required role. */
const identity: Middleware = {
  onRequest({ request }) {
    const { role, actor } = useStore.getState()
    request.headers.set("X-DuiPata-Role", role)
    request.headers.set("X-DuiPata-Actor", actor)
    return request
  },
}

export const api = createClient<paths>({ baseUrl: API_BASE })
api.use(identity)

export type Result<T> = { data: T; replayed: boolean }

/** Await an openapi-fetch call; throw ApiError on failure; surface the Idempotent-Replay header as `replayed`. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<Result<T>> {
  const { data, error, response } = await call
  if (!response.ok || error !== undefined) {
    const body = (error ?? {}) as Partial<ErrorBody>
    throw new ApiError(
      response.status,
      body.error ?? "HTTP_ERROR",
      body.message ?? `${response.status} ${response.statusText}`,
      body.detail ?? {},
    )
  }
  return { data: data as T, replayed: response.headers.get("Idempotent-Replay") === "true" }
}
