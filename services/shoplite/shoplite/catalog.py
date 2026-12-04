"""The release's OWN pricing code. Deliberately separate from nightwatch/oracle.py, which the verifier uses.

A release may be wrong; the verifier must not share its arithmetic. tests/test_shop.py enforces that this
package never imports the oracle.
"""
from __future__ import annotations

from dataclasses import dataclass

PRICES_PAISE = {"tee": 49900, "mug": 24950, "cap": 29900, "pen": 4950, "bag": 129900, "book": 39950,
                "lamp": 87450, "cable": 9950, "case": 19950, "pad": 14950, "tag": 1950, "sock": 7450}
DISCOUNTS_FULL = {"SAVE10": 10, "VIP20": 20, "WELCOME5": 5}
DISCOUNTS_V2 = {"SAVE10": 10}          # the v2 refactor dropped two codes that were still in use


@dataclass(frozen=True)
class Release:
    name: str
    table: str        # "full" | "v2"
    rounding: str     # "total" (correct) | "per_line" (charges a different amount on some baskets, HTTP stays 200)
    flaky_pct: int = 0  # deterministic by request id: this % of requests fail with HTTP 500 regardless of basket
    flaky_pm: int = 0   # same, in parts per thousand (finer than flaky_pct; used by the operating-characteristics study)
    delay_ms: int = 0   # extra latency added to every checkout (a correct but slow release)


RELEASES = {
    "healthy": Release("healthy", "full", "total"),
    "v2": Release("v2", "v2", "total"),            # the incident: codes missing from the table -> 500
    "v1r": Release("v1r", "full", "per_line"),     # the tempting rollback: green HTTP, wrong charge on some baskets
    "v2fix": Release("v2fix", "full", "total"),    # the genuine single-change fix
    "v1ok": Release("v1ok", "full", "total"),      # an earlier release that was simply correct (clean rollback target)
    "v3": Release("v3", "v2", "total"),            # a later build with the same dropped-codes defect as v2
    "v4": Release("v4", "full", "total", flaky_pct=30),  # a different defect: 30% of requests fail whatever they contain
    "v6": Release("v6", "full", "total", flaky_pct=10),  # H3: a mild defect: 10% of requests fail whatever they contain
    # Operating-characteristics study (docs/OPERATING_CHARACTERISTICS.md): the dropped-codes defect is FIXED, plus one extra defect.
    "v5p5": Release("v5p5", "full", "total", flaky_pm=5),        # 0.5% of requests fail
    "v5p10": Release("v5p10", "full", "total", flaky_pm=10),     # 1%   (exactly the verifier's failure ceiling)
    "v5p30": Release("v5p30", "full", "total", flaky_pm=30),     # 3%
    "v5p60": Release("v5p60", "full", "total", flaky_pm=60),     # 6%
    "v5p100": Release("v5p100", "full", "total", flaky_pm=100),  # 10%
    "v5s60": Release("v5s60", "full", "total", delay_ms=60),     # correct, +60 ms per checkout
    "v5s250": Release("v5s250", "full", "total", delay_ms=250),  # correct, +250 ms per checkout
}


class UnknownProduct(ValueError):
    pass


def subtotal(items: list[tuple[str, int]]) -> int:
    try:
        return sum(PRICES_PAISE[s] * q for s, q in items)
    except KeyError as e:
        raise UnknownProduct(str(e)) from None


def order_total(rel: Release, items: list[tuple[str, int]], code: str | None) -> int:
    sub = subtotal(items)
    if code is None:
        return sub
    if code not in DISCOUNTS_FULL:
        raise UnknownProduct("discount")                      # unknown code: rejected
    table = DISCOUNTS_FULL if rel.table == "full" else DISCOUNTS_V2
    pct = table[code]                                         # KeyError == the v2 incident (unhandled -> HTTP 500)
    return sub - sub * pct // 100


def charge_amount(rel: Release, items: list[tuple[str, int]], code: str | None) -> int:
    if code is None or rel.rounding == "total":
        return order_total(rel, items, code)
    pct = (DISCOUNTS_FULL if rel.table == "full" else DISCOUNTS_V2)[code]
    return sum(PRICES_PAISE[s] * q - PRICES_PAISE[s] * q * pct // 100 for s, q in items)
