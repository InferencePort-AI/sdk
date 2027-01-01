"""Credential, base URL and organization resolution (see docs/behavior.md)."""

from __future__ import annotations

import os
from typing import NamedTuple, Optional
from urllib.parse import urlsplit

from ._errors import InferencePortError

DEFAULT_BASE_URL = "https://api.inferenceport.ai"


class Settings(NamedTuple):
    api_key: Optional[str]
    base_url: str
    org: Optional[str]


def _env(*names: str) -> Optional[str]:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def resolve(api_key: Optional[str], base_url: Optional[str], org: Optional[str]) -> Settings:
    # A key read from a file or secret store often ends in a newline, which is not allowed in a header.
    key = (api_key or "").strip() or _env("INFERENCEPORT_API_KEY", "IP_API_KEY")
    if key and not (key.isascii() and key.isprintable()):
        # Checked here because http.client and fetch quote the whole header, key included, in their error.
        raise InferencePortError("The API key contains a line break or another character that cannot be sent. Copy it again.")
    url = (base_url or "").strip() or _env("INFERENCEPORT_BASE_URL") or DEFAULT_BASE_URL
    organization = org or _env("INFERENCEPORT_ORG")
    return Settings(key, url.rstrip("/"), organization.strip().lower() if organization else None)


def safe_for_credentials(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" or (parts.hostname or "") in ("localhost", "127.0.0.1", "::1")
