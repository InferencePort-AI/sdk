import { APIError, ConnectionError, InferencePortError, JobFailedError, messageFrom } from "./errors.js";

export const VERSION = "0.1.0";
const DEFAULT_BASE_URL = "https://api.inferenceport.ai";
const TERMINAL = new Set(["completed", "failed", "cancelled", "expired"]);

export interface ClientOptions {
  /** API key or session token. Default: INFERENCEPORT_API_KEY, then IP_API_KEY. */
  apiKey?: string;
  /** Default: INFERENCEPORT_BASE_URL, then https://api.inferenceport.ai */
  baseURL?: string;
  /** Organization slug to bill. Default: INFERENCEPORT_ORG */
  org?: string;
  /** Time allowed for one attempt. Streams only need to start within it. */
  timeoutMs?: number;
  maxRetries?: number;
  defaultHeaders?: Record<string, string>;
  fetch?: typeof fetch;
  /** Allow a long-lived API key in a browser, where anyone using the page can read it. */
  dangerouslyAllowBrowser?: boolean;
}

export interface RequestOptions {
  headers?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
}

export type Params = Record<string, unknown>;

export type FileInput = Blob | Uint8Array | { data: Blob | Uint8Array; filename: string; contentType?: string };

export interface WaitOptions extends RequestOptions {
  intervalMs?: number;
  waitTimeoutMs?: number;
}

/** A file answer: audio, video, ZIP and so on (or JSON when you ask for links). */
export class BinaryResponse {
  readonly contentType: string;
  readonly creditsCharged: number | null;
  constructor(readonly content: Uint8Array, readonly headers: Headers) {
    this.contentType = (headers.get("content-type") ?? "").split(";")[0]!.trim();
    const charged = Number(headers.get("x-payg-credits-charged") ?? NaN);
    this.creditsCharged = Number.isFinite(charged) ? charged : null;
  }
  json(): any {
    return JSON.parse(new TextDecoder().decode(this.content));
  }
}

/** The JSON events of a server-sent event stream. `usage` holds the charge report once it arrives. */
export class Stream implements AsyncIterable<any> {
  usage: any = null;
  constructor(private readonly response: Response, private readonly controller: AbortController) {}

  private async *lines(): AsyncGenerator<string> {
    const reader = this.response.body!.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      for (;;) {
        let chunk: ReadableStreamReadResult<Uint8Array>;
        try {
          chunk = await reader.read();
        } catch (cause) {
          // The caller cancelled: report their reason, as for any aborted request.
          if (this.controller.signal.aborted) throw this.controller.signal.reason;
          throw new ConnectionError("The stream was interrupted.", { cause });
        }
        if (chunk.done) break;
        buffer += decoder.decode(chunk.value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop()!;
        for (const line of lines) yield line.replace(/\r$/, "");
      }
      buffer += decoder.decode();
      if (buffer) yield buffer;
    } finally {
      this.controller.abort();
    }
  }

  /** [event, data] pairs. A last event without its closing blank line still counts. */
  private async *events(): AsyncGenerator<[string, string]> {
    let event = "message";
    let data: string[] = [];
    for await (const line of this.lines()) {
      if (line === "") {
        if (data.length) yield [event, data.join("\n")];
        event = "message";
        data = [];
      } else if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(line.startsWith("data: ") ? 6 : 5));
    }
    if (data.length) yield [event, data.join("\n")];
  }

  async *[Symbol.asyncIterator](): AsyncGenerator<any> {
    for await (const [name, text] of this.events()) {
      if (text === "[DONE]") return;
      let value: any;
      try {
        value = JSON.parse(text);
      } catch {
        continue;
      }
      if (name === "payg-usage") this.usage = value;
      else if (value?.payg_usage && typeof value.payg_usage === "object") this.usage = value.payg_usage;
      else if ((name === "error" || value?.error) && !value?.choices) {
        const body = value && typeof value === "object" ? value : { error: value };
        throw new APIError(0, messageFrom(body, "The stream reported an error"), value);
      } else yield value;
    }
  }

  close(): void {
    this.controller.abort();
  }
}

/** Percent-encode a path parameter, refusing values that would move to another path. */
export function segment(value: string, slashes = false): string {
  const pieces = slashes ? String(value).split("/") : [String(value)];
  if (pieces.some((piece) => piece === "" || piece === "." || piece === "..")) {
    throw new TypeError(`Invalid path parameter: ${JSON.stringify(value)}`);
  }
  return pieces.map(encodeURIComponent).join("/");
}

interface Call extends RequestOptions {
  method: string;
  path: string;
  query?: Params;
  body?: unknown;
  form?: FormData;
  auth?: boolean;
  org?: boolean;
  accept?: string;
}

const env = (...names: string[]): string | undefined => {
  const values = (globalThis as any).process?.env;
  for (const name of names) {
    const value = values?.[name]?.trim();
    if (value) return value;
  }
  return undefined;
};

