"""Tiny Prometheus text-exposition registry (counter + histogram + process gauges).

Hand-rolled on purpose: ~50 lines, no dependency, and every series is explainable.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
KNOWN_ROUTES = frozenset({"/checkout", "/orders", "/charge", "/healthz", "/metrics"})


class Metrics:
    def __init__(self, service: str) -> None:
        self.service = service
        self._lock = threading.Lock()
        self._count: dict[tuple[str, int], int] = defaultdict(int)
        self._hist: dict[str, list[int]] = defaultdict(lambda: [0] * (len(BUCKETS) + 1))
        self._sum: dict[str, float] = defaultdict(float)

    def observe(self, path: str, status: int, seconds: float) -> None:
        route = path if path in KNOWN_ROUTES else "other"   # cardinality guard
        with self._lock:
            self._count[(route, status)] += 1
            row = self._hist[route]
            for i, b in enumerate(BUCKETS):
                if seconds <= b:
                    row[i] += 1
            row[-1] += 1                                    # +Inf == total count
            self._sum[route] += seconds

    def render(self) -> str:
        s = self.service
        out = ["# TYPE http_requests_total counter"]
        with self._lock:
            for (route, status), n in sorted(self._count.items()):
                out.append(f'http_requests_total{{service="{s}",route="{route}",status="{status}"}} {n}')
            out.append("# TYPE http_request_duration_seconds histogram")
            for route, row in sorted(self._hist.items()):
                for b, n in zip(BUCKETS, row):
                    out.append(f'http_request_duration_seconds_bucket{{service="{s}",route="{route}",le="{b}"}} {n}')
                out.append(f'http_request_duration_seconds_bucket{{service="{s}",route="{route}",le="+Inf"}} {row[-1]}')
                out.append(f'http_request_duration_seconds_sum{{service="{s}",route="{route}"}} {self._sum[route]:.6f}')
                out.append(f'http_request_duration_seconds_count{{service="{s}",route="{route}"}} {row[-1]}')
        out.append("# TYPE process_cpu_seconds_total counter")
        out.append(f'process_cpu_seconds_total{{service="{s}"}} {time.process_time():.3f}')
        out.append("# TYPE process_resident_memory_bytes gauge")
        out.append(f'process_resident_memory_bytes{{service="{s}"}} {_rss_bytes()}')
        return "\n".join(out) + "\n"


def _rss_bytes() -> int:
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0
