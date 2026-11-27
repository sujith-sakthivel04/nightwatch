"""In-memory reference implementation of the event log.

It mirrors the semantics of `nw_append_event` in db/migrations/001_init.sql so the
invariants can be unit-tested without a database. The Postgres version is the real
one; tests/test_sql_invariants.py exercises the same rules against a live server.

Append order of checks (identical in SQL):
  1. unknown incident
  2. fencing epoch      -> StaleEpoch       (a zombie worker can never write)
  3. idempotency key    -> dedupe, or IdempotencyConflict if payload differs
  4. terminal incident  -> only APPROVAL_GRANTED is accepted
  5. expected sequence  -> SeqConflict
  6. STATE_CHANGED      -> legal transition + semantic preconditions
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Mapping

from .states import (
    TERMINAL,
    Event,
    EventKind,
    IllegalTransition,
    Reason,
    State,
    canonical_json,
    validate_state_change,
)


class StaleEpoch(Exception): ...
class SeqConflict(Exception): ...
class IdempotencyConflict(Exception): ...
class LeaseHeld(Exception): ...
class TerminalIncident(Exception): ...
class UnknownIncident(Exception): ...


@dataclass(frozen=True)
class AppendResult:
    seq: int
    deduplicated: bool


@dataclass
class _Incident:
    state: State = State.DETECTED
    reason: Reason | None = None
    epoch: int = 0
    owner: str | None = None
    lease_expires: datetime | None = None
    events: list[Event] = field(default_factory=list)


class InMemoryEventLog:
    def __init__(self) -> None:
        self._inc: dict[str, _Incident] = {}

    # ------------------------------------------------------------------ lifecycle
    def create(self, incident_id: str) -> None:
        self._inc[incident_id] = _Incident()

    def state(self, incident_id: str) -> State:
        return self._get(incident_id).state

    def events(self, incident_id: str) -> list[Event]:
        return list(self._get(incident_id).events)

    # --------------------------------------------------------------------- leases
    def acquire_lease(self, incident_id: str, owner: str, now: datetime, ttl: timedelta) -> int:
        inc = self._get(incident_id)
        if inc.state in TERMINAL:
            raise TerminalIncident(incident_id)
        if inc.owner is not None and inc.lease_expires and inc.lease_expires > now:
            raise LeaseHeld(inc.owner)
        inc.epoch += 1  # fencing token: strictly increases on every takeover
        inc.owner, inc.lease_expires = owner, now + ttl
        return inc.epoch

    def heartbeat(self, incident_id: str, owner: str, epoch: int, now: datetime, ttl: timedelta) -> bool:
        inc = self._get(incident_id)
        if inc.owner != owner or inc.epoch != epoch:
            return False
        inc.lease_expires = now + ttl
        return True

    # --------------------------------------------------------------------- append
    def append(
        self,
        incident_id: str,
        *,
        expected_seq: int,
        kind: EventKind,
        key: str,
        epoch: int,
        payload: Mapping[str, Any],
    ) -> AppendResult:
        inc = self._get(incident_id)
        if epoch != inc.epoch:
            raise StaleEpoch(f"epoch {epoch} != current {inc.epoch}")

        body = canonical_json(payload)
        for e in inc.events:
            if e.key == key:
                if e.kind is kind and canonical_json(e.payload) == body:
                    return AppendResult(e.seq, True)
                raise IdempotencyConflict(key)

        if inc.state in TERMINAL and kind is not EventKind.APPROVAL_GRANTED:
            raise TerminalIncident(f"{inc.state} accepts only APPROVAL_GRANTED")

        if expected_seq != len(inc.events) + 1:
            raise SeqConflict(f"expected {expected_seq}, next is {len(inc.events) + 1}")

        new_state: State | None = None
        new_reason: Reason | None = None
        if kind is EventKind.STATE_CHANGED:
            frm, to = State(payload["from"]), State(payload["to"])
            if frm is not inc.state:
                raise IllegalTransition(f"payload.from={frm} but incident is {inc.state}")
            reason = Reason(payload["reason"]) if payload.get("reason") else None
            validate_state_change(frm, to, inc.events, reason)
            new_state, new_reason = to, reason

        ev = Event(len(inc.events) + 1, kind, key, epoch, dict(payload))
        inc.events.append(ev)
        if new_state is not None:
            inc.state, inc.reason = new_state, new_reason
        return AppendResult(ev.seq, False)

    def _get(self, incident_id: str) -> _Incident:
        try:
            return self._inc[incident_id]
        except KeyError:
            raise UnknownIncident(incident_id) from None
