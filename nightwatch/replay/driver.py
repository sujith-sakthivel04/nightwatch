"""Open-loop driver. Offers fire on schedule regardless of responses; latency is measured from the SCHEDULED time
(no coordinated omission); a timeout is charged the client deadline and stays in the denominator."""
from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass

from .workload import OfferSpec


@dataclass(frozen=True)
class Attempt:
    slot: int
    outcome: str          # ACCEPTED | REJECTED | CONFLICT | UNKNOWN
    elapsed_us: int
    http: int | None      # None == timeout / connection failure
    timeout: bool


def p95_nearest_rank(values: list[int]) -> int | None:
    if not values:
        return None
    s = sorted(values)
    return s[math.ceil(0.95 * len(s)) - 1]


async def _post(host: str, port: int, body: bytes) -> int:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        writer.write(b"POST /checkout HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nConnection: close\r\n"
                     b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        await writer.drain()
        head = await reader.readline()
        await reader.read()                      # drain until close
        return int(head.split()[1])
    finally:
        writer.close()


async def drive(host: str, port: int, offers: list[OfferSpec], rate: float, deadline_s: float) -> list[Attempt]:
    loop = asyncio.get_running_loop()
    t0 = loop.time() + 0.25
    results: list[Attempt] = []

    async def one(o: OfferSpec) -> None:
        sched = t0 + o.slot / rate
        await asyncio.sleep(max(0.0, sched - loop.time()))
        remaining = max(0.001, sched + deadline_s - loop.time())
        try:
            status = await asyncio.wait_for(_post(host, port, o.body()), remaining)
            us = int((loop.time() - sched) * 1e6)
            outcome = {200: "ACCEPTED", 422: "REJECTED", 409: "CONFLICT"}.get(status, "UNKNOWN")
            results.append(Attempt(o.slot, outcome, us, status, False))
        except (asyncio.TimeoutError, OSError, ValueError, IndexError):
            results.append(Attempt(o.slot, "UNKNOWN", int(deadline_s * 1e6), None, True))

    await asyncio.gather(*(one(o) for o in offers))
    return sorted(results, key=lambda a: a.slot)


def is_failure(expected: str, a: Attempt) -> bool:
    return a.outcome != ("ACCEPTED" if expected == "ACCEPT" else "REJECTED")
