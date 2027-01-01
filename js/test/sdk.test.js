// Runs against conformance/server.py, on the compiled library.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHmac, randomUUID } from "node:crypto";
import { once } from "node:events";
import { createServer } from "node:net";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

import { APIError, InferencePort, InferencePortError, JobFailedError, WebhookError, verifyWebhook } from "../dist/index.js";

let mock;
let baseURL;
const names = ["INFERENCEPORT_API_KEY", "IP_API_KEY", "INFERENCEPORT_BASE_URL", "INFERENCEPORT_ORG"];

before(async () => {
  for (const name of names) delete process.env[name];
  const probe = createServer().listen(0, "127.0.0.1");
  await once(probe, "listening");
  const { port } = probe.address();
  probe.close();
  const script = fileURLToPath(new URL("../../conformance/server.py", import.meta.url));
  const python = process.platform === "win32" ? "python" : "python3";
  mock = spawn(python, [script, "--port", String(port)], { stdio: ["ignore", "pipe", "inherit"] });
  await once(mock.stdout, "data");
  baseURL = `http://127.0.0.1:${port}`;
});

after(() => mock.kill());

const client = (options = {}) =>
  new InferencePort({ apiKey: "ipa_live_test", baseURL, defaultHeaders: { "x-test-run": randomUUID() }, ...options });
const collect = async (stream) => {
  const out = [];
  for await (const event of stream) out.push(event);
  return out;
};

test("json body, auth and organization", async () => {
  const out = await client({ org: "Acme" }).images.generate({ prompt: "a tree" });
  assert.deepEqual([out.method, out.path, out.json], ["POST", "/v1/images/generations", { prompt: "a tree" }]);
  assert.equal(out.authorization, "Bearer ipa_live_test");
  assert.equal(out.org, "acme");
  assert.equal((await client({ org: "acme" }).apiKeys.list()).org, null);
});

test("path and query encoding", async () => {
  const c = client();
  assert.equal((await c.sparkboxes.get("a b?c#d")).path, "/v1/sparkboxes/a%20b%3Fc%23d");
  assert.equal((await c.sparkboxes.get("a/b")).path, "/v1/sparkboxes/a%2Fb");
  assert.equal((await c.deployments.modelStatus("org/model")).path, "/v1/deploy/model-status/org/model");
  assert.deepEqual((await c.account.ledger({ limit: 5 })).query, { limit: "5" });
  for (const bad of ["..", "", "."]) assert.throws(() => c.sparkboxes.get(bad), TypeError);
});

test("errors", async () => {
  await assert.rejects(client().files.get("err-402"), (error) => {
    assert.ok(error instanceof APIError);
    assert.deepEqual([error.status, error.requestId], [402, "req_test"]);
    assert.match(error.message, /Not enough credits/);
    return true;
  });
  await assert.rejects(client().files.get("err-openai"), /bad file/);
});

test("retries", async () => {
  const c = client();
  assert.equal((await c.files.get("flaky-503")).attempts, 3);
  assert.equal((await c.batches.cancel("flaky-429", {})).attempts, 3);
  await assert.rejects(c.batches.cancel("flaky-500", {}), APIError);
  const again = await c.request("POST", "/v1/batches/flaky-502/cancel", { headers: { "Idempotency-Key": "k1" } });
  assert.equal(again.attempts, 3);
});

test("streaming", async () => {
  const stream = await client().chat.stream({ model: "lightning", messages: [] });
  const chunks = await collect(stream);
  assert.equal(chunks.map((c) => c.choices[0].delta.content).join(""), "Hello \u4e16\u754c");
  assert.deepEqual(stream.usage, { payg_credits_charged: 0.5 });
  await assert.rejects(collect(await client().responses.stream({ model: "stream-error" })), /provider failed/);
});

test("binary and redirects", async () => {
  const audio = await client().audio.speech({ input: "hi" });
  assert.deepEqual([...audio.content.slice(0, 3)], [73, 68, 51]);
  assert.deepEqual([audio.contentType, audio.creditsCharged], ["audio/mpeg", 0.25]);
  const video = await client().videos.content("redirect");
  assert.equal(new TextDecoder().decode(video.content), "clean");
});

test("jobs", async () => {
  const c = client();
  assert.equal((await c.videos.wait("job-ok", { intervalMs: 5 })).attempts, 3);
  assert.equal((await c.threeD.wait("job-ok", { intervalMs: 5 })).status, "completed");
  assert.equal((await c.batches.wait("job-fail", { intervalMs: 5 })).status, "failed");
  await assert.rejects(c.audio.waitJob("job-fail", { intervalMs: 5 }), JobFailedError);
});

test("multipart", async () => {
  const out = await client().audio.transcribe({ data: new Uint8Array([0, 255, 97]), filename: "talk.mp3" },
    { model: "whisper-large-v3" });
  const parts = Object.fromEntries(out.parts.map((part) => [part.name, part]));
  assert.equal(parts.file.filename, "talk.mp3");
  assert.deepEqual([...Buffer.from(parts.file.data, "base64")], [0, 255, 97]);
  assert.equal(Buffer.from(parts.model.data, "base64").toString(), "whisper-large-v3");
});

test("credentials", async () => {
  const anonymous = new InferencePort({ baseURL });
  await assert.rejects(anonymous.account.me(), InferencePortError);
  assert.equal((await anonymous.models.list()).authorization, null);
  await assert.rejects(new InferencePort({ apiKey: "k", baseURL: "http://example.invalid" }).account.me(), /plain HTTP/);
  process.env.INFERENCEPORT_API_KEY = "from-env";
  assert.equal((await new InferencePort({ baseURL }).account.me()).authorization, "Bearer from-env");
  delete process.env.INFERENCEPORT_API_KEY;
});

test("realtime address", () => {
  assert.equal(new InferencePort({ org: "acme" }).realtimeURL("gpt-realtime-2.1"),
    "wss://api.inferenceport.ai/v1/realtime?model=gpt-realtime-2.1&org=acme");
});

test("webhooks", async () => {
  const secret = "s".repeat(16);
  const body = '{"type":"media.completed"}';
  const stamp = String(Math.floor(Date.now() / 1000));
  const good = "sha256=" + createHmac("sha256", secret).update(`${stamp}.${body}`).digest("hex");
  assert.equal((await verifyWebhook(secret, stamp, good, body)).type, "media.completed");
  await assert.rejects(verifyWebhook(secret, stamp, good, body + " "), WebhookError);
  await assert.rejects(verifyWebhook(secret, "1", good, body), WebhookError);
});
