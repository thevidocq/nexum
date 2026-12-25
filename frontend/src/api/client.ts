// API client: JSON over fetch, session cookie, CSRF header, typed errors carrying code and request id.

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId: string | null,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

/** The server did not answer, or not now (unreachable, overloaded, restarting): what is already on the page still holds.
 *  Any other error (not found, not allowed) says that it does not. */
export function isPassing(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 0 || e.status === 429 || e.status >= 500);
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

/** The code of an answer that is not the API's: the proxy in front of it while the API restarts, or a limit of its own. */
const codeOf = (status: number) => ([502, 503, 504].includes(status) ? "service_unavailable" : "http_error");

async function request<T>(method: Method, path: string, body?: unknown, extraHeaders: Record<string, string> = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "X-Nexum-Client": "web",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...extraHeaders,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "network_error", "The server cannot be reached.", null);
  }
  const requestId = res.headers.get("x-request-id");
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string; details?: Record<string, unknown>; request_id?: string } })?.error;
    if (res.status === 401 && path !== "/api/v1/auth/me") window.dispatchEvent(new Event("nexum:unauthenticated"));
    throw new ApiError(res.status, err?.code ?? codeOf(res.status), err?.message ?? `HTTP ${res.status}`, err?.request_id ?? requestId, err?.details ?? {});
  }
  return data as T;
}

// Writes on their way, by what they ask for, and the last one asked for each address.
const writing = new Map<string, Promise<unknown>>();
const last = new Map<string, string>();

/** The same write asked again before its answer (a double click faster than the button is disabled) is sent once: both
 *  callers get the one answer. Else the second is refused, or does the thing twice. Not when another write to the same
 *  address came between: a choice changed and changed back (the theme, the queue's view) is sent, or the other one stays. */
function write<T>(method: Method, path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
  const key = JSON.stringify([method, path, body ?? null]);
  const going = last.get(path) === key ? writing.get(key) : undefined;
  if (going) return going as Promise<T>;
  const sent: Promise<T> = request<T>(method, path, body, headers).finally(() => {
    if (writing.get(key) !== sent) return; // sent again since
    writing.delete(key);
    if (last.get(path) === key) last.delete(path);
  });
  writing.set(key, sent);
  last.set(path, key);
  return sent;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => write<T>("POST", path, body ?? {}),
  /** A creating POST that is safe to resend: the server returns the first result for the same key. */
  create: <T>(path: string, body: unknown, idempotencyKey: string) =>
    write<T>("POST", path, body, { "Idempotency-Key": idempotencyKey }),
  patch: <T>(path: string, body: unknown) => write<T>("PATCH", path, body),
  put: <T = void>(path: string, body: unknown) => write<T>("PUT", path, body),
  del: <T = void>(path: string) => write<T>("DELETE", path),
};

/** Report a frontend error (error boundary, failed request) to the server log. Never throws. */
export function reportClientError(kind: string, message: string, requestId?: string | null): void {
  void fetch("/api/v1/client-errors", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Nexum-Client": "web" },
    body: JSON.stringify({ kind, message: message.slice(0, 1000), route: location.pathname, request_id: requestId ?? null, build: __APP_VERSION__ }),
  }).catch(() => undefined);
}
