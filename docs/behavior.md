# How every SDK behaves

The Python and JavaScript/TypeScript libraries share these rules. The list of
operations is `tools/operations.py`; `conformance/server.py` is the stand-in API
both test suites run against.

## Credentials, base URL and organization

| Setting | The first of these that is set wins |
| --- | --- |
| API key or session token | the client option, `INFERENCEPORT_API_KEY`, `IP_API_KEY` |
| Base URL | the client option, `INFERENCEPORT_BASE_URL`, `https://api.inferenceport.ai` |
| Organization (`X-InferencePort-Org`) | the client option, `INFERENCEPORT_ORG` |

A credential is never sent over plain HTTP, except to this machine
(`localhost`, `127.0.0.1`, `::1`). Nothing is read from disk.

## Retries

Two retries by default. Generation requests cost money, so they are repeated
only when the server says it did not run them.

| Request | Retried on |
| --- | --- |
| `GET`, `PUT`, `DELETE`, or anything with an `Idempotency-Key` | connection error, 429, 500, 502, 503, 504 |
| other `POST` and `PATCH` | 429, and 503 that carries `Retry-After` |

`Retry-After` (seconds or an HTTP date) is honoured up to 60 seconds; a longer wait is returned to you as
the error. Without it the delay is 0.5 s, then 1 s, doubling up to 8 s.

## Redirects

Credentials are never forwarded to a different host.

## Errors

A non-2xx answer becomes an API error carrying `status`, `message` (from
`detail` or `error.message`), the parsed body and the request ID. A stream
that reports an `error` raises the same type.

## Jobs

`wait` polls every 5 seconds for up to 30 minutes until the status is
`completed`, `failed`, `cancelled` or `expired`. For video, 3D and audio a
`failed` job raises; for batches the finished job is returned as it is.

## Webhooks

`verify_webhook(secret, timestamp, signature, raw_body)` checks
`sha256=HMAC(secret, "<timestamp>.<body>")` and rejects timestamps more than
five minutes away.
