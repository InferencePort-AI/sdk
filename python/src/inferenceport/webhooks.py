"""Verify signed batch and media webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Optional

from ._errors import WebhookError


def verify_webhook(secret: str, timestamp: Optional[str], signature: Optional[str], body: bytes, *, tolerance: float = 300.0) -> Any:
    """Check the `X-InferencePort-Timestamp` and `X-InferencePort-Signature` headers against the raw body.

    Returns the parsed event. Also de-duplicate on the event ID: delivery is at least once.
    """
    # Frameworks return None for a header that was not sent; that is an invalid webhook, not a crash.
    timestamp, signature = str(timestamp or ""), str(signature or "")
    if len(timestamp) > 20 or not (timestamp.isascii() and timestamp.isdigit()) or abs(time.time() - int(timestamp)) > tolerance:
        raise WebhookError("Invalid or stale timestamp")
    expected = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.encode("utf-8", "replace")):
        raise WebhookError("Invalid signature")
    return json.loads(body)