/** Read Retry-After, which is a number of seconds or an HTTP date. */
function retryAfterSeconds(header: string | null): number | null {
  if (!header?.trim()) return null;
  const number = Number(header);
  const seconds = Number.isNaN(number) ? (Date.parse(header) - Date.now()) / 1000 : number;
  return Number.isFinite(seconds) ? Math.max(seconds, 0) : null;
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    if (signal?.aborted) return reject(signal.reason);
    const timer = setTimeout(done, ms);
    function done() {
      signal?.removeEventListener("abort", aborted);
      resolve();
    }
    function aborted() {
      clearTimeout(timer);
      reject(signal!.reason);
    }
    signal?.addEventListener("abort", aborted, { once: true });
  });

function safeForCredentials(url: string): boolean {
  const { protocol, hostname } = new URL(url);
  return protocol === "https:" || protocol === "wss:" || ["localhost", "127.0.0.1", "[::1]"].includes(hostname);
}

export class Transport {
  readonly baseURL: string;
  readonly org: string | undefined;
  readonly #apiKey: string | undefined;
  readonly #options: ClientOptions;

  constructor(options: ClientOptions = {}) {
    this.#options = options;
    // Empty means not set, as in Python. Keys read from a file often end in a newline.
    this.#apiKey = options.apiKey?.trim() || env("INFERENCEPORT_API_KEY", "IP_API_KEY");
    if (this.#apiKey && /[^\x20-\x7e]/.test(this.#apiKey)) {
      // Checked here because fetch quotes the whole header, key included, in its error.
      throw new InferencePortError("The API key contains a line break or another character that cannot be sent. Copy it again.");
    }
    this.baseURL = (options.baseURL?.trim() || env("INFERENCEPORT_BASE_URL") || DEFAULT_BASE_URL).replace(/\/+$/, "");
    this.org = (options.org ?? env("INFERENCEPORT_ORG"))?.trim().toLowerCase();
    const browser = typeof (globalThis as any).window !== "undefined" && "document" in (globalThis as any).window;
    if (browser && this.#apiKey?.startsWith("ipa_live_") && !options.dangerouslyAllowBrowser) {
      throw new InferencePortError(
        "Refusing to use an API key in a browser, where anyone can read it. " +
          "Pass a session token, or set dangerouslyAllowBrowser.");
    }
  }

