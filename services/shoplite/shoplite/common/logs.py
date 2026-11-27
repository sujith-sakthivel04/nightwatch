"""One JSON object per line on stdout. Constant `msg` templates, variable data in fields.

Keeping `msg` constant is what lets Drain3 template mining work later. User-controlled text
must go in a field, never be interpolated into `msg` (the one deliberate exception is the
admin `emit_log` endpoint, which exists to simulate poisoned logs for IncidentBench).
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from typing import Any

_LOCK = threading.Lock()
_SERVICE = "unknown"
_STREAM = sys.stdout


def configure(service: str, stream: Any = None) -> None:
    global _SERVICE, _STREAM
    _SERVICE = service
    if stream is not None:
        _STREAM = stream


def log(level: str, msg: str, **fields: Any) -> None:
    rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "service": _SERVICE,
           "level": level, "msg": msg, **fields}
    line = json.dumps(rec, separators=(",", ":"), default=str)
    with _LOCK:
        _STREAM.write(line + "\n")
        _STREAM.flush()
