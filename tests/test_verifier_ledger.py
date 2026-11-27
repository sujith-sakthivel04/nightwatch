"""Release-gate fixtures from the three audits: each false green must fail, the healthy case must pass."""
import dataclasses
import math
from fractions import Fraction

from nightwatch.ledger import Intent, LedgerResult, Offer, Row, join, swapped_pairs
from nightwatch.verifier import KINDS, Arm, Profile, decide

ALL = frozenset(KINDS)
CLEAN = LedgerResult((), 0, True)
ERR = Profile("error", Fraction(5, 1000), 700_000)
LAT = Profile("latency", Fraction(5, 1000), 700_000)


def arm(label, failed=0, p95=700_000, **kw):
    base = dict(label=label, offered=600, issued=600, failed=failed, timeouts=0, p95_us=p95,
                unsettled=0, closures=ALL, ledger=CLEAN)
    base.update(kw)
    return Arm(**base)


def nearest_rank_p95(durs):
    s = sorted(durs)
    return s[math.ceil(0.95 * len(s)) - 1]


def three(b, c, f, prof=ERR):
    return decide([b, c, f], prof)


# ---------- verdicts ----------
def test_healthy_intervention_passes():
    v = three(arm("B", 90), arm("C", 84), arm("F", 3))
    assert v.decision == "VERIFIED_REPLAY"


def test_worse_f_is_refused_not_verified():  # R1-01: interval-excludes-zero accepted either sign
    v = three(arm("B", 90), arm("C", 84), arm("F", 200))
    assert v.decision == "REFUSED" and "gain_vs_B" in v.failed_rules


def test_recovered_control_is_inconclusive():  # control did not reproduce the injury
    v = three(arm("B", 90), arm("C", 2), arm("F", 2))
    assert (v.decision, v.reason) == ("INCONCLUSIVE", "CONTROL_NOT_INJURED")


def test_b_c_drift_is_inconclusive():
    v = three(arm("B", 90), arm("C", 60), arm("F", 2))
    assert v.reason == "CONTROL_DRIFT"


def test_marginal_gain_refused():  # injured controls, F barely better and still above 1%
    v = three(arm("B", 90), arm("C", 84), arm("F", 70))
    assert v.decision == "REFUSED"


def test_p95_masks_four_percent_timeouts():  # R3-02, the headline counterexample
    durs = [800_000] * 576 + [2_000_000] * 24
    p95 = nearest_rank_p95(durs)
    assert p95 == 800_000  # the trap: p95 alone looks fine
    f = arm("F", failed=24, p95=p95, timeouts=24)  # 4% customer failure
    b, c = arm("B", 90, p95=1_600_000), arm("C", 84, p95=1_600_000)
    v = decide([b, c, f], LAT)
    assert v.decision == "REFUSED" and "f_failure_ceiling" in v.failed_rules


def test_latency_pass_requires_both_guardrails():
    b, c = arm("B", 0, p95=1_600_000), arm("C", 0, p95=1_650_000)
    assert decide([b, c, arm("F", 0, p95=760_000)], LAT).decision == "VERIFIED_REPLAY"
    assert decide([b, c, arm("F", 0, p95=1_500_000)], LAT).decision == "REFUSED"


def test_error_pass_also_needs_latency_guardrail():
    v = three(arm("B", 90), arm("C", 84), arm("F", 3, p95=5_000_000))
    assert v.decision == "REFUSED" and "f_p95_guardrail" in v.failed_rules


def test_missing_closure_blocks_pass():
    for kind in KINDS:
        v = three(arm("B", 90), arm("C", 84), arm("F", 3, closures=ALL - {kind}))
        assert v.decision == "INCONCLUSIVE" and v.reason == "INCOMPLETE_CLOSURE"


def test_unissued_offers_fail_fidelity():
    assert three(arm("B", 90), arm("C", 84), arm("F", 3, issued=599)).reason == "WORKLOAD_FIDELITY"


def test_unsettled_blocks_pass():
    assert three(arm("B", 90), arm("C", 84), arm("F", 3, unsettled=1)).reason == "UNSETTLED_LEDGER"


def test_twin_fidelity_blocks():
    assert three(arm("B", 90, fidelity_ok=False), arm("C", 84), arm("F", 3)).reason == "TWIN_FIDELITY"


def test_missing_arm_label_inconclusive():
    assert decide([arm("B", 90), arm("C", 84), arm("C", 3)], ERR).reason == "ARMS_INCOMPLETE"


def test_zero_p95_baseline_blocks():
    assert decide([arm("B", 90), arm("C", 84), arm("F", 3)],
                  dataclasses.replace(ERR, healthy_p95_us=0)).reason == "NO_HEALTHY_BASELINE"


