"""Seeded, stdlib-only load generator for ShopLite.

Deterministic request *content* (items, discount codes) for a given seed. Arrival times use a
fixed schedule (i / rps), not random sleeps, so replays are comparable.

  python -m bench.loadgen --target http://localhost:8000 --seed 1101 --rps 20 --duration 30
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import random
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

CODES = [None, None, "SAVE10", "VIP20", "WELCOME5"]  # 40% no code, 20% each of three codes


def make_request(rng: random.Random) -> dict[str, Any]:
    items = [{"sku": f"sku-{rng.randint(1, 50)}", "qty": rng.randint(1, 3), "price_cents": rng.randint(199, 9999)}
             for _ in range(rng.randint(1, 4))]
    body: dict[str, Any] = {"items": items}
    code = rng.choice(CODES)
    if code:
        body["discount_code"] = code
    return body


def trace_id_for(seed: int, i: int) -> str:
    """Seeded trace id: fault targeting hashes the trace id, so this makes runs bit-reproducible."""
    return hashlib.sha256(f"{seed}:{i}".encode()).hexdigest()[:32]


def one(target: str, body: dict[str, Any], trace_id: str, timeout: float = 5.0) -> tuple[int, float]:
    p = urlsplit(target)
    conn = http.client.HTTPConnection(p.hostname or "", p.port or 80, timeout=timeout)
    start = time.perf_counter()
    try:
        conn.request("POST", "/checkout", body=json.dumps(body), headers={"content-type": "application/json", "x-trace-id": trace_id})
        status = conn.getresponse().status
    except (OSError, TimeoutError):
        status = 0
    finally:
        conn.close()
    return status, (time.perf_counter() - start) * 1000


def run(target: str, seed: int, rps: int, duration_s: int) -> dict[str, Any]:
    rng = random.Random(seed)
    total = rps * duration_s
    bodies = [make_request(rng) for _ in range(total)]
    results: list[tuple[int, float]] = []
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=min(64, rps * 3)) as pool:
        futures = []
        for i, b in enumerate(bodies):
            delay = t0 + i / rps - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            futures.append(pool.submit(one, target, b, trace_id_for(seed, i)))
        results = [f.result() for f in futures]
    lat = sorted(ms for _, ms in results)
    errors = sum(1 for s, _ in results if s != 200)
    return {"requests": total, "error_rate": round(errors / total, 4),
            "p50_ms": round(statistics.median(lat), 1), "p95_ms": round(lat[int(0.95 * (total - 1))], 1)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rps", type=int, default=20)
    ap.add_argument("--duration", type=int, default=30)
    a = ap.parse_args()
    print(json.dumps(run(a.target, a.seed, a.rps, a.duration)))
