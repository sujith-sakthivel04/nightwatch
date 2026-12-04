"""NightWatch investigation loop.

detect (CUSUM on live error rate) -> open incident -> localize -> model proposes hypotheses+predictions (validated)
-> predictions REGISTERED -> probes run (slot reserved first) -> observations recorded -> deterministic assessment
-> rank -> model picks a candidate release (validated against the eligible set) -> replay verifier decides.
Every step is an append-only event guarded by the lease epoch. Anything the model gets wrong is rejected, not trusted."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from nightwatch import cusum, sanitize
from nightwatch.replay import ids
from nightwatch.replay.sqlio import Sql, lit

from . import probes, reasoning
from .provider import Provider

NAMES = ("healthy", "v2", "v1r", "v2fix", "v1ok", "v3", "v4", "v6", "v5p5", "v5p10", "v5p30", "v5p60", "v5p100", "v5s60", "v5s250")
IMAGE_NAME = {ids.release_image(n): n for n in NAMES}


def evidence_lines(groups: dict) -> list[str]:
    """Telemetry-derived text reaches the model only as escaped, length-capped untrusted blocks; suspected injections are withheld."""
    out = []
    for i, (name, g) in enumerate(sorted(groups.items())[:12]):
        ref = f"g{i}"
        body = (f"{ref} n={g['n']} err={g['err']} [QUARANTINED: suspected injection, text withheld]" if sanitize.injection_hits(name)
                else f"{ref} n={g['n']} err={g['err']} {sanitize.render_untrusted_block('error_group', ref, name)}")
        out.append(body)
    return out


class Escalate(Exception):
    pass


@dataclass(frozen=True)
class Detection:
    onset: datetime
    alarm: datetime
    mu: float
    sigma: float


@dataclass
class Agent:
    sql: Sql
    provider: Provider
    engine: object | None
    live_run: str
    scope: str = field(default_factory=lambda: str(uuid.uuid4()))
    worker: str = field(default_factory=lambda: str(uuid.uuid4()))
    producer: str = field(default_factory=lambda: str(uuid.uuid4()))
    bucket_s: int = 5
    baseline_s: int = 300
    window_s: int = 60
    min_baseline: int = 30
    replay_kwargs: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ detection
    def detect(self, now: datetime) -> Detection | None:
        start = now - timedelta(seconds=self.baseline_s + self.window_s)
        rows = probes.series(self.sql, self.live_run, start, now, self.bucket_s)
        base = [x / n for t, n, x in rows if t < self.baseline_s and n > 0]
        win = [(float(t), x / n) for t, n, x in rows if t >= self.baseline_s and n > 0]
        r = cusum.detect(base, win, "error_rate", cfg=cusum.CusumConfig(min_baseline=self.min_baseline))
        if r.status is not cusum.Status.ONSET:
            return None
        return Detection(start + timedelta(seconds=r.onset_t), start + timedelta(seconds=r.alarm_t), r.mu, r.sigma)

    # ------------------------------------------------------------------ helpers
    def _A(self, q: str) -> list[tuple]:
        return self.sql.run("nw_agent", q)

    PHASES = ("DETECTED", "LOCALIZED", "INVESTIGATING", "REPLAY_PENDING")

    def _R(self, q: str) -> list[tuple]:
        return self.sql.run("nw_reader", q)

    def _advance(self, inc, epoch, to: str) -> None:
        """Move the incident forward; a no-op if a previous worker (that crashed) already got there."""
        cur = self._R(f"SELECT phase FROM ctl.incident WHERE id={lit(inc)}::uuid")[0][0]
        if cur in self.PHASES and self.PHASES.index(cur) >= self.PHASES.index(to):
            return
        self._A(f"SELECT ctl.advance({lit(inc)}::uuid,{epoch},{lit(to)})")

    def _settle(self, inc, epoch, kind, slot, status, usage) -> None:
        """Settle a dispatch slot unless it is already settled (a resumed worker re-executes a read and finds its slot spent)."""
        st = self._R(f"SELECT status FROM ctl.dispatch WHERE incident={lit(inc)}::uuid AND kind={lit(kind)} AND slot={slot}")[0][0]
        if st == "RESERVED":
            self._A(f"SELECT ctl.settle_dispatch({lit(inc)}::uuid,{epoch},{lit(kind)},{slot},{lit(status)},{lit(usage)}::jsonb)")

    def _event(self, inc, epoch, step, kind, body):
        self._A(f"SELECT ctl.append_event({lit(inc)}::uuid,{epoch},{lit(self.producer)}::uuid,{lit(step)},{lit(kind)},{lit(body)}::jsonb)")

    def _escalate(self, inc, epoch, reason: str, detail: dict) -> dict:
        self._event(inc, epoch, "escalate", "ESCALATION", {"reason": reason, **detail})
        self._A(f"SELECT ctl.advance({lit(inc)}::uuid,{epoch},'ESCALATED')")   # terminal: claim() refuses it afterwards, so resume never repeats this
        return {"incident": inc, "decision": "ESCALATED", "reason": reason, **detail}

    def _probe(self, inc, epoch, probe, params, start, end) -> dict:
        key = probes.key_for(probe, params, start, end)
        slot = int(self._A(f"SELECT ctl.reserve_dispatch({lit(inc)}::uuid,{epoch},'PROBE',{lit(key)})")[0][0])
        try:
            res = probes.run_probe(self.sql, self.live_run, probe, params, start, end)
        except Exception:
            self._settle(inc, epoch, "PROBE", slot, "UNKNOWN", {})
            raise
        self._settle(inc, epoch, "PROBE", slot, "RETURNED", res["quality"])
        return {**res, "key": key}

    def _model(self, inc, epoch, task: str, payload: dict, validate):
        last = "no attempt"
        for attempt in (1, 2):
            if attempt == 2:                                          # repair attempt: tell the model why its first answer was rejected
                payload = {**payload, "previous_answer_rejected": last[:160]}
            req = ids.digest(f"{task}|{json.dumps(payload, sort_keys=True)}|{attempt}")
            slot = int(self._A(f"SELECT ctl.reserve_dispatch({lit(inc)}::uuid,{epoch},'MODEL',{lit(req)})")[0][0])
            try:
                raw = self.provider.complete(task, payload)
            except Exception as e:                                  # provider outage: the slot is spent, status UNKNOWN
                self._settle(inc, epoch, "MODEL", slot, "UNKNOWN", {})
                raise Escalate(f"provider_error:{type(e).__name__}") from None
            self._settle(inc, epoch, "MODEL", slot, "RETURNED", {"chars": len(raw)})
            try:
                return validate(raw)
            except ValueError as e:
                last = str(e)
                self._event(inc, epoch, f"{task}-rejected-{attempt}", "MODEL_REJECTED", {"task": task, "why": last})
        raise Escalate(f"model_output_rejected:{task}:{last}")

    # ------------------------------------------------------------------ the investigation
    def investigate(self, now: datetime, *, parent: str | None = None, exclude: tuple[str, ...] = ()) -> dict:
        det = self.detect(now)
        if det is None:
            return {"decision": "NO_INCIDENT"}
        proto = {"version": 1, "agent": "nightwatch", "bucket_s": self.bucket_s, "baseline_s": self.baseline_s}
        ph = ids.digest(self._A(f"SELECT {lit(proto)}::jsonb::text")[0][0])
        self._A(f"SELECT ctl.register_protocol({lit(ph)},1,{lit(proto)}::jsonb)")
        deadline = f"now()+interval '2 hours'"
        if parent:
            inc = self._A(f"SELECT ctl.open_child({lit(parent)}::uuid,{lit(ph)},{deadline})")[0][0]
        else:
            inc = self._A(f"SELECT ctl.open_incident({lit(self.scope)}::uuid,{lit(ph)},{deadline})")[0][0]
        epoch = int(self._A(f"SELECT ctl.claim({lit(inc)}::uuid,{lit(self.worker)}::uuid,interval '30 minutes')")[0][0])
        self._event(inc, epoch, "detect", "DETECTED", {"onset": probes.iso(det.onset), "alarm": probes.iso(det.alarm), "mu": det.mu, "sigma": det.sigma,
                                                      "parent": parent, "excluded": list(exclude)})
        try:
            return self._run(inc, epoch, now, det, exclude)
        except Escalate as e:
            return self._escalate(inc, epoch, str(e), {})

    def resume(self, inc: str, now: datetime, lease: str = "30 minutes") -> dict:
        """Take over an incident whose worker died. claim() refuses until the old lease has expired, then bumps the epoch, which fences the
        dead worker out (its writes now fail with NW409). The run is replayed from the top: every write is idempotent (events by producer+step,
        dispatch slots by request hash, registrations ON CONFLICT DO NOTHING), so the result is the same rows an uninterrupted run would have
        made. Use the same `producer` as the worker that died. A model call that was already made is called again (its slot is reused, not
        a new slot); that costs one repeated model request, not a repeated side effect."""
        epoch = int(self._A(f"SELECT ctl.claim({lit(inc)}::uuid,{lit(self.worker)}::uuid,interval {lit(lease)})")[0][0])
        row = self._R(f"SELECT body FROM ctl.event WHERE incident={lit(inc)}::uuid AND kind='DETECTED' ORDER BY seq LIMIT 1")
        excluded: tuple[str, ...] = ()
        if row:
            b = row[0][0] if isinstance(row[0][0], dict) else json.loads(row[0][0])
            det = Detection(datetime.fromisoformat(b["onset"]), datetime.fromisoformat(b["alarm"]), b["mu"], b["sigma"])
            excluded = tuple(b.get("excluded", []))
        else:                                   # the worker died after claiming but before writing DETECTED: detect again from the telemetry
            det = self.detect(now)
            if det is None:
                return self._escalate(inc, epoch, "cannot_resume:detection_no_longer_reproducible", {})
            self._event(inc, epoch, "detect", "DETECTED", {"onset": probes.iso(det.onset), "alarm": probes.iso(det.alarm), "mu": det.mu,
                                                          "sigma": det.sigma, "parent": None, "excluded": []})
        try:
            return self._run(inc, epoch, now, det, excluded)
        except Escalate as e:
            return self._escalate(inc, epoch, str(e), {})

    def _run(self, inc: str, epoch: int, now: datetime, det: Detection, exclude: tuple[str, ...]) -> dict:
        onset = det.onset
        # ---- localize (one probe slot; recorded in the event, not as hypothesis evidence)
        loc_end = onset + (now - onset) / 2          # a different window from the later evidence probe: no result is reused post-hoc
        loc = self._probe(inc, epoch, "error_concentration", {"key": "code"}, onset, loc_end)
        self._event(inc, epoch, "localize", "LOCALIZED", {"service": "shop", "route": "/checkout", "split_by_code": loc["data"]["groups"]})
        self._advance(inc, epoch, "LOCALIZED")
        self._advance(inc, epoch, "INVESTIGATING")
        # ---- baseline for latency claims is measured BEFORE any prediction is registered (it is context, not evidence)
        b_end = onset - timedelta(seconds=2 * self.bucket_s)
        base = self._probe(inc, epoch, "latency_window", {}, b_end - timedelta(seconds=min(self.baseline_s, 120)), b_end)
        self._event(inc, epoch, "baseline", "BASELINE", {"p95_us": base["data"]["p95_us"], "n": base["data"]["n"]})
        # ---- hypotheses (model proposes, validator disposes)
        specs = self._model(inc, epoch, "hypothesize", {"incident": {"service": "shop", "route": "/checkout", "onset": probes.iso(onset)},
                                                        "error_groups": evidence_lines(loc["data"]["groups"]),
                                                        "categories": list(reasoning.CATEGORIES)}, reasoning.validate_hypotheses)
        win = {"deploys_between": (onset - timedelta(seconds=300), onset + timedelta(seconds=30))}
        registered = []      # (hid, pred_uuid, spec, key, start, end)
        cutoff = probes.iso(now + timedelta(minutes=10))
        for h in specs:
            hid = str(uuid.uuid5(uuid.UUID(inc), h.id))
            self._A(f"SELECT ctl.register_hypothesis({lit(inc)}::uuid,{epoch},{lit(self.producer)}::uuid,{lit('hyp-' + h.id)},{lit(hid)}::uuid,1,"
                    f"{lit(h.subject)},{lit(h.category)},{lit(h.claim)})")
            for i, p in enumerate(h.predictions):
                start, end = win.get(p.probe, (onset, now))
                if p.probe == "error_concentration" and p.params["key"] == "release":
                    start = onset - timedelta(seconds=60)          # needs traffic from BOTH releases, so the window spans the change
                key = probes.key_for(p.probe, p.params, start, end)
                exp = dict(p.expected)
                if p.rule == "p95_ratio_ge":
                    exp["baseline_p95_us"] = base["data"]["p95_us"]
                pid = str(uuid.uuid5(uuid.UUID(inc), f"{h.id}.{i}"))
                self._A(f"SELECT ctl.register_prediction({lit(inc)}::uuid,{epoch},{lit(self.producer)}::uuid,{lit(f'pred-{h.id}-{i}')},{lit(pid)}::uuid,"
                        f"{lit(hid)}::uuid,1,{lit(key)},{lit(p.probe + '.' + p.rule)},{lit({**exp, 'necessary': p.necessary})}::jsonb,{lit(cutoff)}::timestamptz)")
                registered.append((h, pid, p, key, start, end, exp))
        # ---- observe: one probe per distinct key, only after registration
        obs: dict[str, dict] = {}
        for h, pid, p, key, start, end, exp in registered:
            if key in obs:
                continue
            res = self._probe(inc, epoch, p.probe, p.params, start, end)
            self._A(f"SELECT ctl.record_observation({lit(inc)}::uuid,{epoch},{lit(self.producer)}::uuid,{lit('obs-' + key[:12])},{lit(key)},1,"
                    f"{lit(res['source'])},{lit(res['lineage'])},{lit(probes.iso(start))}::timestamptz,{lit(probes.iso(end))}::timestamptz,"
                    f"{lit(probes.iso(now))},{lit(res['data'])}::jsonb,{lit(res['quality'])}::jsonb)")
            obs[key] = res
        # ---- assess
        table: dict[str, list[tuple[str, str]]] = {h.id: [] for h in specs}
        detail: dict[str, list[dict]] = {h.id: [] for h in specs}
        for h, pid, p, key, start, end, exp in registered:
            o = obs[key]
            outcome, why = reasoning.assess(p.rule, exp, p.necessary, o["data"], o["quality"])
            self._A(f"SELECT ctl.assess({lit(inc)}::uuid,{epoch},{lit(self.producer)}::uuid,{lit('assess-' + pid[:12])},{lit(pid)}::uuid,{lit(key)},1,{lit(outcome)}::ctl.claim_result,{lit(why)})")
            table[h.id].append((outcome, o["lineage"]))
            detail[h.id].append({"probe": p.probe, "rule": p.rule, "outcome": outcome, "why": why})
        rk = reasoning.rank(table)
        cats = {h.id: h.category for h in specs}
        summary = {"incident": inc, "ranking": {"status": rk.status, "leader": cats.get(rk.leader), "eliminated": [cats[x] for x in rk.eliminated],
                                                "survivors": [cats[x] for x in rk.survivors], "independent_lineages": rk.lineages},
                   "hypotheses": {cats[k]: v for k, v in detail.items()}}
        if rk.status != "LEADER":
            return {**self._escalate(inc, epoch, f"no_unique_supported_hypothesis:{rk.status}", {"ranking": summary["ranking"]}), **summary}
        if cats[rk.leader] != "bad_deploy":
            return {**self._escalate(inc, epoch, f"no_remediation_playbook:{cats[rk.leader]}", {}), **summary}
        # ---- candidate remediation
        t = self._A("SELECT t.image FROM ctl.target t WHERE t.service='shop'")[0][0]
        broken = IMAGE_NAME[t]
        elig = [IMAGE_NAME[r[0]] for r in self._A(f"SELECT image FROM ctl.release WHERE service='shop' AND eligible AND image<>{lit(t)}") if r[0] in IMAGE_NAME]
        cur = probes.current_deploy(self.sql, onset)
        prev = probes.previous_deploy_image(self.sql, cur[0]) if cur else None
        cands = [{"name": n, "role": "rollback" if ids.release_image(n) == prev else "other"} for n in sorted(elig) if n not in exclude]
        if not cands:
            return {**self._escalate(inc, epoch, "no_eligible_candidates", {"excluded": list(exclude)}), **summary}
        choice, why = self._model(inc, epoch, "choose_candidate", {"hypothesis": "bad_deploy", "candidates": cands, "excluded": list(exclude)},
                                  lambda raw: reasoning.validate_candidate(raw, {c["name"] for c in cands}))
        self._event(inc, epoch, "candidate", "CANDIDATE_CHOSEN", {"candidate": choice, "rationale": why, "broken": broken})
        self._advance(inc, epoch, "REPLAY_PENDING")
        if self.engine is None:
            return {**summary, "decision": "REPLAY_PENDING", "candidate": choice}
        out = self.engine.replay(inc, epoch, self.producer, broken=broken, candidate=choice, **self.replay_kwargs)
        return {**summary, "candidate": choice, "rationale": why, **out, "incident": inc}

    # ------------------------------------------------------------------ follow-up after a refused candidate
    def investigate_until_resolved(self, now: datetime, max_rounds: int = 3) -> list[dict]:
        rounds, parent, excluded = [], None, ()
        for _ in range(max_rounds):
            r = self.investigate(now, parent=parent, exclude=excluded)
            rounds.append(r)
            if r["decision"] not in ("REFUSED", "INCONCLUSIVE") or "candidate" not in r:
                break
            parent, excluded = r["incident"], excluded + (r["candidate"],)
        return rounds
