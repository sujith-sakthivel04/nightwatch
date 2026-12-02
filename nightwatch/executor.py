"""Remediation executor: the step after VERIFIED_REPLAY.

The agent can only verify. Applying a fix needs three separate parties, each with its own database role:
  nw_agent    investigates and verifies (cannot approve or apply)
  nw_operator a human approves one receipt, by presenting its digest (cannot apply)
  nw_executor starts and finishes the action (cannot approve)
The database enforces the rules (db/migrations/025_executor.sql); this module drives them and talks to the runtime.

Safety properties, each with a test in tests/test_executor.py:
  * an approval is bound to the receipt digest and expires; a stale receipt (the target moved) cannot be approved or started
  * one active action per service; a double approval or a reused idempotency key with a different intent is refused
  * revoke works until the executor has started, never after
  * the target record moves only after the runtime is verified healthy on the candidate, by compare-and-swap on its generation
  * an unhealthy candidate is rolled back and the previous release is proven to be running again; if that cannot be proven the
    target is QUARANTINED (fail closed) until an operator resolves it
  * a crash between start and finish is recovered by reconcile(), which inspects the runtime instead of assuming
  * a policy (allowed services, change-freeze windows, actions per hour) is checked before the executor starts anything

What is NOT real here: the Runtime is an interface. InMemoryRuntime stands in for an orchestrator (Kubernetes, Nomad, systemd).
Plugging in a real one means implementing current() and deploy(); nothing else changes."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time, timezone
from fractions import Fraction
from typing import Callable, Protocol

from .agent.loop import IMAGE_NAME
from .replay import ids
from .replay.sqlio import Sql, lit


class ExecError(Exception):
    """The database or the policy refused. The message is the reason."""


def _clean(e: Exception) -> str:
    s = str(e)
    m = re.search(r"ERROR:\s+(.*)", s)
    return re.sub(r"\s+", " ", (m.group(1) if m else s)).strip()[:300]


def release_name(image: str) -> str:
    return IMAGE_NAME.get(image, image[:12])


# ---------------------------------------------------------------------------------------------- runtime and health
class Runtime(Protocol):
    def current(self, service: str) -> tuple[str, str]: ...             # (image, config) that is actually serving
    def deploy(self, service: str, image: str, config: str) -> None: ...


@dataclass
class InMemoryRuntime:
    """Stand-in for an orchestrator. Records every deploy so tests can assert exactly what the executor touched."""
    state: dict[str, tuple[str, str]]
    log: list[tuple] = field(default_factory=list)

    def current(self, service: str) -> tuple[str, str]:
        return self.state[service]

    def deploy(self, service: str, image: str, config: str) -> None:
        self.log.append(("deploy", service, release_name(image)))
        self.state[service] = (image, config)


@dataclass(frozen=True)
class HealthResult:
    ok: bool
    detail: dict = field(default_factory=dict)


class Health(Protocol):
    def check(self, service: str, image: str, config: str) -> HealthResult: ...


class CanaryHealth:
    """Post-apply check: run a small frozen workload against the release now serving and audit the ledger.
    Passes only if the independent ledger finds no wrong charge and failures stay under the ceiling. This is defence in depth: a
    release that slipped past replay (or a replay that was wrong) is still caught before the target record moves."""

    def __init__(self, engine, ceiling: Fraction = Fraction(1, 100)) -> None:
        self.engine, self.ceiling = engine, ceiling

    def check(self, service: str, image: str, config: str) -> HealthResult:
        if not hasattr(self.engine, "proto_hash"):
            self.engine.proto_hash = ids.digest("canary")
        res = self.engine.run_arm("K", str(uuid.uuid4()), release_name(image), register=False)
        a = res.arm
        harm = a.ledger is not None and a.ledger.harm
        frac = Fraction(a.failed, a.offered) if a.offered else Fraction(1)
        ok = (not harm) and frac <= self.ceiling and a.ledger is not None and a.ledger.closed
        return HealthResult(ok, {"canary": True, "offered": a.offered, "failed": a.failed, "ledger_discrepancies": len(a.ledger.discrepancies) if a.ledger else None})


# ---------------------------------------------------------------------------------------------- policy
@dataclass(frozen=True)
class Policy:
    """Checked by the executor before it starts anything. Rate limit is also enforced inside the database (start_action)."""
    services: frozenset[str] = frozenset({"shop"})
    max_per_hour: int = 2
    freeze: tuple[tuple[time, time], ...] = ()          # UTC [start, end) windows; start > end wraps midnight

    def violation(self, service: str, now: datetime) -> str | None:
        if service not in self.services:
            return f"service {service!r} is not on the allowlist"
        t = now.astimezone(timezone.utc).time()
        for s, e in self.freeze:
            if (s <= t < e) if s <= e else (t >= s or t < e):
                return f"change freeze window {s.isoformat()}-{e.isoformat()} UTC"
        return None


# ---------------------------------------------------------------------------------------------- executor
class Executor:
    def __init__(self, sql: Sql, runtime: Runtime, health: Health, policy: Policy = Policy(),
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.sql, self.runtime, self.health, self.policy, self.now = sql, runtime, health, policy, now

    # ---- operator side
    def approve(self, op: str, scope: str, key: str, incident: str, receipt: str, digest: str, ttl_s: int = 900) -> str:
        try:
            return self.sql.run("nw_operator", f"SELECT ctl.approve_action({lit(op)}::uuid,{lit(scope)}::uuid,{lit(key)}::uuid,{lit(incident)}::uuid,"
                                               f"{lit(receipt)}::uuid,{lit(digest)},make_interval(secs=>{int(ttl_s)}))")[0][0]
        except Exception as e:
            raise ExecError(_clean(e)) from None

    def revoke(self, op: str, scope: str, key: str, action: str) -> None:
        try:
            self.sql.run("nw_operator", f"SELECT ctl.revoke_action({lit(op)}::uuid,{lit(scope)}::uuid,{lit(key)}::uuid,{lit(action)}::uuid)")
        except Exception as e:
            raise ExecError(_clean(e)) from None

    def resolve_quarantine(self, op: str, scope: str, action: str, note: str) -> None:
        try:
            self.sql.run("nw_operator", f"SELECT ctl.resolve_quarantine({lit(op)}::uuid,{lit(scope)}::uuid,{lit(action)}::uuid,{lit(note)})")
        except Exception as e:
            raise ExecError(_clean(e)) from None

    # ---- executor side
    def status(self, action: str) -> str | None:
        rows = self.sql.run("nw_executor", f"SELECT status FROM ctl.action WHERE id={lit(action)}::uuid")
        return rows[0][0] if rows else None

    def execute(self, action: str) -> dict:
        rows = self.sql.run("nw_executor", f"SELECT service,status FROM ctl.action WHERE id={lit(action)}::uuid")
        if not rows:
            raise ExecError("no such action")
        service, status = rows[0]
        if status != "AUTHORIZED":
            return {"status": status, "started": False}
        why = self.policy.violation(service, self.now())
        if why:
            return {"status": status, "started": False, "blocked_by_policy": why}
        try:
            started = self.sql.run("nw_executor", f"SELECT * FROM ctl.start_action({lit(action)}::uuid,{int(self.policy.max_per_hour)})")
        except Exception as e:
            raise ExecError(_clean(e)) from None
        if not started:                                              # expired or stale: the database already recorded which
            return {"status": self.status(action), "started": False}
        service, image, config, pimg, pcfg, _gen = started[0]
        try:
            self.runtime.deploy(service, image, config)
        except Exception as e:
            return self._settle_failure(action, service, image, pimg, pcfg, HealthResult(False, {"deploy_error": type(e).__name__}))
        return self._after_deploy(action, service, image, config, pimg, pcfg)

    def _after_deploy(self, action, service, image, config, pimg, pcfg) -> dict:
        try:
            h = self.health.check(service, image, config)
        except Exception as e:
            h = HealthResult(False, {"health_error": type(e).__name__})
        if h.ok:
            st = self._finish(action, "APPLIED", {"candidate": release_name(image), "previous": release_name(pimg), "health": h.detail})
            return {"status": st, "started": True, "health": h.detail}
        return self._settle_failure(action, service, image, pimg, pcfg, h)

    def _settle_failure(self, action, service, image, pimg, pcfg, h: HealthResult) -> dict:
        """Candidate unhealthy or not deployable: put the previous release back and PROVE it is what runs, else fail closed."""
        try:
            self.runtime.deploy(service, pimg, pcfg)
            reverted = self.runtime.current(service) == (pimg, pcfg)
        except Exception:
            reverted = False
        st = self._finish(action, "REVERTED" if reverted else "QUARANTINED",
                          {"candidate": release_name(image), "previous": release_name(pimg), "health": h.detail, "reverted": reverted})
        return {"status": st, "started": True, "reverted": reverted, "health": h.detail}

    def _finish(self, action: str, outcome: str, observed: dict) -> str:
        return self.sql.run("nw_executor", f"SELECT ctl.finish_action({lit(action)}::uuid,{lit(outcome)},{lit(observed)}::jsonb)")[0][0]

    def reconcile(self) -> list[dict]:
        """Recover actions left STARTED by a crash. The runtime is inspected, never assumed."""
        rows = self.sql.run("nw_executor", "SELECT a.id,a.service,e.img1,e.cfg1,a.prev_image,a.prev_config FROM ctl.action a "
                                           "JOIN ctl.experiment e ON e.incident=a.incident WHERE a.status='STARTED' ORDER BY a.started")
        out = []
        for action, service, img, cfg, pimg, pcfg in rows:
            cur = self.runtime.current(service)
            if cur == (img, cfg):
                r = self._after_deploy(action, service, img, cfg, pimg, pcfg)
            elif cur == (pimg, pcfg):
                r = {"status": self._finish(action, "REVERTED", {"reconciled": True, "runtime": "previous release"}), "started": True, "reverted": True}
            else:
                r = {"status": self._finish(action, "QUARANTINED", {"reconciled": True, "runtime": "unknown release"}), "started": True, "reverted": False}
            out.append({"action": action, **r})
        return out
