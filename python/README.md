# inferenceport (Python)

The InferencePort AI SDK for Python 3.10 and later. Synchronous, with `certifi`
as its only dependency.

## Install

Not on PyPI yet. From a checkout of this repository:

```sh
pip install ./python
```

## Use

```python
from inferenceport import InferencePort

client = InferencePort()  # reads INFERENCEPORT_API_KEY

reply = client.chat.create(model="lightning", messages=[{"role": "user", "content": "Hello!"}])
print(reply["choices"][0]["message"]["content"])

stream = client.chat.stream(model="lightning", messages=[{"role": "user", "content": "Write a haiku."}])
for chunk in stream:
    choices = chunk.get("choices") or []
    print(choices[0].get("delta", {}).get("content") or "" if choices else "", end="")
print(stream.usage)  # credits charged
```

Media, files and jobs:

```python
import base64

speech = client.audio.speech(input="Your order has shipped.")
speech.save("speech.mp3")

text = client.audio.transcribe("meeting.mp3", model="whisper-large-v3")

job = client.three_d.create(model="tripoSR", image_urls=["https://example.com/chair.jpg"])
done = client.three_d.wait(job["job_id"])
with open("chair.glb", "wb") as out:
    out.write(base64.b64decode(done["data"][0]["model_glb_b64_bytes"]))

video = client.videos.create(prompt="Ocean waves at dawn", seconds=8)
client.videos.wait(video["id"])
client.videos.content(video["id"]).save("waves.mp4")
```

JSON fields are passed as keyword arguments and answers come back as the
parsed JSON. Every method also takes `headers=` and `timeout=`.

## Errors

```python
from inferenceport import APIError

try:
    client.embeddings.create(model="text-embedding-3-small", input="hi")
except APIError as error:
    print(error.status, error.message)  # 402 means out of credits
```

## Anything without a method

```python
client.request("GET", "/v1/me")
```

## Webhooks and realtime

```python
from inferenceport import verify_webhook, realtime

event = verify_webhook(secret, headers["X-InferencePort-Timestamp"],
                       headers["X-InferencePort-Signature"], raw_body)

# pip install "./python[realtime]"
async with realtime.connect(client, "gpt-realtime-2.1-mini") as socket:
    ...
```

Rules for credentials, retries and jobs: [docs/behavior.md](../docs/behavior.md).
