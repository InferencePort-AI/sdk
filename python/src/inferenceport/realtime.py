"""Realtime (WebSocket) sessions. Speaks the OpenAI Realtime protocol.

    pip install "inferenceport[realtime]"

    async with connect(client, "gpt-realtime-2.1-mini") as socket:
        await socket.send(json.dumps({...}))
"""

from __future__ import annotations

from typing import Any, Dict
from urllib.parse import urlencode

from . import _config
from ._errors import InferencePortError


def url(client: Any, model: str) -> str:
    if not _config.safe_for_credentials(client.base_url):
        raise InferencePortError("Refusing to send a credential over plain HTTP.")
    scheme, rest = client.base_url.split("://", 1)
    return f"{'wss' if scheme == 'https' else 'ws'}://{rest}/v1/realtime?{urlencode({'model': model})}"


def headers(client: Any) -> Dict[str, str]:
    if not client.api_key:
        raise InferencePortError("No credential.")
    out = {"Authorization": f"Bearer {client.api_key}"}
    if client.org:
        out["X-InferencePort-Org"] = client.org
    return out


def connect(client: Any, model: str, **kwargs: Any) -> Any:
    try:
        from websockets.asyncio.client import connect as ws_connect
    except ImportError as error:
        raise InferencePortError('Install the realtime extra: pip install "inferenceport[realtime]"') from error
    return ws_connect(url(client, model), additional_headers=headers(client), subprotocols=["realtime"], **kwargs)
