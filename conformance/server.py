#!/usr/bin/env python3
"""A stand-in InferencePort API that every SDK's tests run against. Standard library only.

    python3 conformance/server.py --port 4010

It never talks to the real service. Each test picks a behaviour by path or by the
`X-Test-Run` header (used to count retries per run).
"""
import argparse
import base64
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

COUNTS = {}
LOCK = threading.Lock()


def bump(key):
    with LOCK:
        COUNTS[key] = COUNTS.get(key, 0) + 1
        return COUNTS[key]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    # -- helpers ---------------------------------------------------------
    def send(self, status, body=b"", content_type="application/json", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            return self.rfile.read(length)
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            out = b""
            while True:
                size = int(self.rfile.readline().strip() or b"0", 16)
                if not size:
                    self.rfile.readline()
                    return out
                out += self.rfile.read(size)
                self.rfile.readline()
        return b""

    def echo(self, body, extra=None):
        parts = urlsplit(self.path)
        content_type = self.headers.get("Content-Type") or ""
        parsed = None
        if content_type.startswith("application/json") and body:
            parsed = json.loads(body)
        out = {
            "method": self.command,
            "path": parts.path,
            "query": {k: v[0] for k, v in parse_qs(parts.query).items()},
            "authorization": self.headers.get("Authorization"),
            "org": self.headers.get("X-InferencePort-Org"),
            "idempotency_key": self.headers.get("Idempotency-Key"),
            "user_agent": self.headers.get("User-Agent"),
            "content_type": content_type,
            "json": parsed,
        }
        out.update(extra or {})
        return out

    # -- routing ---------------------------------------------------------
    def handle_any(self):
        body = self.read_body()
        path = urlsplit(self.path).path
        run = self.headers.get("X-Test-Run") or "default"
        auth = self.headers.get("Authorization")

        # Errors: GET /v1/files/err-<status>
        match = re.fullmatch(r"/v1/files/err-(\d+)", path)
        if match:
            status = int(match.group(1))
            bump(f"{run}:{path}")
            return self.send(status, {"detail": "Not enough credits" if status == 402 else "boom"},
                             headers={"Retry-After": "0", "X-Request-ID": "req_test"})
        if path == "/v1/files/err-openai":
            return self.send(400, {"error": {"message": "bad file", "type": "invalid_request_error"}})

        # Flaky routes succeed on the third attempt.
        match = re.fullmatch(r"/v1/(files|batches)/flaky-(\d+)(/cancel)?", path)
        if match:
            status = int(match.group(2))
            n = bump(f"{run}:{self.command}:{path}")
            if n < 3:
                return self.send(status, {"detail": "try again"}, headers={"Retry-After": "0"})
            return self.send(200, self.echo(body, {"attempts": n}))
        match = re.fullmatch(r"/_count", path)
        if match:
            key = parse_qs(urlsplit(self.path).query)["key"][0]
            return self.send(200, {"count": COUNTS.get(key, 0)})

        # Streaming chat.
        if path in ("/v1/chat/completions", "/gen/chat/completions") and body:
            request = json.loads(body)
            if request.get("stream"):
                chunks = [": keep-alive\n\n"]
                for piece in ("Hel", "lo ", "\u4e16\u754c"):
                    data = {"choices": [{"delta": {"content": piece}}]}
                    chunks.append("data: " + json.dumps(data, ensure_ascii=False) + "\r\n\r\n")
                charge = {"id": "chatcmpl-proxy-meta", "choices": [], "payg_usage": {"payg_credits_charged": 0.5}}
                chunks.append(f"data: {json.dumps(charge)}\n\n")
                chunks.append("data: [DONE]\n\n")
                return self.send(200, "".join(chunks).encode(), "text/event-stream")
        if path == "/v1/responses" and body and json.loads(body).get("model") == "stream-error":
            return self.send(200, b'data: {"error": {"message": "provider failed"}}\n\n', "text/event-stream")

        # Binary media with a credits header.
        if path in ("/v1/audio/speech", "/gen/audio/speech"):
            return self.send(200, b"ID3\x00\x01\x02audio", "audio/mpeg", {"X-Payg-Credits-Charged": "0.25"})

        # Redirect to another host: the credential must not follow.
        if path == "/v1/videos/redirect/content":
            port = self.server.server_address[1]
            other = "localhost" if (self.headers.get("Host") or "").startswith("127.") else "127.0.0.1"
            return self.send(302, b"", headers={"Location": f"http://{other}:{port}/cdn/video"})
        if path == "/cdn/video":
            return self.send(200, b"leaked" if auth else b"clean", "video/mp4")

        # Jobs: pending twice, then done.
        match = re.fullmatch(r"/v1/(videos|3d/jobs|audio/jobs|batches)/job-(ok|fail)", path)
        if match and self.command == "GET":
            n = bump(f"{run}:{path}")
            done = n >= 3
            status = ("completed" if match.group(2) == "ok" else "failed") if done else "processing"
            job = {"id": "job", "job_id": "job", "status": status, "attempts": n}
            if status == "failed":
                job["error"] = "TripoSR generation failed"
            return self.send(200 if done else 202, job)

        # Multipart uploads report what arrived.
        content_type = self.headers.get("Content-Type") or ""
        if content_type.startswith("multipart/form-data"):
            boundary = content_type.split("boundary=")[1].strip('"').encode()
            parts = []
            for chunk in body.split(b"--" + boundary)[1:-1]:
                head, _, data = chunk[2:].partition(b"\r\n\r\n")
                name = re.search(rb'name="([^"]*)"', head)
                filename = re.search(rb'filename="([^"]*)"', head)
                parts.append({
                    "name": name.group(1).decode(),
                    "filename": filename.group(1).decode() if filename else None,
                    "data": base64.b64encode(data[:-2]).decode(),
                })
            return self.send(200, self.echo(b"", {"parts": parts}))

        if path.startswith("/v1/") or path.startswith("/gen/") or path.startswith("/ai-shield/") or path in (
            "/usage", "/subscription", "/tiers", "/status",
        ):
            return self.send(200, self.echo(body))
        return self.send(404, {"detail": "Not Found"})

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = handle_any


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4010)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"mock InferencePort API on http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
