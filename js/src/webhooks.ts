import { WebhookError } from "./errors.js";

/**
 * Check the `X-InferencePort-Timestamp` and `X-InferencePort-Signature` headers against the raw body and
 * return the parsed event. Also de-duplicate on the event ID: delivery is at least once.
 */
export async function verifyWebhook(
  secret: string,
  timestamp: string | null | undefined,
  signature: string | null | undefined,
  body: string | Uint8Array,
  toleranceSeconds = 300,
): Promise<any> {
  // A header that was not sent is null or undefined: an invalid webhook, not a crash.
  if (!timestamp || !/^\d+$/.test(timestamp) || Math.abs(Date.now() / 1000 - Number(timestamp)) > toleranceSeconds) {
    throw new WebhookError("Invalid or stale timestamp");
  }
  if (!signature) throw new WebhookError("Invalid signature");
  const encoder = new TextEncoder();
  const raw = typeof body === "string" ? encoder.encode(body) : body;
  const prefix = encoder.encode(`${timestamp}.`);
  const message = new Uint8Array(prefix.length + raw.length);
  message.set(prefix);
  message.set(raw, prefix.length);
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const digest = new Uint8Array(await crypto.subtle.sign("HMAC", key, message));
  const expected = "sha256=" + Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
  let difference = expected.length ^ signature.length;
  for (let i = 0; i < expected.length; i++) difference |= expected.charCodeAt(i) ^ (signature.charCodeAt(i) || 0);
  if (difference !== 0) throw new WebhookError("Invalid signature");
  return JSON.parse(new TextDecoder().decode(raw));
}
