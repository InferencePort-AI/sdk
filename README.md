# InferencePort AI SDKs

Code libraries for the [InferencePort API](https://api.inferenceport.ai): chat,
responses, messages, images, video, 3D, audio, embeddings, decisions, files and
batches, plus account, model, deployment, Sparkbox, agent, organization, reward,
AI Shield and bucket management.

| Language | Folder | Package name | Needs |
| --- | --- | --- | --- |
| Python | [`python/`](python) | `inferenceport` | Python 3.10+ |
| JavaScript / TypeScript | [`js/`](js) | `@inferenceport-ai/sdk` | Node 22+ |

Neither package is published to a registry yet.

Both handle streaming, uploads, job polling, safe retries, errors and webhook
verification the same way: see [docs/behavior.md](docs/behavior.md).

## Adding or changing an endpoint

1. Edit the table in `tools/operations.py`.
2. Run `python3 tools/generate.py` (rewrites `_resources.py` and `resources.ts`).
3. Run the tests. CI fails if the generated files are out of date.

Only publicly documented endpoints belong in the table.

## Tests

Both suites run against `conformance/server.py`, a local stand-in for the API,
so they need no key and spend nothing.

```sh
(cd python && pip install -e . && python -m unittest discover tests)
(cd js && npm ci && npm test)
```

## License

Apache-2.0
