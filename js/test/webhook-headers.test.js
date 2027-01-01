import assert from "node:assert/strict";
import { test } from "node:test";

import { WebhookError, verifyWebhook } from "../dist/index.js";

test("missing headers are rejected", async () => {
  const now = String(Math.floor(Date.now() / 1000));
  const none = new Headers().get("X-InferencePort-Signature");
  for (const [stamp, signature] of [[null, "sha256=0"], [now, none], [now, undefined], [now, ""]]) {
    await assert.rejects(verifyWebhook("s", stamp, signature, "{}"), WebhookError);
  }
});
