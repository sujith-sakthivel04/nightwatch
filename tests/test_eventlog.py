from datetime import datetime, timedelta, timezone

import pytest

from nightwatch.eventlog import (IdempotencyConflict, InMemoryEventLog, LeaseHeld, SeqConflict, StaleEpoch,
                                 TerminalIncident)
from nightwatch.states import EventKind as K, IllegalTransition, PreconditionFailed, State as S, idem_key

T0 = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
TTL = timedelta(seconds=45)
INC = "inc-1"


class Run:
    """Tiny driver that tracks expected_seq like a real worker would."""

    def __init__(self, log, epoch):
        self.log, self.epoch = log, epoch

    def add(self, kind, step, payload, inputs=None):
        seq = len(self.log.events(INC)) + 1
        return self.log.append(INC, expected_seq=seq, kind=kind, key=idem_key(INC, step, inputs or payload),
                               epoch=self.epoch, payload=payload)

    def move(self, frm, to, reason=None):
        p = {"from": frm.value, "to": to.value}
        if reason:
            p["reason"] = reason
        return self.add(K.STATE_CHANGED, f"move-{to.value}-{len(self.log.events(INC))}", p)


@pytest.fixture
def run():
    log = InMemoryEventLog()
    log.create(INC)
    return Run(log, log.acquire_lease(INC, "A", T0, TTL))


def test_happy_path_to_verified_enforces_every_precondition(run):
    with pytest.raises(PreconditionFailed):
        run.move(S.DETECTED, S.LOCALIZED)                           # no localizer result yet
    run.add(K.LOCALIZER_RESULT, "loc", {"ambiguous": False})
    run.move(S.DETECTED, S.LOCALIZED)
    run.add(K.HYPOTHESES_PROPOSED, "hyp", {"n": 2})
    run.move(S.LOCALIZED, S.HYPOTHESIZED)
    run.add(K.PROBE_PREREGISTERED, "pre1", {"probe_kind": "isolation_replay", "probe_id": "P-1"})
    run.move(S.HYPOTHESIZED, S.FALSIFYING)
    run.move(S.FALSIFYING, S.REPLAYING)
    run.add(K.REPLAY_INTENT, "ri", {"run_id": "r1"})
    run.add(K.REPLAY_RESULT, "rr", {"run_id": "r1", "symptom_resolved": True})
    run.add(K.VERDICT_ACCEPTED, "verdict", {"rung": 4})
    run.add(K.REMEDIATION_PROPOSED, "rem", {"action": "rollback"})
    run.move(S.REPLAYING, S.GATED)
    with pytest.raises(PreconditionFailed):
        run.move(S.GATED, S.VERIFIED)                               # gates not run yet
    for g in ("G1", "G2", "G3"):
        run.add(K.GATE_RESULT, f"gate-{g}", {"gate": g, "passed": True})
    run.move(S.GATED, S.VERIFIED)
    assert run.log.state(INC) is S.VERIFIED
    with pytest.raises(TerminalIncident):
        run.add(K.PROBE_INTENT, "late", {"probe_id": "P-9"})
    run.add(K.APPROVAL_GRANTED, "approve", {"by": "approver-1"})    # the one allowed post-terminal event


def test_crash_and_retry_is_idempotent_not_duplicated(run):
    r1 = run.add(K.LOCALIZER_RESULT, "loc", {"ambiguous": False})
    # worker crashed after the write but before it knew; the retry carries a stale expected_seq
    retry = run.log.append(INC, expected_seq=1, kind=K.LOCALIZER_RESULT, key=idem_key(INC, "loc", {"ambiguous": False}),
                           epoch=run.epoch, payload={"ambiguous": False})
    assert retry.deduplicated and retry.seq == r1.seq and len(run.log.events(INC)) == 1


def test_same_key_different_payload_is_rejected(run):
    key = idem_key(INC, "loc", {})
    run.log.append(INC, expected_seq=1, kind=K.LOCALIZER_RESULT, key=key, epoch=run.epoch, payload={"ambiguous": False})
    with pytest.raises(IdempotencyConflict):
        run.log.append(INC, expected_seq=2, kind=K.LOCALIZER_RESULT, key=key, epoch=run.epoch, payload={"ambiguous": True})


def test_fencing_zombie_worker_cannot_write_after_takeover(run):
    run.add(K.LOCALIZER_RESULT, "loc", {"ambiguous": False})
    later = T0 + timedelta(seconds=60)                              # A's lease expired
    epoch_b = run.log.acquire_lease(INC, "B", later, TTL)
    assert epoch_b == run.epoch + 1
    with pytest.raises(StaleEpoch):
        run.add(K.HYPOTHESES_PROPOSED, "hyp", {"n": 1})             # zombie A
    assert not run.log.heartbeat(INC, "A", run.epoch, later, TTL)
    Run(run.log, epoch_b).add(K.HYPOTHESES_PROPOSED, "hyp", {"n": 1})


def test_live_lease_cannot_be_stolen(run):
    with pytest.raises(LeaseHeld):
        run.log.acquire_lease(INC, "B", T0 + timedelta(seconds=10), TTL)


def test_sequence_conflict_detected(run):
    with pytest.raises(SeqConflict):
        run.log.append(INC, expected_seq=5, kind=K.LOCALIZER_RESULT, key="k-seq-conflict", epoch=run.epoch, payload={})


def test_payload_from_must_match_current_state(run):
    run.add(K.LOCALIZER_RESULT, "loc", {"ambiguous": False})
    with pytest.raises(IllegalTransition):
        run.move(S.HYPOTHESIZED, S.FALSIFYING)


def test_escalation_always_available_and_records_reason(run):
    run.move(S.DETECTED, S.ESCALATED, "LLM_UNAVAILABLE")
    assert run.log.state(INC) is S.ESCALATED
