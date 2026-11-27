"""Finite-workload verifier (master spec §3 'Finite-workload decision' + Round 3 corrections).

Decides VERIFIED_REPLAY / REFUSED / INCONCLUSIVE for ONE B/C/F experiment from integer counts.
No inference, no floats in comparisons: everything is exact rational arithmetic.
Order (spec): closed F business harm -> REFUSED; incomplete prerequisite -> INCONCLUSIVE;
valid controls + failed target -> REFUSED; everything passes -> VERIFIED_REPLAY.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Literal, Sequence

from .ledger import Discrepancy, LedgerResult

Decision = Literal["VERIFIED_REPLAY", "REFUSED", "INCONCLUSIVE"]
KINDS = ("WORKLOAD", "DRIVER", "LEDGER", "TELEMETRY")


@dataclass(frozen=True)
class Arm:
    label: str  # B | C | F
    offered: int
    issued: int
    failed: int  # customer-visible failures INCLUDING timeouts (they never leave the denominator)
    timeouts: int
    p95_us: int | None  # nearest-rank over ALL offered slots, timeouts charged the client deadline
    unsettled: int
    closures: frozenset[str]  # which of KINDS were closed and hash-verified for this run/attempt
    ledger: LedgerResult | None = None
    fidelity_ok: bool = True  # twin reproduced declared retry/timeout signature (B/C)

    @property
    def fail_frac(self) -> Fraction:
        return Fraction(self.failed, self.offered)


@dataclass(frozen=True)
class Profile:
    symptom: Literal["error", "latency"]
    healthy_fail: Fraction  # healthy customer-failure fraction, must be <= 1%
    healthy_p95_us: int  # must be positive
    injury_pp: Fraction = Fraction(5, 100)
    drift_pp: Fraction = Fraction(2, 100)
    min_gain_pp: Fraction = Fraction(5, 100)
    max_fail: Fraction = Fraction(1, 100)  # F ceiling, applies to BOTH symptoms (R3-02)
    # Catastrophic-latency guardrail, NOT a precision latency test. At 1.2x it falsely refused correct fixes on a noisy host: in 18
    # full-protocol receipts from the Windows/Docker harness the ratio F/healthy for known-good fixes reached 1.73 (host jitter).
    # 2x still refuses fixes that are materially slower; the symptom-specific gain rules carry the real recovery decision.
    f_p95_mult: Fraction = Fraction(2)
    latency_injury_mult: int = 2
    latency_ratio: tuple[Fraction, Fraction] = (Fraction(85, 100), Fraction(115, 100))
    latency_gain: Fraction = Fraction(85, 100)
    required_offered: int = 600


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: str
    failed_rules: tuple[str, ...] = ()
    mismatch: Discrepancy | None = None
    detail: dict = field(default_factory=dict)


def _inc(reason: str, *rules: str) -> Verdict:
    return Verdict("INCONCLUSIVE", reason, tuple(rules))


def decide(arms: Sequence[Arm], prof: Profile) -> Verdict:
    by = {a.label: a for a in arms}
    # 0. Structure: exactly three distinct labels
    if sorted(by) != ["B", "C", "F"] or len(arms) != 3:
        return _inc("ARMS_INCOMPLETE", "three_labels")
    B, C, F = by["B"], by["C"], by["F"]

    # 1. A CLOSED positive business finding on F wins, even if performance evidence is unusable
    if F.ledger is not None and F.ledger.harm:
        first = F.ledger.discrepancies[0]
        return Verdict("REFUSED", "BUSINESS_MISMATCH", ("ledger_f",), first,
                       {"count": len(F.ledger.discrepancies)})

    # 2. Prerequisites. Anything missing/unsettled/unfaithful => INCONCLUSIVE, never a pass.
    if prof.healthy_p95_us <= 0:
        return _inc("NO_HEALTHY_BASELINE", "healthy_p95_positive")
    if prof.healthy_fail > prof.max_fail:
        return _inc("UNHEALTHY_BASELINE", "healthy_fail_ceiling")
    for a in arms:
        if set(KINDS) - set(a.closures):
            return _inc("INCOMPLETE_CLOSURE", f"closure_{a.label}")
        if a.offered != prof.required_offered or a.issued != a.offered:
            return _inc("WORKLOAD_FIDELITY", f"fidelity_{a.label}")
        if a.unsettled or (a.ledger is not None and a.ledger.unsettled):
            return _inc("UNSETTLED_LEDGER", f"unsettled_{a.label}")
        if a.ledger is None or not a.ledger.closed:
            return _inc("LEDGER_NOT_CLOSED", f"ledger_{a.label}")
        if a.p95_us is None:
            return _inc("NO_P95", f"p95_{a.label}")
    if not (B.fidelity_ok and C.fidelity_ok):
        return _inc("TWIN_FIDELITY", "twin_fidelity")
    # B and C business damage is context, not refusal of F; but F's ledger must be clean (checked above)

    # 3. Control validity: both controls must reproduce the injury, and agree with each other
    if prof.symptom == "error":
        floor = prof.healthy_fail + prof.injury_pp
        for a in (B, C):
            if a.fail_frac < floor:
                return _inc("CONTROL_NOT_INJURED", f"injury_{a.label}")
        if abs(B.fail_frac - C.fail_frac) > prof.drift_pp:
            return _inc("CONTROL_DRIFT", "drift_B_C")
    else:
        for a in (B, C):
            if a.p95_us < prof.latency_injury_mult * prof.healthy_p95_us:
                return _inc("CONTROL_NOT_INJURED", f"injury_{a.label}")
        ratio = Fraction(B.p95_us, C.p95_us)
        if not (prof.latency_ratio[0] <= ratio <= prof.latency_ratio[1]):
            return _inc("CONTROL_DRIFT", "drift_B_C")

    # 4. Recovery thresholds on F (valid inputs, so failure here is a REFUSAL)
    failed: list[str] = []
    if F.fail_frac > prof.max_fail:
        failed.append("f_failure_ceiling")  # applies to both symptoms
    if F.p95_us > prof.f_p95_mult * prof.healthy_p95_us:
        failed.append("f_p95_guardrail")  # applies to both symptoms
    if prof.symptom == "error":
        for a in (B, C):
            if a.fail_frac - F.fail_frac < prof.min_gain_pp:  # direction matters: worse F is negative
                failed.append(f"gain_vs_{a.label}")
    else:
        for a in (B, C):
            if Fraction(F.p95_us, a.p95_us) > prof.latency_gain:
                failed.append(f"gain_vs_{a.label}")
    if failed:
        return Verdict("REFUSED", "RECOVERY_THRESHOLD", tuple(failed))
    return Verdict("VERIFIED_REPLAY", "ALL_CHECKS_PASSED")
