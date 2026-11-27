"""Environment-driven config. Everything has a safe default; nothing is read at import time."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class Config:
    service: str
    orders_url: str = "http://orders:8000"
    payments_url: str = "http://payments:8000"
    orders_timeout_s: float = 2.5       # gateway -> orders (must exceed orders -> payments)
    payments_timeout_s: float = 1.0     # orders -> payments
    payments_retries: int = 0           # retry-storm scenarios raise this (Phase 2)
    admin_enabled: bool = False
    admin_token: str = ""

    @staticmethod
    def from_env(env: Mapping[str, str]) -> "Config":
        service = env.get("SERVICE_NAME", "")
        if service not in {"gateway", "orders", "payments"}:
            raise ValueError(f"SERVICE_NAME must be gateway|orders|payments, got {service!r}")
        retries = int(env.get("PAYMENTS_RETRIES", "0"))
        if not 0 <= retries <= 5:
            raise ValueError("PAYMENTS_RETRIES must be 0..5")
        enabled = env.get("NW_ADMIN", "0") == "1"
        token = env.get("NW_ADMIN_TOKEN", "")
        if enabled and len(token) < 8:
            raise ValueError("NW_ADMIN=1 requires NW_ADMIN_TOKEN of at least 8 characters")
        return Config(
            service=service,
            orders_url=env.get("ORDERS_URL", "http://orders:8000"),
            payments_url=env.get("PAYMENTS_URL", "http://payments:8000"),
            orders_timeout_s=float(env.get("ORDERS_TIMEOUT_S", "2.5")),
            payments_timeout_s=float(env.get("PAYMENTS_TIMEOUT_S", "1.0")),
            payments_retries=retries,
            admin_enabled=enabled,
            admin_token=token,
        )
