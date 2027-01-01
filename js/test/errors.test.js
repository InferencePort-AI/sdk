import assert from "node:assert/strict";
import { test } from "node:test";

import { InferencePort, JobFailedError } from "../dist/index.js";

test("job failures", () => {
  const message = (error) => new JobFailedError({ status: "failed", error }).message;
  assert.equal(message("out of memory"), "Job failed: out of memory");
  assert.equal(message({ message: "bad image" }), "Job failed: bad image");
  for (const error of [undefined, null, "", {}, { code: 3 }]) assert.equal(message(error), "Job failed: unknown error");
});

const client = (body, status = 200) => new InferencePort({ apiKey: "k", fetch: async () => new Response(body, { status }) });

test("error lists and plain text stream errors", async () => {
  await assert.rejects(client('{"detail":[{"msg":"too long"},"b",{"loc":["x"]}]}', 422).account.me(),
    /422: too long; b; \{"loc":\["x"\]\}/);
  const stream = await client('event: error\ndata: "overloaded"\n\n').chat.stream({});
  await assert.rejects(async () => { for await (const _ of stream); }, /overloaded/);
});
