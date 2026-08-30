import { ApiError, mapApiError } from "./errors";

export interface RequestOptions extends RequestInit {
  timeoutMs?: number;
}

let requestCounter = 0;

export function nextRequestId(): string {
  requestCounter = (requestCounter + 1) % 1_000_000;
  const rand = Math.random().toString(36).slice(2, 8);
  return `req_${Date.now().toString(36)}_${rand}_${requestCounter}`;
}

/**
 * Single fetch abstraction: request-id, timeout, abort, JSON handling, and
 * normalized error mapping. Every feature request flows through here.
 */
export async function request<T>(
  url: string,
  init: RequestOptions = {},
): Promise<T> {
  const { timeoutMs = 15_000, headers, signal: externalSignal, ...rest } = init;

  const requestId = nextRequestId();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort();
    else externalSignal.addEventListener("abort", onExternalAbort, { once: true });
  }

  try {
    const res = await fetch(url, {
      ...rest,
      headers: {
        Accept: "application/json",
        "X-Request-ID": requestId,
        ...(headers ?? {}),
      },
      signal: controller.signal,
    });

    const text = await res.text();
    let data: unknown = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
    }

    if (!res.ok) {
      throw mapApiError(
        res.status,
        data,
        res.headers.get("x-request-id") ?? requestId,
      );
    }
    return data as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if ((err as Error)?.name === "AbortError") {
      throw new ApiError(0, "REQUEST_ABORTED", "Request was cancelled", requestId, false);
    }
    throw new ApiError(0, "NETWORK_ERROR", "Network error", requestId, true);
  } finally {
    clearTimeout(timeout);
    externalSignal?.removeEventListener("abort", onExternalAbort);
  }
}
