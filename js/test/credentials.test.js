import assert from "node:assert/strict";
import { test } from "node:test";

import { InferencePort } from "../dist/index.js";

test("keys and addresses are trimmed, and empty ones fall back to the environment", async () => {
  const sent = [];
  const fetch = async (url, init) => {
    sent.push([url.origin, init.headers.get("authorization")]);
    return Response.json({});
  };
  await new InferencePort({ apiKey: "ipa_live_x\n", baseURL: " https://api.test/ \n", fetch }).account.me();
  process.env.INFERENCEPORT_API_KEY = "from-env";
  try {
    await new InferencePort({ apiKey: "", baseURL: "", fetch }).account.me();
  } finally {
    delete process.env.INFERENCEPORT_API_KEY;
  }
  assert.deepEqual(sent, [["https://api.test", "Bearer ipa_live_x"], ["https://api.inferenceport.ai", "Bearer from-env"]]);
});
