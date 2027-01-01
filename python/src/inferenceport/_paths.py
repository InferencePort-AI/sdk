from __future__ import annotations

import urllib.parse
from typing import Any


def encode_segment(value: Any, *, slashes: bool = False) -> str:
    """Percent-encode a path parameter, refusing values that would move to another path."""
    text = str(value)
    pieces = text.split("/") if slashes else [text]
    if any(piece in ("", ".", "..") for piece in pieces):
        raise ValueError(f"Invalid path parameter: {text!r}")
    return "/".join(urllib.parse.quote(piece, safe="") for piece in pieces)