  private async send(call: Call): Promise<{ response: Response; controller: AbortController; done: () => void }> {
    if (!call.path.startsWith("/") || call.path.startsWith("//")) throw new TypeError("path must start with a single '/'");
    const url = new URL(this.baseURL + call.path);
    for (const [key, value] of Object.entries(call.query ?? {})) {
      for (const item of Array.isArray(value) ? value : [value]) {
        if (item !== undefined && item !== null) url.searchParams.append(key, String(item));
      }
    }
    const headers = new Headers({ accept: call.accept ?? "application/json" });
    if (typeof (globalThis as any).window === "undefined") headers.set("user-agent", `inferenceport-js/${VERSION}`);
    for (const [k, v] of Object.entries(this.#options.defaultHeaders ?? {})) headers.set(k, v);
    let body: BodyInit | undefined = call.form;
    if (call.body !== undefined) {
      body = JSON.stringify(call.body);
      headers.set("content-type", "application/json");
    }
    if (this.#apiKey) {
      if (!safeForCredentials(url.href)) throw new InferencePortError("Refusing to send a credential over plain HTTP.");
      headers.set("authorization", `Bearer ${this.#apiKey}`);
    } else if (call.auth !== false) {
      throw new InferencePortError("No credential. Pass apiKey or set INFERENCEPORT_API_KEY.");
    }
    if (call.org !== false && this.org) headers.set("x-inferenceport-org", this.org);
    for (const [k, v] of Object.entries(call.headers ?? {})) headers.set(k, v);

    const repeatable = ["GET", "HEAD", "PUT", "DELETE"].includes(call.method) || headers.has("idempotency-key");
    const retries = this.#options.maxRetries ?? 2;
    const doFetch = this.#options.fetch ?? fetch;
    for (let attempt = 0; ; attempt++) {
      const controller = new AbortController();
      const limit = call.timeoutMs ?? this.#options.timeoutMs ?? 300_000;
      const timer = setTimeout(() => controller.abort(new ConnectionError("The request timed out.")), limit);
      const forward = () => controller.abort(call.signal!.reason);
      if (call.signal?.aborted) forward();
      call.signal?.addEventListener("abort", forward, { once: true });
      const done = () => {
        clearTimeout(timer);
        call.signal?.removeEventListener("abort", forward);
      };
      const backoff = Math.min(500 * 2 ** attempt, 8000);
      let response: Response;
      try {
        response = await doFetch(url, { method: call.method, headers, body, signal: controller.signal });
      } catch (cause) {
        done();
        if (call.signal?.aborted) throw cause;
        if (repeatable && attempt < retries) {
          await sleep(backoff, call.signal);
          continue;
        }
        throw new ConnectionError("Could not complete the request.", { cause });
      }
      if (response.ok) return { response, controller, done };

      const text = await response.text().catch(() => "");
      done();
      const retryAfter = retryAfterSeconds(response.headers.get("retry-after"));
      const status = response.status;
      const retry = status === 429 || (status === 503 && retryAfter !== null) ||
        (repeatable && [500, 502, 503, 504].includes(status));
      if (retry && attempt < retries && (retryAfter ?? 0) <= 60) {
        await sleep(retryAfter !== null ? retryAfter * 1000 : backoff, call.signal);
        continue;
      }
      let parsed: any = text.slice(0, 500);
      try {
        parsed = JSON.parse(text);
      } catch {
        /* not JSON */
      }
      throw new APIError(status, messageFrom(parsed, text.slice(0, 500) || response.statusText), parsed,
        response.headers.get("x-request-id"), retryAfter);
    }
  }

  private async bytes(call: Call): Promise<BinaryResponse> {
    const { response, done } = await this.send(call);
    try {
      return new BinaryResponse(new Uint8Array(await response.arrayBuffer()), response.headers);
    } catch (cause) {
      if (call.signal?.aborted) throw call.signal.reason;
      throw new ConnectionError("The response was interrupted.", { cause });
    } finally {
      done();
    }
  }

  private async parse(call: Call): Promise<any> {
    const result = await this.bytes(call);
    if (!result.content.length) return null;
    try {
      return result.json();
    } catch {
      throw new InferencePortError("The server returned a response that is not JSON.");
    }
  }

  /** Call any JSON endpoint, including ones this library has no method for. */
  request<T = any>(method: string, path: string,
    options: RequestOptions & { query?: Params; body?: unknown; auth?: boolean; org?: boolean } = {}): Promise<T> {
    return this.parse({ ...options, method: method.toUpperCase(), path });
  }

  requestBinary(method: string, path: string,
    options: RequestOptions & { query?: Params; body?: unknown; auth?: boolean; org?: boolean } = {}): Promise<BinaryResponse> {
    return this.bytes({ ...options, method: method.toUpperCase(), path, accept: "*/*" });
  }

  async stream(path: string, body: Params, options: RequestOptions & { org?: boolean } = {}): Promise<Stream> {
    const { response, controller, done } = await this.send(
      { ...options, method: "POST", path, body: { ...body, stream: true }, accept: "text/event-stream" });
    // Only the wait for the first byte is timed; the caller's signal keeps working.
    done();
    const { signal } = options;
    if (signal) {
      if (signal.aborted) controller.abort(signal.reason);
      // Removed when the stream ends, so one long-lived signal can serve many streams.
      else signal.addEventListener("abort", () => controller.abort(signal.reason), { once: true, signal: controller.signal });
    }
    return new Stream(response, controller);
  }

  /** POST multipart form data. */
  upload(path: string, files: [string, FileInput][], fields: Params = {},
    options: RequestOptions & { org?: boolean; binary?: boolean } = {}): Promise<any> {
    const form = new FormData();
    for (const [name, value] of Object.entries(fields)) {
      if (value === undefined || value === null) continue;
      form.append(name, typeof value === "object" ? JSON.stringify(value) : String(value));
    }
    for (const [name, file] of files) {
      const plain = file instanceof Blob || file instanceof Uint8Array;
      const data = plain ? file : file.data;
      const type = plain ? undefined : file.contentType;
      const blob = data instanceof Blob && !type ? data : new Blob([data as BlobPart], { type: type ?? "application/octet-stream" });
      const filename = plain ? ((file as { name?: string }).name ?? "upload") : file.filename;
      form.append(name, blob, filename);
    }
    const call: Call = { ...options, method: "POST", path, form };
    return options.binary ? this.bytes({ ...call, accept: "*/*" }) : this.parse(call);
  }

  /** @internal Poll until a job reaches a terminal status. */
  async wait(poll: () => Promise<any>, options: WaitOptions, raiseOnFailed: boolean): Promise<any> {
    const deadline = Date.now() + (options.waitTimeoutMs ?? 30 * 60_000);
    for (;;) {
      const job = await poll();
      if (TERMINAL.has(job?.status)) {
        if (job.status === "failed" && raiseOnFailed) throw new JobFailedError(job);
        return job;
      }
      if (Date.now() >= deadline) throw new InferencePortError(`Timed out waiting for the job (last status: ${job?.status}).`);
      await sleep(options.intervalMs ?? 5000, options.signal);
    }
  }

  /** The WebSocket address of a realtime session (OpenAI Realtime protocol). */
  realtimeURL(model: string): string {
    const url = new URL(this.baseURL + "/v1/realtime");
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    url.searchParams.set("model", model);
    if (this.org) url.searchParams.set("org", this.org);
    return url.href;
  }

  /** Open a realtime session. In a browser, use a session token, never an API key. */
  connectRealtime(model: string): WebSocket {
    const url = this.realtimeURL(model);
    if (!this.#apiKey) throw new InferencePortError("No credential.");
    if (!safeForCredentials(url)) throw new InferencePortError("Refusing to send a credential over plain HTTP.");
    return new WebSocket(url, ["realtime", `openai-insecure-api-key.${this.#apiKey}`]);
  }
}
