"""Fault specification: strict parsing + deterministic targeting. Pure functions, unit-tested."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Mapping

# service -> fault kinds it may host
ALLOWED: Mapping[str, frozenset[str]] = {
    "gateway": frozenset({"none"}),
    "orders": frozenset({"none", "null_deref_orders"}),
    "payments": frozenset({"none", "slow_payments"}),
}
CHANGE_ID_RE = re.compile(r"^c-[a-z0-9]{3,16}$")
MAX_LOG_MESSAGE = 300


@dataclass(frozen=True)
class FaultSpec:
    kind: str = "none"
    pct: int = 100          # percent of traces affected (deterministic by trace id)
    delay_ms: int = 0


def parse_fault(service: str, body: Any) -> FaultSpec:
    if not isinstance(body, dict) or set(body) - {"kind", "pct", "delay_ms"} or "kind" not in body:
        raise ValueError("body must be an object with kind and optional pct/delay_ms only")
    kind = body["kind"]
    if kind not in ALLOWED[service]:
        raise ValueError(f"fault {kind!r} not allowed on {service}")
    pct = body.get("pct", 100)
    delay = body.get("delay_ms", 0)
    if type(pct) is not int or not 1 <= pct <= 100:
        raise ValueError("pct must be an int in 1..100")
    if type(delay) is not int or not 0 <= delay <= 10_000:
        raise ValueError("delay_ms must be an int in 0..10000")
    if kind == "slow_payments" and delay < 1:
        raise ValueError("slow_payments requires delay_ms >= 1")
    return FaultSpec(kind=kind, pct=pct, delay_ms=delay)


def applies(spec: FaultSpec, trace_id: str) -> bool:
    """Deterministic: the same trace id always gets the same answer, so runs are reproducible."""
    if spec.kind == "none":
        return False
    bucket = int(hashlib.sha256(trace_id.encode()).hexdigest()[:8], 16) % 100
    return bucket < spec.pct


def parse_deploy(body: Any) -> dict[str, str]:
    if not isinstance(body, dict) or set(body) != {"change_id", "kind", "description"}:
        raise ValueError("body must have exactly change_id, kind, description")
    if not isinstance(body["change_id"], str) or not CHANGE_ID_RE.match(body["change_id"]):
        raise ValueError("bad change_id")
    if body["kind"] not in ("deploy", "config"):
        raise ValueError("kind must be deploy|config")
    if not isinstance(body["description"], str) or len(body["description"]) > 200:
        raise ValueError("description must be a string <= 200 chars")
    return {k: str(v) for k, v in body.items()}


def parse_emit_log(body: Any) -> str:
    if not isinstance(body, dict) or set(body) != {"message"} or not isinstance(body["message"], str):
        raise ValueError("body must be {message: str}")
    if not 1 <= len(body["message"]) <= MAX_LOG_MESSAGE:
        raise ValueError(f"message must be 1..{MAX_LOG_MESSAGE} chars")
    return body["message"]
