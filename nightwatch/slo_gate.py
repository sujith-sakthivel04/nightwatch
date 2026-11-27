"""Gates G3: SLO / performance / simulated-cost regression check on the canary.

Both runs (healthy baseline and patched candidate) use the SAME seeded workload inside an
isolated replay network, so the comparison is apples-to-apples. The gate fails closed:
too few requests => INCONCLUSIVE, which the state machine treats as a failed gate.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Sequence

MIN_REQUESTS = 200
ABS_ERROR_RATE_CEILING = 0.01  # candidate error rate <= 1.0%
ERROR_RATE_MARGIN = 0.005  # and <= healthy + 0.5 percentage points
P95_RATIO = 1.20
P99_RATIO = 1.50
THROUGHPUT_FLOOR = 0.90
CPU_PER_1K_RATIO = 1.15  # "simulated cost units" = container CPU-seconds per 1k requests
RSS_RATIO = 1.25
CONSECUTIVE_WINDOWS = 3  # 10 s windows


class Verdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass(frozen=True)
class RunStats:
    requests: int
    error_rate: float
    p95_ms: float
    p99_ms: float
    rps: float
    cpu_s_per_1k: float
    peak_rss_mb: float
    windows: Sequence[tuple[float, float]]  # per-10s (error_rate, p95_ms), time order


@dataclass(frozen=True)
class GateOutcome:
    verdict: Verdict
    failures: tuple[str, ...]


def evaluate(healthy: RunStats, cand: RunStats) -> GateOutcome:
    if cand.requests < MIN_REQUESTS or healthy.requests < MIN_REQUESTS:
        return GateOutcome(Verdict.INCONCLUSIVE, (f"fewer than {MIN_REQUESTS} requests",))
    err_ceiling = min(ABS_ERROR_RATE_CEILING, healthy.error_rate + ERROR_RATE_MARGIN)
    # Never set the ceiling below the absolute floor we allow a healthy system.
    err_ceiling = max(err_ceiling, ERROR_RATE_MARGIN)
    p95_ceiling = P95_RATIO * healthy.p95_ms

    fails: list[str] = []
    if cand.error_rate > err_ceiling:
        fails.append(f"error_rate {cand.error_rate:.4f} > {err_ceiling:.4f}")
    if cand.p95_ms > p95_ceiling:
        fails.append(f"p95 {cand.p95_ms:.1f}ms > {p95_ceiling:.1f}ms")
    if cand.p99_ms > P99_RATIO * healthy.p99_ms:
        fails.append("p99 regression")
    if cand.rps < THROUGHPUT_FLOOR * healthy.rps:
        fails.append("throughput regression")
    if cand.cpu_s_per_1k > CPU_PER_1K_RATIO * healthy.cpu_s_per_1k:
        fails.append("simulated cost (cpu-s per 1k req) regression")
    if cand.peak_rss_mb > RSS_RATIO * healthy.peak_rss_mb:
        fails.append("peak memory regression")

    tail = list(cand.windows)[-CONSECUTIVE_WINDOWS:]
    if len(tail) < CONSECUTIVE_WINDOWS or any(e > err_ceiling or p > p95_ceiling for e, p in tail):
        fails.append(f"last {CONSECUTIVE_WINDOWS} windows are not all within SLO")
    return GateOutcome(Verdict.FAIL if fails else Verdict.PASS, tuple(fails))
