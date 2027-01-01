# @inferenceport-ai/sdk (JavaScript and TypeScript)

The InferencePort AI SDK. ES modules, no runtime dependencies, Node 22 and
later; it uses the standard `fetch`, so Deno, Bun, edge runtimes and browsers
work in principle but are not tested yet.

## Install

Not on npm yet. From a checkout of this repository:

```sh
cd js && npm install && npm run build
npm install /path/to/sdk/js   # in your project
```

## Use

```ts
import { InferencePort } from "@inferenceport-ai/sdk";

const client = new InferencePort(); // reads INFERENCEPORT_API_KEY

const reply = await client.chat.create({ model: "lightning", messages: [{ role: "user", content: "Hello!" }] });
console.log(reply.choices[0].message.content);

const stream = await client.chat.stream({ model: "lightning", messages: [{ role: "user", content: "Write a haiku." }] });
for await (const chunk of stream) process.stdout.write(chunk.choices?.[0]?.delta?.content ?? "");
console.log(stream.usage); // credits charged
```

Media, files and jobs:

```ts
import { readFile, writeFile } from "node:fs/promises";

const speech = await client.audio.speech({ input: "Your order has shipped." });
await writeFile("speech.mp3", speech.content);

const text = await client.audio.transcribe(
  { data: await readFile("meeting.mp3"), filename: "meeting.mp3" },
  { model: "whisper-large-v3" },
);

const job = await client.threeD.create({ model: "tripoSR", image_urls: ["https://example.com/chair.jpg"] });
const done = await client.threeD.wait(job.job_id);
await writeFile("chair.glb", Buffer.from(done.data[0].model_glb_b64_bytes, "base64"));

const video = await client.videos.create({ prompt: "Ocean waves at dawn", seconds: 8 });
await client.videos.wait(video.id);
await writeFile("waves.mp4", (await client.videos.content(video.id)).content);
```

Every method takes a last argument of `{ headers, timeoutMs, signal }`.

## Errors

```ts
import { APIError } from "@inferenceport-ai/sdk";

try {
  await client.embeddings.create({ model: "text-embedding-3-small", input: "hi" });
} catch (error) {
  if (error instanceof APIError) console.log(error.status, error.message); // 402 means out of credits
}
```

## Anything without a method

```ts
await client.request("GET", "/v1/me");
```

## Webhooks, realtime and browsers

```ts
import { verifyWebhook } from "@inferenceport-ai/sdk";

const event = await verifyWebhook(secret, timestampHeader, signatureHeader, rawBody);
const socket = client.connectRealtime("gpt-realtime-2.1-mini");
```

An API key in a browser can be read by anyone using the page, so the client
refuses one there. Pass the signed-in user's session token instead.

Rules for credentials, retries and jobs: [docs/behavior.md](../docs/behavior.md).
