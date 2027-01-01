import type { ClientOptions } from "./core.js";
import { Resources } from "./resources.js";

export { BinaryResponse, Stream, VERSION } from "./core.js";
export type { ClientOptions, FileInput, Params, RequestOptions, WaitOptions } from "./core.js";
export * from "./errors.js";
export { verifyWebhook } from "./webhooks.js";

/**
 * Client for the InferencePort API.
 *
 * ```ts
 * const client = new InferencePort(); // reads INFERENCEPORT_API_KEY
 * await client.chat.create({ model: "lightning", messages: [{ role: "user", content: "Hi" }] });
 * ```
 */
export class InferencePort extends Resources {
  constructor(options: ClientOptions = {}) {
    super(options);
  }
}

export default InferencePort;
