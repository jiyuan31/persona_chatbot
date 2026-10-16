from typing import Any

from pydantic import BaseModel


class AccessibilityUpdateRequest(BaseModel):
    values: dict[str, Any]


class AccessibilityResponse(BaseModel):
    id: str | None = None
    version: int = 1
    values: dict[str, Any]