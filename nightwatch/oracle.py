"""Independent price oracle for the verifier. Shares no code with services/shoplite.

Contract: total = subtotal - floor(subtotal * pct / 100), in paise. Expressed with exact rational arithmetic
so it cannot share a rounding mistake with the release's integer code.
"""
from __future__ import annotations

import math
from fractions import Fraction

PRICES_PAISE = {"tee": 49900, "mug": 24950, "cap": 29900, "pen": 4950, "bag": 129900, "book": 39950,
                "lamp": 87450, "cable": 9950, "case": 19950, "pad": 14950, "tag": 1950, "sock": 7450}
CODES = {"SAVE10": 10, "VIP20": 20, "WELCOME5": 5}


def expected(items: list[tuple[str, int]], code: str | None) -> tuple[str, int]:
    """Return ("ACCEPT", total_paise) or ("REJECT", 0)."""
    if not items or any(s not in PRICES_PAISE or not 1 <= q <= 99 for s, q in items):
        return "REJECT", 0
    if code is not None and code not in CODES:
        return "REJECT", 0
    sub = sum(PRICES_PAISE[s] * q for s, q in items)
    if code is None:
        return "ACCEPT", sub
    kept = Fraction(100 - CODES[code], 100) * sub        # amount the customer keeps paying, exact
    return "ACCEPT", math.ceil(kept)                      # == sub - floor(sub*pct/100)
