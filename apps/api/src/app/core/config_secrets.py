"""Keeps connector credentials out of API answers and out of copied configs."""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

MASK = "********"

_SECRET_KEY = re.compile(r"secret|token|password|passwd|api_?key|private_?key|credential|authorization", re.IGNORECASE)


def _is_secret(key: str, value: Any) -> bool:
    return bool(_SECRET_KEY.search(key)) and value not in (None, "")


def mask_secrets(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The config with every credential replaced by MASK, at any depth."""

    def walk(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: MASK if _is_secret(str(k), x) else walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return walk(config or {})


def without_secrets(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The config with top-level credentials left out, for copies that do not need them."""
    return {k: v for k, v in (config or {}).items() if not _is_secret(str(k), v)}


def restore_masked(new: Optional[Dict[str, Any]], stored: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    What to save when a client sends a config back: a value still showing MASK
    keeps the stored credential; one with nothing stored is dropped.
    """
    old = stored or {}
    out: Dict[str, Any] = {}
    for k, v in (new or {}).items():
        if v == MASK:
            if k in old:
                out[k] = old[k]
        elif isinstance(v, dict):
            out[k] = restore_masked(v, old.get(k) if isinstance(old.get(k), dict) else None)
        else:
            out[k] = v
    return out
