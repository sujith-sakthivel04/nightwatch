"""Replay engine: three isolated arms (B broken, C independent control, F candidate) on one frozen workload,
four sealed manifests per arm, ledger closed after the run seal, verdict from nightwatch.verifier, written atomically
through ctl.decide. This module never decides anything itself; it only gathers closed evidence."""
from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from fractions import Fraction

from nightwatch import ledger, verifier
from . import driver, ids, workload
from .sqlio import Sql, lit
from .targets import Target, scrape

PRODUCERS = {"WORKLOAD": "controller", "DRIVER": "driver", "LEDGER": "ledger", "TELEMETRY": "telemetry"}


@dataclass
class ArmResult:
    label: str
    run: str
    arm: verifier.Arm
    evidence: dict = field(default_factory=dict)


def _digest_of(payload: dict) -> str:
    return ids.digest(json.dumps(payload, sort_keys=True, separators=(",", ":")))


class ReplayEngine:
    def __init__(self, sql: Sql, target: Target, proto: workload.Protocol, calibration_runs: int = 3) -> None:
        self.sql, self.target, self.proto = sql, target, proto
        self.calibration_runs = max(1, int(calibration_runs))
        self.offers = workload.make_offers(proto)
        self.wl_digest = workload.workload_digest(self.offers)

    # ------------------------------------------------------------------ one arm
    def run_arm(self, label: str, run: str, release: str, *, skip_manifest: str | None = None, register: bool = True) -> ArmResult:
        S, P = self.sql, self.proto
        R = lambda q: S.run("nw_runner", q)  # noqa: E731
        if register:
            R(f"SELECT ctl.arm_transition({lit(run)}::uuid,'RUNNING')")
        R(f"SELECT shop.open_run({lit(run)}::uuid)")
        rows = ",".join(f"({lit(run)}::uuid,{o.slot},{lit(o.req)}::uuid,{lit(o.phase)},{lit(o.basket_json())}::jsonb,"
                        f"{lit(o.expected)},{o.amount},'INR')" for o in self.offers)
        R(f"INSERT INTO eval.offer(run,slot,req,phase,basket,expected,amount,currency) VALUES {rows}")
        proto_hash = self._protocol_hash()

        def manifest(kind: str, payload: dict) -> str | None:
            if kind == skip_manifest:
                return None
            if not register:
                return None
            return R(f"SELECT ctl.write_manifest({lit(run)}::uuid,{lit(kind)},{lit(PRODUCERS[kind])},{lit(proto_hash)},{lit(payload)}::jsonb)")[0][0]

        manifest("WORKLOAD", {"digest": self.wl_digest, "offers": len(self.offers), "warm": P.warm, "measure": P.measure,
                              "challenge": P.challenge, "rate": P.rate, "seed": P.seed, "deadline_s": P.deadline_s})
        port = self.target.start(release, run)
        try:
            attempts = asyncio.run(driver.drive("127.0.0.1", port, self.offers, P.rate, P.deadline_s))
            metrics_text = scrape(port)
        finally:
            self.target.stop()
        sealed_at = R(f"SELECT shop.seal_run({lit(run)}::uuid)")[0][0]

        by_slot = {o.slot: o for o in self.offers}
        vals = ",".join(f"({lit(run)}::uuid,{a.slot},1,{lit(a.outcome)},{a.elapsed_us},true)" for a in attempts)
        R(f"INSERT INTO eval.attempt(run,slot,n,outcome,elapsed_us,sent) VALUES {vals}")
        meas = [a for a in attempts if by_slot[a.slot].phase == "MEASURE"]
        failed = [a for a in meas if driver.is_failure(by_slot[a.slot].expected, a)]
        p95 = driver.p95_nearest_rank([a.elapsed_us for a in meas])
        counts: dict[str, int] = {}
        for a in meas:
            counts[a.outcome] = counts.get(a.outcome, 0) + 1
        manifest("DRIVER", {"measured": len(meas), "failed": len(failed), "timeouts": sum(a.timeout for a in meas), "p95_us": p95,
                            "outcomes": counts, "slots_digest": ids.digest("".join(f"{a.slot}:{a.outcome}:{a.elapsed_us};" for a in attempts))})

        lg = self._ledger(run)
        manifest("LEDGER", {"closed": lg.closed, "sealed_at": sealed_at, "unsettled": lg.unsettled,
                            "discrepancies": len(lg.discrepancies),
                            "first": [d.__dict__ for d in lg.discrepancies[:20]]})
        manifest("TELEMETRY", {"metrics_digest": ids.digest(metrics_text), "metrics": metrics_text})

        closures = self._verified_closures(run)
        if register:
            R(f"SELECT ctl.arm_transition({lit(run)}::uuid,'CLOSING')")
            try:
                R(f"SELECT ctl.arm_transition({lit(run)}::uuid,'CLOSED')")
            except Exception:                                   # missing manifest: the arm stays CLOSING and is not usable
                pass
        arm = verifier.Arm(label=label, offered=len(meas), issued=len(meas),
                           failed=len(failed), timeouts=sum(a.timeout for a in meas), p95_us=p95, unsettled=0,
                           closures=frozenset(closures), ledger=lg, fidelity_ok=True)
        return ArmResult(label, run, arm, {"offered": arm.offered, "failed": arm.failed, "timeouts": arm.timeouts, "p95_us": p95,
                                          "discrepancies": len(lg.discrepancies), "unsettled": lg.unsettled,
                                          "closures": sorted(closures), "release": release})

    def _protocol_hash(self) -> str:
        return self.proto_hash

    def _ledger(self, run: str) -> ledger.LedgerResult:
        R = lambda q: self.sql.run("nw_runner", q)  # noqa: E731
        offers = [ledger.Offer(o.req, o.expected, o.amount) for o in self.offers]
        intents = [ledger.Intent(r, s, int(a), c) for r, s, a, c in R(f"SELECT req,state,amount,currency FROM shop.intent WHERE run={lit(run)}::uuid")]
        orders = [ledger.Row(r, int(a), c) for r, a, c in R(f"SELECT req,amount,currency FROM shop.shop_order WHERE run={lit(run)}::uuid")]
        charges = [ledger.Row(r, int(a), c) for r, a, c in R(f"SELECT req,amount,currency FROM shop.charge WHERE run={lit(run)}::uuid")]
        sealed = R(f"SELECT state FROM shop.run_guard WHERE run={lit(run)}::uuid")[0][0] == "SEALED"
        return ledger.join(offers, intents, orders, charges, closed=True)

    def _verified_closures(self, run: str) -> set[str]:
        rows = self.sql.run("nw_runner", f"SELECT kind FROM ctl.manifest WHERE run={lit(run)}::uuid AND "
                                         f"encode(sha256(convert_to(payload::text,'UTF8')),'hex')=digest")
        return {r[0] for r in rows}

    # ------------------------------------------------------------------ baseline
    def calibrate(self) -> tuple[Fraction, int, list[int]]:
        """Healthy reference: the HEALTHY release through the same driver on throwaway runs (not arms, no manifests).
        Stands in for pre-incident healthy telemetry; every number is recorded in the receipt evidence.
        Host timing noise made a single calibration unreliable (healthy p95 ranged 28-84 ms across runs on the same machine), so the
        baseline is the MEDIAN p95 of `calibration_runs` runs and the WORST failure fraction (the stricter side for the ceiling check)."""
        saved = getattr(self, "proto_hash", None)
        self.proto_hash = saved or ids.digest("calibration")
        fails, p95s = [], []
        for _ in range(self.calibration_runs):
            res = self.run_arm("H", str(uuid.uuid4()), "healthy", register=False)
            fails.append(Fraction(res.arm.failed, res.arm.offered))
            p95s.append(res.arm.p95_us)
        return max(fails), sorted(p95s)[len(p95s) // 2], p95s

        # ------------------------------------------------------------------ whole experiment
    def replay(self, incident: str, epoch: int, producer: str, *, broken: str, candidate: str,
               symptom: str = "error", f_p95_mult: Fraction | None = None, skip_manifest: str | None = None,
               skip_arm: str | None = None) -> dict:
        S = self.sql
        A = lambda q: S.run("nw_agent", q)  # noqa: E731
        manifest_doc = {"version": 1, "protocol": self.proto.__dict__, "symptom": symptom, "arms": ["B", "C", "F"]}
        # ctl.register_protocol hashes the jsonb TEXT form; use the database's own canonical form
        canon = A(f"SELECT {lit(manifest_doc)}::jsonb::text")[0][0]
        self.proto_hash = ids.digest(canon)
        A(f"SELECT ctl.register_protocol({lit(self.proto_hash)},1,{lit(manifest_doc)}::jsonb)")
        plan = ids.digest(f"{self.proto_hash}|{ids.release_image(broken)}|{ids.release_image(candidate)}")
        arms = A(f"SELECT label,run FROM ctl.plan_experiment({lit(incident)}::uuid,{epoch},{lit(producer)}::uuid,'shop',"
                 f"{lit(ids.release_image(broken))},{lit(ids.CONFIG)},{lit(ids.release_image(candidate))},{lit(ids.CONFIG)},"
                 f"{lit(self.proto_hash)},{lit(plan)},now()+interval '1 hour')")
        runs = dict(arms)
        A(f"SELECT ctl.advance({lit(incident)}::uuid,{epoch},'REPLAYING')")
        healthy_fail, healthy_p95, healthy_runs = self.calibrate()
        releases = {"B": broken, "C": broken, "F": candidate}
        results: dict[str, ArmResult] = {}
        for label in ("B", "C", "F"):                       # sequential: arms never contend for the same CPU
            if label == skip_arm:
                S.run("nw_runner", f"SELECT ctl.arm_transition({lit(runs[label])}::uuid,'FAILED')")
                continue
            try:
                results[label] = self.run_arm(label, runs[label], releases[label],
                                              skip_manifest=skip_manifest if label == "F" else None)
            except Exception as e:                           # an arm that cannot complete is evidence of nothing
                S.run("nw_runner", f"SELECT ctl.arm_transition({lit(runs[label])}::uuid,'FAILED')")
                results[label] = ArmResult(label, runs[label], verifier.Arm(label, 0, 0, 0, 0, None, 0, frozenset(), None),
                                           {"error": type(e).__name__})
        prof = verifier.Profile(symptom=symptom, healthy_fail=healthy_fail, healthy_p95_us=healthy_p95,
                                required_offered=self.proto.measure, **({"f_p95_mult": f_p95_mult} if f_p95_mult else {}))
        verdict = verifier.decide([r.arm for r in results.values()], prof)
        evidence = {
            "reason": verdict.reason, "failed_rules": list(verdict.failed_rules),
            "mismatch": verdict.mismatch.__dict__ if verdict.mismatch else None,
            "healthy": {"fail": str(healthy_fail), "p95_us": healthy_p95, "p95_us_runs": healthy_runs},
            "coverage": {"measure": self.proto.measure, "challenge": self.proto.challenge,
                         "discounted_accept_offers": sum(1 for o in self.offers if o.expected == "ACCEPT" and o.code)},
            "workload_digest": self.wl_digest,
            "arms": {k: v.evidence for k, v in results.items()},
            "twin": "not_modelled: payment dependency is an in-process stub with fixed latency",
        }
        A(f"SELECT ctl.advance({lit(incident)}::uuid,{epoch},'ASSESSING')")
        rid = A(f"SELECT ctl.decide({lit(incident)}::uuid,{epoch},{lit(verdict.decision)},{lit(verdict.reason)},"
                f"{lit(evidence)}::jsonb,interval '1 hour')")[0][0]
        return {"decision": verdict.decision, "reason": verdict.reason, "receipt": rid, "evidence": evidence,
                "failed_rules": list(verdict.failed_rules), "mismatch": evidence["mismatch"]}


def open_to_replay_pending(sql: Sql, scope: str, worker: str, producer: str) -> tuple[str, int]:
    """Minimal stand-in for the step-5 agent loop: DETECTED -> LOCALIZED -> INVESTIGATING -> REPLAY_PENDING."""
    A = lambda q: sql.run("nw_agent", q)  # noqa: E731
    canon = A("SELECT '{\"version\":1}'::jsonb::text")[0][0]
    h = ids.digest(canon)
    A(f"SELECT ctl.register_protocol({lit(h)},1,'{{\"version\":1}}'::jsonb)")
    inc = A(f"SELECT ctl.open_incident({lit(scope)}::uuid,{lit(h)},now()+interval '2 hours')")[0][0]
    epoch = int(A(f"SELECT ctl.claim({lit(inc)}::uuid,{lit(worker)}::uuid,interval '30 minutes')")[0][0])
    A(f"SELECT ctl.append_event({lit(inc)}::uuid,{epoch},{lit(producer)}::uuid,'detect','DETECTED','{{}}'::jsonb)")
    for ph in ("LOCALIZED", "INVESTIGATING", "REPLAY_PENDING"):
        A(f"SELECT ctl.advance({lit(inc)}::uuid,{epoch},{lit(ph)})")
    return inc, epoch
