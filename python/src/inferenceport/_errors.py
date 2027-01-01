from __future__ import annotations

from typing import Any, Optional


class InferencePortError(Exception):
    """Base class for every error this library raises."""


class ConnectionFailed(InferencePortError):
    """The server could not be reached, or the connection dropped."""


class APIError(InferencePortError):
    """The server answered with an error."""

    def __init__(self, status: int, message: str, body: Any = None, request_id: Optional[str] = None,
                 retry_after: Optional[float] = None) -> None:
        super().__init__(f"{status}: {message}" if status else message)
        self.status = status
        self.message = message
        self.body = body
        self.request_id = request_id
        self.retry_after = retry_after


class JobFailedError(InferencePortError):
    """A video, 3D or audio job finished as failed. `job` is the last answer."""

    def __init__(self, job: Any) -> None:
        error = job.get("error") if isinstance(job, dict) else None
        if isinstance(error, dict):
            error = error.get("message")
        super().__init__(f"Job failed: {error or 'unknown error'}")
        self.job = job


class WebhookError(InferencePortError):
    """A webhook had a bad signature or a stale timestamp."""


def message_from(body: Any, fallback: str) -> str:
    if isinstance(body, dict):
        for key in ("detail", "error", "message"):
            value = body.get(key)
            if isinstance(value, str) and value:
                return value
            if isinstance(value, dict) and isinstance(value.get("message"), str):
                return value["message"]
            if isinstance(value, list) and value:
                return "; ".join(str(item.get("msg", item)) if isinstance(item, dict) else str(item)
                                 for item in value)
    return fallback
