import assert from "node:assert/strict";
import { test } from "node:test";

import { InferencePort } from "../dist/index.js";

test("list values repeat the parameter", async () => {
  let search;
  const client = new InferencePort({ apiKey: "k", fetch: async (url) => ((search = url.search), Response.json({})) });
  await client.request("GET", "/v1/x", { query: { tag: ["a", "b"], none: undefined, empty: [], on: true } });
  assert.equal(search, "?tag=a&tag=b&on=true");
});
