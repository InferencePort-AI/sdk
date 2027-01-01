import assert from "node:assert/strict";
import { getEventListeners } from "node:events";
import { createServer } from "node:http";
import { after, before, test } from "node:test";

import { InferencePort } from "../dist/index.js";

let server;
let client;
before(async () => {
  server = createServer((request, response) => {
    response.writeHead(200, { "content-type": "text/event-stream" });
    response.write('data: {"a":1}\n\n');
    if (request.headers["x-end"]) response.end("data: [DONE]\n\n"); // otherwise stays open
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  client = new InferencePort({ apiKey: "k", baseURL: `http://127.0.0.1:${server.address().port}` });
});
after(() => {
  server.closeAllConnections();
  server.close();
});

test("cancelling rejects with the caller's reason", async () => {
  const reason = new Error("user pressed stop");
  const controller = new AbortController();
  const stream = await client.chat.stream({}, { signal: controller.signal });
  await assert.rejects(async () => {
    for await (const _ of stream) controller.abort(reason);
  }, (error) => error === reason);

  const other = new AbortController();
  setTimeout(() => other.abort(reason), 50);
  await assert.rejects(client.account.me({ signal: other.signal }), (error) => error === reason);
});

test("a shared signal does not collect listeners", async () => {
  const { signal } = new AbortController();
  for (let i = 0; i < 3; i++) {
    const stream = await client.chat.stream({}, { signal, headers: { "x-end": "1" } });
    for await (const _ of stream);
  }
  assert.equal(getEventListeners(signal, "abort").length, 0);
});
