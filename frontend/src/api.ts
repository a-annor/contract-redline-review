import type { RunDetail } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
  }
}

/** One transport function keeps request errors consistent across the workspace. */
export async function request<T>(
  path: string,
  options?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(options?.headers);
    if (!(options?.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    response = await fetch(`/api${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error(
      "We couldn’t connect. Please try again.",
    );
  }
  if (!response.ok) {
    let message = "We couldn’t complete that request. Please try again.";
    try {
      const body = await response.json();
      const detail = body.detail ?? body.message;
      if (response.status < 500 && typeof detail === "string") message = detail;
      else if (response.status < 500 && Array.isArray(detail))
        message = "Please check the information and try again.";
    } catch {
      /* Unexpected server responses use the same plain-language message. */
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  try {
    return (await response.json()) as T;
  } catch {
    throw new Error("We couldn’t load the information. Please try again.");
  }
}

export function send<T>(
  path: string,
  body: unknown,
  method = "POST",
): Promise<T> {
  return request<T>(path, { method, body: JSON.stringify(body) });
}

export type Mutate = (
  path: string,
  body?: Record<string, unknown>,
  method?: string,
) => Promise<RunDetail>;
