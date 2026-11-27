"""Frozen workload: the same offers, byte for byte, for every arm. Expected outcomes come from the independent oracle."""
from __future__ import annotations

import hashlib
import json
import random
import uuid
from dataclasses import dataclass

from nightwatch import oracle

NS = uuid.UUID("a1c3b2d4-0000-4000-8000-00000000f00d")
SKUS = sorted(oracle.PRICES_PAISE)
CODES = [None] * 8 + ["SAVE10"] * 4 + ["VIP20"] * 3 + ["WELCOME5"] * 3          # 40% none, 20/15/15% codes


@dataclass(frozen=True)
class Protocol:
    seed: int = 1101
    warm: int = 150               # 15 s at 10/s
    measure: int = 600            # 60 s at 10/s  (the verifier requires exactly this many)
    challenge: int = 60           # fixed multi-line discount baskets, appended after MEASURE; in the ledger, not in p95/failure rates
    rate: float = 10.0
    deadline_s: float = 2.0       # client deadline: a timeout is a failure charged at this latency


@dataclass(frozen=True)
class OfferSpec:
    slot: int
    req: str
    phase: str                    # WARM | MEASURE | CHALLENGE
    items: tuple[tuple[str, int], ...]
    code: str | None
    expected: str                 # ACCEPT | REJECT
    amount: int

    def body(self) -> bytes:
        d = {"request_id": self.req, "items": [{"sku": s, "qty": q} for s, q in self.items]}
        if self.code:
            d["discount_code"] = self.code
        return json.dumps(d, separators=(",", ":"), sort_keys=True).encode()

    def basket_json(self) -> list:
        return [{"sku": s, "qty": q} for s, q in self.items] + ([{"discount": self.code}] if self.code else [])


def make_offers(p: Protocol) -> list[OfferSpec]:
    rng = random.Random(p.seed)
    out = []
    for slot in range(p.warm + p.measure):
        items = tuple((rng.choice(SKUS), rng.randint(1, 4)) for _ in range(rng.randint(1, 3)))
        code = rng.choice(CODES)
        roll = rng.random()
        if roll < 0.05:
            items = (("nosuch", 1),) + items[1:]                       # business-invalid product
        elif roll < 0.09:
            code = "BOGUS1"                                           # business-invalid code
        verdict, amount = oracle.expected(list(items), code)
        out.append(OfferSpec(slot, str(uuid.uuid5(NS, f"{p.seed}:{slot}")), "WARM" if slot < p.warm else "MEASURE",
                             items, code, verdict, amount))
    # CHALLENGE: a coverage guarantee, independent of the candidate. Every discount code x multi-line baskets, because a
    # replay can only refute what its workload exercises (a 1% defect can hide in 36 random offers).
    crng = random.Random(p.seed ^ 0xC0FFEE)
    for i in range(p.challenge):
        slot = p.warm + p.measure + i
        items = tuple((crng.choice(SKUS), crng.randint(1, 3)) for _ in range(crng.randint(2, 3)))
        code = ("SAVE10", "VIP20", "WELCOME5")[i % 3]
        verdict, amount = oracle.expected(list(items), code)
        out.append(OfferSpec(slot, str(uuid.uuid5(NS, f"{p.seed}:{slot}")), "CHALLENGE", items, code, verdict, amount))
    return out


def workload_digest(offers: list[OfferSpec]) -> str:
    h = hashlib.sha256()
    for o in offers:
        h.update(f"{o.slot}|{o.req}|{o.phase}|{o.body().decode()}|{o.expected}|{o.amount}\n".encode())
    return h.hexdigest()
