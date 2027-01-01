/** Base class for every error this library raises. */
export class InferencePortError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options);
    this.name = new.target.name;
  }
}

/** The server could not be reached, or the connection dropped. */
export class ConnectionError extends InferencePortError {}

/** The server answered with an error. */
export class APIError extends InferencePortError {
  constructor(
    readonly status: number,
    message: string,
    readonly body?: unknown,
    readonly requestId: string | null = null,
    readonly retryAfter: number | null = null,
  ) {
    super(status ? `${status}: ${message}` : message);
  }
}

/** A video, 3D or audio job finished as failed. `job` is the last answer. */
export class JobFailedError extends InferencePortError {
  constructor(readonly job: any) {
    super(`Job failed: ${messageFrom({ error: job?.error }, "unknown error")}`);
  }
}

/** A webhook had a bad signature or a stale timestamp. */
export class WebhookError extends InferencePortError {}

export function messageFrom(body: any, fallback: string): string {
  for (const key of ["detail", "error", "message"]) {
    const value = body?.[key];
    if (typeof value === "string" && value) return value;
    if (Array.isArray(value) && value.length) return value.map((item) => item?.msg ?? (typeof item === "string" ? item : JSON.stringify(item))).join("; ");
    if (value && typeof value.message === "string" && value.message) return value.message;
  }
  return fallback;
}
