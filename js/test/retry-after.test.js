import assert from "node:assert/strict";
import { test } from "node:test";

import { InferencePort } from "../dist/index.js";

const run = async (header) => {
  let calls = 0;
  const fetch = async () => ++calls === 1
    ? new Response("{}", { status: 503, headers: { "retry-after": header } })
    : Response.json({ ok: true });
  // A POST is only repeated on 503 when Retry-After says when.
  return new InferencePort({ apiKey: "k", fetch }).batches.create({}).then(() => calls, (error) => error);
};

test("dates are understood", async () => {
  assert.equal(await run("Wed, 21 Oct 2015 07:28:00 GMT"), 2);
  assert.equal(await run("0"), 2);
  const late = await run(new Date(Date.now() + 3_600_000).toUTCString());
  assert.ok(late.retryAfter > 3500 && late.retryAfter <= 3600);
  for (const bad of ["soon", ""]) assert.equal((await run(bad)).retryAfter, null);
});
