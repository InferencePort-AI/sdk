from __future__ import annotations

import datetime
import email.utils
import http.client
import json
import math
import mimetypes
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

from . import _config
from ._errors import APIError, ConnectionFailed, InferencePortError, JobFailedError, message_from
from ._resources import Resources
from ._version import __version__

_TERMINAL = ("completed", "failed", "cancelled", "expired")
_SENSITIVE = ("authorization", "x-inferenceport-org", "cookie")


def _origin(url: str) -> Tuple[str, str]:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme.lower(), parts.netloc.lower()


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects without ever forwarding credentials to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and _origin(req.full_url) != _origin(newurl):
            for store in (new.headers, new.unredirected_hdrs):
                for name in list(store):
                    if name.lower() in _SENSITIVE:
                        del store[name]
        return new


def _ssl_context() -> ssl.SSLContext:
    bundle = os.environ.get("INFERENCEPORT_CA_BUNDLE")
    if bundle:
        return ssl.create_default_context(cafile=bundle)
    context = ssl.create_default_context()
    if not os.environ.get("SSL_CERT_FILE"):
        try:
            import certifi

            context.load_verify_locations(certifi.where())
        except (ImportError, OSError):
            pass
    return context


class BinaryResponse:
    """A file answer: audio, video, ZIP and so on (or JSON when you ask for links)."""

    def __init__(self, content: bytes, headers: Mapping[str, str]) -> None:
        self.content = content
        self.headers = dict(headers)
        self.content_type = self.headers.get("content-type", "").split(";")[0].strip()
        charged = self.headers.get("x-payg-credits-charged")
        try:
            self.credits_charged = float(charged) if charged else None
        except ValueError:
            self.credits_charged = None

    def json(self) -> Any:
        return json.loads(self.content)

    def save(self, path: "os.PathLike[str] | str") -> None:
        with open(path, "wb") as handle:
            handle.write(self.content)


