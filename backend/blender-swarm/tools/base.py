"""Minimal tool abstraction shared by every agent."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ContentBlocks = list[dict[str, Any]]

_MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".webp": "image/webp", ".gif": "image/gif"}
IMAGE_EXTENSIONS = tuple(_MEDIA_TYPES)


@dataclass
class ToolOutput:
    content: ContentBlocks
    is_error: bool = False

    @classmethod
    def text(cls, text: str, is_error: bool = False) -> "ToolOutput":
        return cls([{"type": "text", "text": text}], is_error)


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict], ToolOutput]

    def definition(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


def image_block(path: Path) -> dict:
    media_type = _MEDIA_TYPES.get(path.suffix.lower())
    if media_type is None:
        raise ValueError(f"Unsupported image type: {path.suffix}")
    data = base64.standard_b64encode(path.read_bytes()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}
