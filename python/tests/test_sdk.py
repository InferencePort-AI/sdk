"""Runs against conformance/server.py. Standard library only: `python -m unittest discover tests`."""

import base64
import hashlib
import hmac
import io
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python" / "src"))

import inferenceport  # noqa: E402
from inferenceport import (  # noqa: E402
    APIError, InferencePort, InferencePortError, JobFailedError, WebhookError, realtime)

ENV = ("INFERENCEPORT_API_KEY", "IP_API_KEY", "INFERENCEPORT_BASE_URL", "INFERENCEPORT_ORG")


def start_mock():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen([sys.executable, str(ROOT / "conformance" / "server.py"), "--port", str(port)],
                              stdout=subprocess.PIPE)
    server.stdout.readline()
    return server, f"http://127.0.0.1:{port}"


class SdkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = {name: os.environ.pop(name, None) for name in ENV}
        cls.server, cls.url = start_mock()

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait()
        cls.server.stdout.close()
        for name, value in cls.saved.items():
            if value is not None:
                os.environ[name] = value

    def client(self, **kwargs):
        kwargs.setdefault("api_key", "ipa_live_test")
        kwargs.setdefault("base_url", self.url)
        kwargs.setdefault("default_headers", {"X-Test-Run": uuid.uuid4().hex})
        return InferencePort(**kwargs)

    def count(self, client, suffix):
        key = f"{client.default_headers['X-Test-Run']}:{suffix}"
        return client.request("GET", "/_count", query={"key": key}, auth=False)["count"]

    def test_json_body_auth_and_org(self):
        out = self.client(org="Acme").images.generate(prompt="a tree", n=2)
        self.assertEqual((out["method"], out["path"]), ("POST", "/v1/images/generations"))
        self.assertEqual(out["json"], {"prompt": "a tree", "n": 2})
        self.assertEqual(out["authorization"], "Bearer ipa_live_test")
        self.assertEqual(out["org"], "acme")
        self.assertTrue(out["user_agent"].startswith("inferenceport-python/"))

    def test_personal_routes_skip_org(self):
        self.assertIsNone(self.client(org="acme").api_keys.list()["org"])

    def test_path_and_query_encoding(self):
        client = self.client()
        self.assertEqual(client.sparkboxes.get("a b?c#d")["path"], "/v1/sparkboxes/a%20b%3Fc%23d")
        self.assertEqual(client.sparkboxes.get("a/b")["path"], "/v1/sparkboxes/a%2Fb")
        self.assertEqual(client.deployments.model_status("org/model")["path"], "/v1/deploy/model-status/org/model")
        self.assertEqual(client.account.ledger(limit=5)["query"], {"limit": "5"})
        self.assertEqual(client.model_aliases.get(name="a b")["query"], {"name": "a b"})
        for bad in ("..", "", "."):
            with self.assertRaises(ValueError):
                client.sparkboxes.get(bad)

    def test_errors(self):
        client = self.client()
        with self.assertRaises(APIError) as caught:
            client.files.get("err-402")
        self.assertEqual((caught.exception.status, caught.exception.message), (402, "Not enough credits"))
        self.assertEqual(caught.exception.request_id, "req_test")
        with self.assertRaises(APIError) as caught:
            client.files.get("err-openai")
        self.assertEqual(caught.exception.message, "bad file")

    def test_retries(self):
        client = self.client()
        self.assertEqual(client.files.get("flaky-503")["attempts"], 3)  # GET retries server errors
        self.assertEqual(client.batches.cancel("flaky-429")["attempts"], 3)  # POST retries 429
        with self.assertRaises(APIError):
            client.batches.cancel("flaky-500")  # but never a 500: it may have run
        self.assertEqual(self.count(client, "POST:/v1/batches/flaky-500/cancel"), 1)
        again = client.request("POST", "/v1/batches/flaky-502/cancel", headers={"Idempotency-Key": "k1"})
        self.assertEqual((again["attempts"], again["idempotency_key"]), (3, "k1"))

    def test_streaming(self):
        stream = self.client().chat.stream(model="lightning", messages=[])
        text = "".join(chunk["choices"][0]["delta"]["content"] for chunk in stream)
        self.assertEqual(text, "Hello \u4e16\u754c")
        self.assertEqual(stream.usage, {"payg_credits_charged": 0.5})
        with self.assertRaises(APIError):
            list(self.client().responses.stream(model="stream-error", input="x"))

    def test_binary(self):
        audio = self.client().audio.speech(input="hi")
        self.assertEqual(audio.content, b"ID3\x00\x01\x02audio")
        self.assertEqual((audio.content_type, audio.credits_charged), ("audio/mpeg", 0.25))

    def test_redirect_drops_credential(self):
        self.assertEqual(self.client().videos.content("redirect").content, b"clean")

    def test_jobs(self):
        client = self.client()
        self.assertEqual(client.videos.wait("job-ok", interval=0.01)["attempts"], 3)
        self.assertEqual(client.three_d.wait("job-ok", interval=0.01)["status"], "completed")
        self.assertEqual(client.batches.wait("job-fail", interval=0.01)["status"], "failed")
        with self.assertRaises(JobFailedError):
            client.audio.wait_job("job-fail", interval=0.01)

    def test_multipart(self):
        client = self.client()
        out = client.audio.transcribe(("talk.mp3", b"\x00\xffabc"), model="whisper-large-v3")
        parts = {part["name"]: part for part in out["parts"]}
        self.assertEqual(base64.b64decode(parts["file"]["data"]), b"\x00\xffabc")
        self.assertEqual(parts["file"]["filename"], "talk.mp3")
        self.assertEqual(base64.b64decode(parts["model"]["data"]), b"whisper-large-v3")
        edit = client.images.edit_upload([io.BytesIO(b"one"), b"two"], prompt="p")
        self.assertEqual([part["name"] for part in edit["parts"]], ["prompt", "image[]", "image[]"])

    def test_no_credential(self):
        client = InferencePort(base_url=self.url)
        with self.assertRaises(InferencePortError):
            client.account.me()
        self.assertIsNone(client.models.list()["authorization"])

    def test_plain_http_refused(self):
        with self.assertRaises(InferencePortError):
            InferencePort("ipa_live_test", base_url="http://example.invalid").account.me()

    def test_environment(self):
        os.environ.update(IP_API_KEY="from-docs-name", INFERENCEPORT_ORG="Acme", INFERENCEPORT_BASE_URL=self.url)
        try:
            client = InferencePort()
            self.assertEqual((client.api_key, client.org, client.base_url), ("from-docs-name", "acme", self.url))
            os.environ["INFERENCEPORT_API_KEY"] = "from-env"
            self.assertEqual(InferencePort().api_key, "from-env")
            self.assertEqual(InferencePort("explicit").api_key, "explicit")
        finally:
            for name in ENV:
                os.environ.pop(name, None)

    def test_realtime_address(self):
        client = InferencePort("ipa_live_test", org="acme")
        self.assertEqual(realtime.url(client, "gpt-realtime-2.1"),
                         "wss://api.inferenceport.ai/v1/realtime?model=gpt-realtime-2.1")
        self.assertEqual(realtime.headers(client),
                         {"Authorization": "Bearer ipa_live_test", "X-InferencePort-Org": "acme"})

    def test_webhook(self):
        secret, body, stamp = "s" * 16, b'{"type":"media.completed"}', str(int(time.time()))
        good = "sha256=" + hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        self.assertEqual(inferenceport.verify_webhook(secret, stamp, good, body)["type"], "media.completed")
        for args in ((secret, stamp, good, body + b" "), (secret, "1", good, body), (secret, stamp, "sha256=0", body)):
            with self.assertRaises(WebhookError):
                inferenceport.verify_webhook(*args)


if __name__ == "__main__":
    unittest.main()
