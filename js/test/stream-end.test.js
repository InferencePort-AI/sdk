import assert from "node:assert/strict";
import { test } from "node:test";

import { InferencePort } from "../dist/index.js";

const stream = (body) => new InferencePort({ apiKey: "k", fetch: async () => new Response(body) })
  .chat.stream({ messages: [] });
const collect = async (body) => {
  const out = [];
  for await (const event of await stream(body)) out.push(event);
  return out;
};

test("the last event counts without its closing blank line", async () => {
  assert.deepEqual(await collect('data: {"a":1}\n\ndata: {"a":2}'), [{ a: 1 }, { a: 2 }]);
  assert.deepEqual(await collect('data: {"a":1}\n\ndata: {"a":2}\n'), [{ a: 1 }, { a: 2 }]);
  await assert.rejects(collect('data: {"error":"provider failed"}\n'), /provider failed/);
});

test("nothing is read after [DONE], and events do not leak into each other", async () => {
  assert.deepEqual(await collect('data: [DONE]\n\ndata: {"a":1}\n\n'), []);
  assert.deepEqual(await collect('event: x\n\ndata: {"a":\ndata: 1}\n\n'), [{ a: 1 }]);
});