class Stream:
    """Iterates the JSON events of a server-sent event stream.

    `usage` holds the credit charge report once the stream has sent it.
    """

    def __init__(self, response: Any) -> None:
        self._response = response
        self.usage: Optional[Dict[str, Any]] = None

    def _lines(self) -> Iterator[str]:
        buffer = b""
        while True:
            try:
                chunk = self._response.read1(8192)
            except (OSError, http.client.HTTPException) as error:
                raise ConnectionFailed(f"The stream was interrupted: {error}") from error
            if not chunk:
                break
            buffer += chunk
            *lines, buffer = buffer.split(b"\n")
            for line in lines:
                yield line.rstrip(b"\r").decode("utf-8", "replace")
        if buffer:
            yield buffer.decode("utf-8", "replace")

    def _events(self) -> Iterator[Tuple[str, str]]:
        event, data = "message", []
        for line in self._lines():
            if not line:
                if data:
                    yield event, "\n".join(data)
                event, data = "message", []
            elif line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[6:] if line.startswith("data: ") else line[5:])
        if data:
            yield event, "\n".join(data)

    def __iter__(self) -> Iterator[Dict[str, Any]]:
        try:
            for event, data in self._events():
                if data == "[DONE]":
                    break
                try:
                    value = json.loads(data)
                except ValueError:
                    continue
                if event == "payg-usage":
                    self.usage = value
                    continue
                if isinstance(value, dict) and isinstance(value.get("payg_usage"), dict):
                    self.usage = value["payg_usage"]
                    continue
                failed = event == "error" or (isinstance(value, dict) and value.get("error"))
                if failed and not (isinstance(value, dict) and "choices" in value):
                    body = value if isinstance(value, dict) else {"error": value}
                    raise APIError(0, message_from(body, "The stream reported an error"), body=value)
                yield value
        finally:
            self.close()

    def close(self) -> None:
        self._response.close()

    def __enter__(self) -> "Stream":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class InferencePort(Resources):
    """Client for the InferencePort API.

    >>> client = InferencePort()  # reads INFERENCEPORT_API_KEY
    >>> client.chat.create(model="lightning", messages=[{"role": "user", "content": "Hi"}])
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        org: Optional[str] = None,
        timeout: float = 300.0,
        max_retries: int = 2,
        default_headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        settings = _config.resolve(api_key, base_url, org)
        self.api_key = settings.api_key
        self.base_url = settings.base_url
        self.org = settings.org
        self.timeout = timeout
        self.max_retries = max_retries
        self.default_headers = dict(default_headers or {})
        handlers: List[Any] = [_Redirects(), urllib.request.HTTPSHandler(context=_ssl_context())]
        self._opener = urllib.request.build_opener(*handlers)
        super().__init__(self)

    def __repr__(self) -> str:  # never show the key
        return f"InferencePort(base_url={self.base_url!r}, org={self.org!r})"

    # -- transport ---------------------------------------------------------
    def _url(self, path: str, query: Optional[Mapping[str, Any]]) -> str:
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("path must start with a single '/'")
        url = self.base_url + path
        pairs = [(k, str(v).lower() if isinstance(v, bool) else v) for k, v in (query or {}).items() if v is not None]
        if pairs:
            url += "?" + urllib.parse.urlencode(pairs, doseq=True)
        return url

    def _open(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Mapping[str, Any]] = None,
        data: Optional[bytes] = None,
        content_type: Optional[str] = None,
        headers: Optional[Mapping[str, str]] = None,
        timeout: Optional[float] = None,
        auth: bool = True,
        org: bool = True,
        accept: str = "application/json",
    ) -> Any:
        url = self._url(path, query)
        sent = {"User-Agent": f"inferenceport-python/{__version__}", "Accept": accept}
        sent.update(self.default_headers)
        if content_type:
            sent["Content-Type"] = content_type
        if self.api_key:
            if not _config.safe_for_credentials(url):
                raise InferencePortError("Refusing to send a credential over plain HTTP.")
            sent["Authorization"] = f"Bearer {self.api_key}"
        elif auth:
            raise InferencePortError(
                "No credential. Pass api_key or set INFERENCEPORT_API_KEY.")
        if org and self.org:
            sent["X-InferencePort-Org"] = self.org
        sent.update(headers or {})

        repeatable = method in ("GET", "HEAD", "PUT", "DELETE") or any(
            name.lower() == "idempotency-key" for name in sent)
        attempt = 0
        while True:
            request = urllib.request.Request(url, data=data, headers=sent, method=method)
            try:
                return self._opener.open(request, timeout=timeout or self.timeout)
            except urllib.error.HTTPError as error:
                status = error.code
                try:
                    raw = error.read()
                except (OSError, http.client.HTTPException):
                    raw = b""  # the status alone still makes a useful error
                retry_after = _seconds(error.headers.get("Retry-After"))
                retry = status == 429 or (status == 503 and retry_after is not None) or (
                    repeatable and status in (500, 502, 503, 504))
                if retry and attempt < self.max_retries and (retry_after or 0) <= 60:
                    time.sleep(retry_after if retry_after is not None else min(0.5 * 2 ** attempt, 8))
                    attempt += 1
                    continue
                try:
                    body: Any = json.loads(raw)
                except ValueError:
                    body = raw.decode("utf-8", "replace")[:500]
                raise APIError(status, message_from(body, str(body) or error.reason or "Request failed"), body,
                               error.headers.get("X-Request-ID"), retry_after) from None
            except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
                if repeatable and attempt < self.max_retries:
                    time.sleep(min(0.5 * 2 ** attempt, 8))
                    attempt += 1
                    continue
                reason = getattr(error, "reason", error)
                raise ConnectionFailed(f"Could not complete the request: {reason}") from error

    def _read(self, response: Any) -> Tuple[bytes, Dict[str, str]]:
        try:
            with response:
                return response.read(), {k.lower(): v for k, v in response.headers.items()}
        except (OSError, http.client.HTTPException) as error:
            raise ConnectionFailed(f"The response was interrupted: {error}") from error

    def _json(self, response: Any) -> Any:
        raw, _ = self._read(response)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            raise InferencePortError("The server returned a response that is not JSON.") from None

    # -- public escape hatches ----------------------------------------------
    def request(self, method: str, path: str, *, query: Optional[Mapping[str, Any]] = None, body: Any = None,
                headers: Optional[Mapping[str, str]] = None, timeout: Optional[float] = None,
                auth: bool = True, org: bool = True) -> Any:
        """Call any JSON endpoint, including ones this library has no method for."""
        data = None if body is None else json.dumps(body).encode()
        return self._json(self._open(method.upper(), path, query=query, data=data,
                                     content_type="application/json" if data is not None else None,
                                     headers=headers, timeout=timeout, auth=auth, org=org))

    def request_binary(self, method: str, path: str, *, query: Optional[Mapping[str, Any]] = None,
                       body: Any = None, headers: Optional[Mapping[str, str]] = None,
                       timeout: Optional[float] = None, auth: bool = True, org: bool = True) -> BinaryResponse:
        data = None if body is None else json.dumps(body).encode()
        response = self._open(method.upper(), path, query=query, data=data,
                              content_type="application/json" if data is not None else None,
                              headers=headers, timeout=timeout, auth=auth, org=org, accept="*/*")
        return BinaryResponse(*self._read(response))

    def stream(self, path: str, body: Mapping[str, Any], *, headers: Optional[Mapping[str, str]] = None,
               timeout: Optional[float] = None, org: bool = True) -> Stream:
        payload = dict(body, stream=True)
        response = self._open("POST", path, data=json.dumps(payload).encode(), content_type="application/json",
                              headers=headers, timeout=timeout, org=org, accept="text/event-stream")
        return Stream(response)

    def upload(self, path: str, files: Sequence[Tuple[str, Any]], fields: Optional[Mapping[str, Any]] = None, *,
               headers: Optional[Mapping[str, str]] = None, timeout: Optional[float] = None,
               binary: bool = False, org: bool = True) -> Any:
        """POST multipart form data. Each file is (field, path | bytes | file | (filename, data[, type]))."""
        data, content_type = encode_multipart(files, fields or {})
        response = self._open("POST", path, data=data, content_type=content_type, headers=headers,
                              timeout=timeout, org=org, accept="*/*" if binary else "application/json")
        return BinaryResponse(*self._read(response)) if binary else self._json(response)

    def _wait(self, poll: Any, interval: float, timeout: float, raise_on_failed: bool) -> Any:
        deadline = time.monotonic() + timeout
        while True:
            job = poll()
            status = job.get("status") if isinstance(job, dict) else None
            if status in _TERMINAL:
                if status == "failed" and raise_on_failed:
                    raise JobFailedError(job)
                return job
            if time.monotonic() >= deadline:
                raise InferencePortError(f"Timed out waiting for the job (last status: {status}).")
            time.sleep(interval)


def _seconds(value: Optional[str]) -> Optional[float]:
    """Read Retry-After, which is a number of seconds or an HTTP date."""
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
            seconds = (when if when.tzinfo else when.replace(tzinfo=datetime.timezone.utc)).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(seconds, 0.0) if math.isfinite(seconds) else None


def _file_part(value: Any) -> Tuple[str, bytes, str]:
    content_type = None
    if isinstance(value, tuple):
        filename, content = value[0], value[1]
        content_type = value[2] if len(value) > 2 else None
    elif isinstance(value, (bytes, bytearray)):
        filename, content = "upload", value
    elif hasattr(value, "read"):
        filename, content = os.path.basename(str(getattr(value, "name", "upload"))), value.read()
    else:
        path = os.fspath(value)
        filename = os.path.basename(path)
        with open(path, "rb") as handle:
            content = handle.read()
    if hasattr(content, "read"):
        content = content.read()
    content_type = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return filename, bytes(content), content_type


def _quoted(value: str) -> str:
    return value.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")


def encode_multipart(files: Sequence[Tuple[str, Any]], fields: Mapping[str, Any]) -> Tuple[bytes, str]:
    boundary = "ip" + uuid.uuid4().hex
    out: List[bytes] = []
    for name, value in fields.items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, (dict, list)):
            value = json.dumps(value)
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{_quoted(name)}"\r\n\r\n{value}\r\n'.encode())
    for name, value in files:
        filename, content, content_type = _file_part(value)
        out.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{_quoted(name)}"; '
                    f'filename="{_quoted(filename)}"\r\nContent-Type: {content_type}\r\n\r\n').encode())
        out.append(content)
        out.append(b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"