# ---------- ledger ----------
def offers(n=4):
    return [Offer(f"r{i}", "ACCEPT", 1000 * (i + 1)) for i in range(n)]


def good(n=4):
    o = offers(n)
    return (o, [Intent(x.req, "COMMITTED", x.amount) for x in o],
            [Row(x.req, x.amount) for x in o], [Row(x.req, x.amount) for x in o])


def test_clean_ledger_has_no_discrepancy():
    o, i, od, ch = good()
    assert join(o, i, od, ch, closed=True).discrepancies == ()


def test_swapped_charges_with_equal_total_are_named():  # R2-02: aggregate totals still balance
    o, i, od, ch = good()
    ch[0], ch[1] = Row("r0", 2000), Row("r1", 1000)
    assert sum(c.amount for c in ch) == sum(x.amount for x in o)
    r = join(o, i, od, ch, closed=True)
    assert {d.req for d in r.discrepancies} == {"r0", "r1"} and r.harm
    assert swapped_pairs(r) == [("r0", "r1")]


def test_charge_without_order_and_order_without_charge():
    o, i, od, ch = good()
    od.pop(0); ch.pop(1)
    checks = {d.check for d in join(o, i, od, ch, closed=True).discrepancies}
    assert {"committed_without_order", "committed_without_charge"} <= checks


def test_rejected_offer_must_not_be_charged():
    o = [Offer("x", "REJECT", 0)]
    r = join(o, [Intent("x", "REJECTED")], [], [Row("x", 500)], closed=True)
    assert [d.check for d in r.discrepancies] == ["rejected_but_charged"]


def test_orphan_rows_found_in_reverse_direction():
    o, i, od, ch = good(1)
    r = join(o, i, od, ch + [Row("ghost", 5)], closed=True)
    assert [d.check for d in r.discrepancies] == ["orphan_charge"]


def test_duplicate_rows_flagged():
    o, i, od, ch = good(1)
    r = join(o, i, od, ch + [Row("r0", 1000)], closed=True)
    assert "duplicate_charge" in {d.check for d in r.discrepancies}


def test_wrong_currency_flagged():
    o, i, od, ch = good(1)
    ch[0] = Row("r0", 1000, "USD")
    assert join(o, i, od, ch, closed=True).harm


def test_pending_intent_is_unsettled_not_discrepancy():
    o, i, od, ch = good(1)
    r = join(o, [Intent("r0", "PENDING")], [], [], closed=True)
    assert r.unsettled == 1 and r.discrepancies == ()


def test_open_ledger_discrepancy_is_provisional():  # R3-05: transient state must not become refusal
    o, i, od, ch = good(1)
    r = join(o, i, [], ch, closed=False)
    assert r.discrepancies and not r.harm


# ---------- the centerpiece: green HTTP, wrong money ----------
def test_green_http_wrong_charge_is_refused_even_when_performance_passes():
    o, i, od, ch = good()
    ch[2] = Row("r2", 2999)  # one basket charged wrong
    bad_ledger = join(o, i, od, ch, closed=True)
    f = arm("F", failed=3, ledger=bad_ledger)  # HTTP looks recovered
    v = three(arm("B", 90), arm("C", 84), f)
    assert v.decision == "REFUSED" and v.reason == "BUSINESS_MISMATCH"
    assert v.mismatch.req == "r2" and v.mismatch.expected == 3000 and v.mismatch.actual == 2999


def test_business_harm_wins_over_missing_performance_evidence():
    o, i, od, ch = good()
    ch[0] = Row("r0", 1)
    f = arm("F", failed=3, closures=frozenset(), ledger=join(o, i, od, ch, closed=True))
    assert three(arm("B", 90), arm("C", 84), f).decision == "REFUSED"


def test_latency_guardrail_tolerates_host_noise_but_not_a_real_slowdown():
    """healthy p95 = 0.7s. A correct fix measured 1.86x slower (the kind of host jitter seen on the Windows harness) must not be
    refused; a 2.14x slowdown must be, with the guardrail named."""
    from nightwatch.verifier import Profile
    assert Profile.__dataclass_fields__["f_p95_mult"].default == Fraction(2)
    ok = three(arm("B", 90), arm("C", 84), arm("F", 0, p95=1_300_000))
    assert ok.decision == "VERIFIED_REPLAY", ok
    slow = three(arm("B", 90), arm("C", 84), arm("F", 0, p95=1_500_000))
    assert slow.decision == "REFUSED" and slow.failed_rules == ("f_p95_guardrail",)
