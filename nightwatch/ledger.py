"""Closed-world ledger join (master spec §3 'Freeze the evidence', §4 'Logical join validation').

Pure function over four row sets. It checks both directions:
every offered request against durable rows, and every durable row against offered keys.
All money is integer minor units. A missing observed value is None, never 0.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

ACCEPT, REJECT = "ACCEPT", "REJECT"


@dataclass(frozen=True)
class Offer:
    req: str
    expected: str  # ACCEPT | REJECT
    amount: int
    currency: str = "INR"


@dataclass(frozen=True)
class Row:
    req: str
    amount: int
    currency: str = "INR"


@dataclass(frozen=True)
class Intent:
    req: str
    state: str  # PENDING | COMMITTED | REJECTED
    amount: int = 0
    currency: str = "INR"


@dataclass(frozen=True)
class Discrepancy:
    req: str
    check: str
    expected: int | None
    actual: int | None


@dataclass(frozen=True)
class LedgerResult:
    discrepancies: tuple[Discrepancy, ...]
    unsettled: int
    closed: bool

    @property
    def harm(self) -> bool:
        """Only a closed-world join may certify harm (R3-05); live discrepancies are provisional."""
        return self.closed and bool(self.discrepancies)


def _index(rows: Iterable, kind: str, out: list[Discrepancy]) -> dict:
    idx: dict = {}
    for r in rows:
        if r.req in idx:
            out.append(Discrepancy(r.req, f"duplicate_{kind}", None, None))
        else:
            idx[r.req] = r
    return idx


def join(
    offers: Sequence[Offer],
    intents: Sequence[Intent],
    orders: Sequence[Row],
    charges: Sequence[Row],
    *,
    closed: bool,
) -> LedgerResult:
    d: list[Discrepancy] = []
    off = {o.req: o for o in offers}
    it = _index(intents, "intent", d)
    od = _index(orders, "order", d)
    ch = _index(charges, "charge", d)
    unsettled = sum(1 for i in it.values() if i.state == "PENDING")

    for req, o in off.items():
        i, order, charge = it.get(req), od.get(req), ch.get(req)
        if o.expected == REJECT:
            if order is not None:
                d.append(Discrepancy(req, "rejected_but_ordered", None, order.amount))
            if charge is not None:
                d.append(Discrepancy(req, "rejected_but_charged", 0, charge.amount))
            continue
        # expected ACCEPT
        if i is None or i.state == "PENDING":
            continue  # unsettled, counted above; never silently passes (see decide())
        if i.state == "REJECTED":
            d.append(Discrepancy(req, "accepted_offer_rejected", o.amount, None))
            continue
        if order is None:
            d.append(Discrepancy(req, "committed_without_order", o.amount, None))
        elif order.amount != o.amount or order.currency != o.currency:
            d.append(Discrepancy(req, "order_amount_mismatch", o.amount, order.amount))
        if charge is None:
            d.append(Discrepancy(req, "committed_without_charge", o.amount, None))
        elif charge.amount != o.amount or charge.currency != o.currency:
            d.append(Discrepancy(req, "charge_amount_mismatch", o.amount, charge.amount))

    # reverse direction: durable rows nobody offered, charge without matching committed order
    for name, idx in (("intent", it), ("order", od), ("charge", ch)):
        for req in idx:
            if req not in off:
                d.append(Discrepancy(req, f"orphan_{name}", None, getattr(idx[req], "amount", None)))
    for req in ch:
        o = off.get(req)
        committed = it.get(req) is not None and it[req].state == "COMMITTED"
        # committed_without_order / rejected_but_charged already cover the other cases
        if o is not None and o.expected == ACCEPT and req not in od and not committed:
            d.append(Discrepancy(req, "charge_without_order", None, ch[req].amount))

    d.sort(key=lambda x: (x.req, x.check))
    return LedgerResult(tuple(d), unsettled, closed)


def swapped_pairs(result: LedgerResult) -> list[tuple[str, str]]:
    """Helper for the UI/tests: equal-total charge swaps show up as two charge mismatches."""
    bad = [x for x in result.discrepancies if x.check == "charge_amount_mismatch"]
    return [(a.req, b.req) for a, b in zip(bad, bad[1:]) if a.expected == b.actual and b.expected == a.actual]
