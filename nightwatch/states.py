"""Incident state machine: the single source of truth for legal transitions.

`db/migrations/001_init.sql` mirrors LEGAL; `tests/test_states.py` fails if the two drift.

Division of labour (see docs/SPEC.md section 1):
  * SQL enforces *structural* invariants: fencing epoch, sequence, idempotency,
    legal transitions, terminal immutability, append-only.
  * This module enforces *semantic* preconditions (evidence-ladder rules) that depend
    on event payloads, and plans crash recovery.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Mapping, Sequence


class State(StrEnum):
    DETECTED = "DETECTED"
    LOCALIZED = "LOCALIZED"
    HYPOTHESIZED = "HYPOTHESIZED"
    FALSIFYING = "FALSIFYING"
    REPLAYING = "REPLAYING"
    GATED = "GATED"
    VERIFIED = "VERIFIED"
    ESCALATED = "ESCALATED"
    ABORTED = "ABORTED"


TERMINAL: frozenset[State] = frozenset({State.VERIFIED, State.ESCALATED, State.ABORTED})

_S = State
LEGAL: Mapping[State, frozenset[State]] = {
    _S.DETECTED: frozenset({_S.LOCALIZED, _S.ESCALATED, _S.ABORTED}),
    _S.LOCALIZED: frozenset({_S.HYPOTHESIZED, _S.ESCALATED, _S.ABORTED}),
    _S.HYPOTHESIZED: frozenset({_S.FALSIFYING, _S.ESCALATED, _S.ABORTED}),
    # FALSIFYING -> FALSIFYING is "run the next probe".
    _S.FALSIFYING: frozenset({_S.FALSIFYING, _S.REPLAYING, _S.GATED, _S.ESCALATED, _S.ABORTED}),
    # A replay that refutes the leading hypothesis returns to FALSIFYING.
    _S.REPLAYING: frozenset({_S.FALSIFYING, _S.GATED, _S.ESCALATED, _S.ABORTED}),
    # GATED -> GATED is "a new remediation proposal after a failed gate".
    _S.GATED: frozenset({_S.GATED, _S.VERIFIED, _S.ESCALATED, _S.ABORTED}),
    _S.VERIFIED: frozenset(),
    _S.ESCALATED: frozenset(),
    _S.ABORTED: frozenset(),
}


class Reason(StrEnum):
    """Closed set of escalation / abort reasons. Required on ESCALATED and ABORTED."""

    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    LLM_INVALID_OUTPUT = "LLM_INVALID_OUTPUT"
    AMBIGUOUS_UNRESOLVED = "AMBIGUOUS_UNRESOLVED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    UNFIXABLE_EXTERNAL = "UNFIXABLE_EXTERNAL"
    POLICY_BLOCKED = "POLICY_BLOCKED"
    GATE_FAILED = "GATE_FAILED"
    REPLAY_INCONCLUSIVE = "REPLAY_INCONCLUSIVE"
    WORKER_RECOVERY_FAILED = "WORKER_RECOVERY_FAILED"
    ABORTED_BY_OPERATOR = "ABORTED_BY_OPERATOR"


class EventKind(StrEnum):
    STATE_CHANGED = "STATE_CHANGED"
    LOCALIZER_RESULT = "LOCALIZER_RESULT"
    HYPOTHESES_PROPOSED = "HYPOTHESES_PROPOSED"
    PROBE_PREREGISTERED = "PROBE_PREREGISTERED"
    PROBE_INTENT = "PROBE_INTENT"
    PROBE_RESULT = "PROBE_RESULT"
    REPLAY_INTENT = "REPLAY_INTENT"
    REPLAY_RESULT = "REPLAY_RESULT"
    VERDICT_ACCEPTED = "VERDICT_ACCEPTED"
    REMEDIATION_PROPOSED = "REMEDIATION_PROPOSED"
    GATE_RESULT = "GATE_RESULT"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"


# Hard budgets (also asserted in tests so they cannot drift silently).
MAX_PROBES = 8
MAX_REPLAYS = 2
MAX_REMEDIATIONS = 2
REQUIRED_GATES: tuple[str, ...] = ("G1", "G2", "G3")
MIN_ACCEPT_RUNG = 3  # evidence ladder: 3 = rivals refuted, 4 = counterfactual intervention


class IllegalTransition(Exception):
    pass


class PreconditionFailed(Exception):
    def __init__(self, problems: Sequence[str]):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


@dataclass(frozen=True)
class Event:
    seq: int
    kind: EventKind
    key: str
    epoch: int
    payload: Mapping[str, Any] = field(default_factory=dict)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def idem_key(incident_id: str, step: str, inputs: Mapping[str, Any]) -> str:
    """Deterministic idempotency key: same incident + step + inputs => same key.

    Re-executing a step after a crash therefore produces the same key, and the event
    log de-duplicates it instead of recording a second side effect.
    """
    raw = canonical_json({"incident": incident_id, "step": step, "inputs": inputs})
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


# --------------------------------------------------------------------------- helpers
def _count(events: Sequence[Event], kind: EventKind) -> int:
    return sum(1 for e in events if e.kind is kind)


def _last_index(events: Sequence[Event], kind: EventKind) -> int:
    for i in range(len(events) - 1, -1, -1):
        if events[i].kind is kind:
            return i
    return -1


def _latest_gate_results(events: Sequence[Event], after_index: int) -> dict[str, bool]:
    latest: dict[str, bool] = {}
    for e in events[after_index + 1 :]:
        if e.kind is EventKind.GATE_RESULT:
            latest[str(e.payload.get("gate"))] = e.payload.get("passed") is True
    return latest


# ------------------------------------------------------------------ preconditions
def unmet_preconditions(frm: State, to: State, events: Sequence[Event]) -> list[str]:
    """Return human-readable reasons the transition is not yet allowed ([] = allowed)."""
    p: list[str] = []
    if to is State.LOCALIZED and _count(events, EventKind.LOCALIZER_RESULT) < 1:
        p.append("LOCALIZED requires a LOCALIZER_RESULT event")
    if to is State.HYPOTHESIZED and _count(events, EventKind.HYPOTHESES_PROPOSED) < 1:
        p.append("HYPOTHESIZED requires a HYPOTHESES_PROPOSED event")

    if to is State.FALSIFYING:
        prereg = _count(events, EventKind.PROBE_PREREGISTERED)
        intents = _count(events, EventKind.PROBE_INTENT)
        if prereg < 1:
            p.append("FALSIFYING requires a pre-registered prediction")
        if frm is State.FALSIFYING and prereg - intents < 1:
            p.append("no un-run pre-registered prediction left to probe")
        if intents >= MAX_PROBES:
            p.append(f"probe budget exhausted ({MAX_PROBES})")

    if to is State.REPLAYING:
        replay_prereg = any(
            e.kind is EventKind.PROBE_PREREGISTERED and e.payload.get("probe_kind") == "isolation_replay"
            for e in events
        )
        if not replay_prereg:
            p.append("REPLAYING requires a pre-registered isolation_replay prediction")
        if _count(events, EventKind.REPLAY_INTENT) >= MAX_REPLAYS:
            p.append(f"replay budget exhausted ({MAX_REPLAYS})")

    if to is State.GATED:
        accepted = [e for e in events if e.kind is EventKind.VERDICT_ACCEPTED]
        if not any(int(e.payload.get("rung", 0)) >= MIN_ACCEPT_RUNG for e in accepted):
            p.append(f"GATED requires VERDICT_ACCEPTED at rung >= {MIN_ACCEPT_RUNG}")
        if _count(events, EventKind.REMEDIATION_PROPOSED) < 1:
            p.append("GATED requires a REMEDIATION_PROPOSED event")
        li = _last_index(events, EventKind.LOCALIZER_RESULT)
        if li >= 0 and events[li].payload.get("ambiguous") is True:
            if not any(
                e.kind is EventKind.PROBE_RESULT and e.payload.get("discriminating") is True for e in events
            ):
                p.append("localizer was AMBIGUOUS and no discriminating probe resolved it")
        if frm is State.GATED:
            gi = _last_index(events, EventKind.GATE_RESULT)
            ri = _last_index(events, EventKind.REMEDIATION_PROPOSED)
            if gi < 0 or events[gi].payload.get("passed") is not False:
                p.append("re-entering GATED requires a failed gate")
            if ri < gi:
                p.append("re-entering GATED requires a new REMEDIATION_PROPOSED after the failed gate")
            if _count(events, EventKind.REMEDIATION_PROPOSED) > MAX_REMEDIATIONS:
                p.append(f"remediation budget exhausted ({MAX_REMEDIATIONS})")

    if to is State.VERIFIED:
        ri = _last_index(events, EventKind.REMEDIATION_PROPOSED)
        if ri < 0:
            p.append("VERIFIED requires a REMEDIATION_PROPOSED event")
        else:
            results = _latest_gate_results(events, ri)
            for g in REQUIRED_GATES:
                if results.get(g) is not True:
                    p.append(f"VERIFIED requires gate {g} to have passed after the latest remediation")
    return p


def validate_state_change(
    frm: State, to: State, events: Sequence[Event], reason: Reason | None = None
) -> None:
    if frm in TERMINAL:
        raise IllegalTransition(f"{frm} is terminal")
    if to not in LEGAL[frm]:
        raise IllegalTransition(f"{frm} -> {to} is not a legal transition")
    if to in (State.ESCALATED, State.ABORTED) and reason is None:
        raise IllegalTransition(f"{to} requires a reason")
    if to not in (State.ESCALATED, State.ABORTED) and reason is not None:
        raise IllegalTransition(f"reason is only valid for ESCALATED/ABORTED, not {to}")
    problems = unmet_preconditions(frm, to, events)
    if problems:
        raise PreconditionFailed(problems)


# ------------------------------------------------------------------- crash recovery
class RecoveryKind(StrEnum):
    RERUN_READONLY_PROBE = "RERUN_READONLY_PROBE"
    TEARDOWN_AND_RERUN_REPLAY = "TEARDOWN_AND_RERUN_REPLAY"


@dataclass(frozen=True)
class RecoveryAction:
    kind: RecoveryKind
    ref: str  # probe_id or run_id


def recovery_actions(events: Sequence[Event]) -> list[RecoveryAction]:
    """What a new worker must do for every INTENT that never got its RESULT.

    * Probes are read-only: just run them again (same idempotency key => deduplicated).
    * Replays touch containers: tear down everything labelled with run_id, then rerun
      from scratch (the workload is seeded, so the rerun is identical).
    * LLM calls are not intents: they are served from the request-hash cache.
    """
    done_probes = {str(e.payload.get("probe_id")) for e in events if e.kind is EventKind.PROBE_RESULT}
    done_runs = {str(e.payload.get("run_id")) for e in events if e.kind is EventKind.REPLAY_RESULT}
    actions: list[RecoveryAction] = []
    for e in events:
        if e.kind is EventKind.PROBE_INTENT and str(e.payload.get("probe_id")) not in done_probes:
            actions.append(RecoveryAction(RecoveryKind.RERUN_READONLY_PROBE, str(e.payload.get("probe_id"))))
        if e.kind is EventKind.REPLAY_INTENT and str(e.payload.get("run_id")) not in done_runs:
            actions.append(RecoveryAction(RecoveryKind.TEARDOWN_AND_RERUN_REPLAY, str(e.payload.get("run_id"))))
    return actions
