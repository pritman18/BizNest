"""Active-business context and persistence for the single-user desktop app."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import data_dir

_ACTIVE_BUSINESS_ID: int | None = None
_CONTEXT_FILE = data_dir() / "active_business.json"


def get_active_business_id() -> int:
    global _ACTIVE_BUSINESS_ID
    if _ACTIVE_BUSINESS_ID is not None:
        return _ACTIVE_BUSINESS_ID
    try:
        data = json.loads(_CONTEXT_FILE.read_text(encoding="utf-8"))
        value = int(data.get("business_id", 1))
        _ACTIVE_BUSINESS_ID = value if value > 0 else 1
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        _ACTIVE_BUSINESS_ID = 1
    return _ACTIVE_BUSINESS_ID


def set_active_business_id(business_id: int) -> None:
    global _ACTIVE_BUSINESS_ID
    value = int(business_id)
    if value <= 0:
        raise ValueError("Business ID must be a positive integer.")
    _ACTIVE_BUSINESS_ID = value
    _CONTEXT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = _CONTEXT_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps({"business_id": value}, indent=2), encoding="utf-8")
    os.replace(temporary, _CONTEXT_FILE)
