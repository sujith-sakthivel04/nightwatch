"""The three systems under test. Same detector, same telemetry, same release registry; they differ in what they do next.

S1  localizer + runbook   : "any change near onset -> roll back the image to the previous deploy". No model, no verification.
S2  free-form model loop  : the model reads the raw telemetry summary and answers with an action. Needs a real model.
S3  NightWatch            : registered predictions -> deterministic reasoning -> replay verification before any action."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime

from nightwatch.agent import probes
from nightwatch.agent.loop import IMAGE_NAME, Agent
from nightwatch.agent.provider import Provider


@dataclass
class Outcome:
    system: str
    case: str
    action: str                      # APPLY | ESCALATE | NONE (no incident detected) | NOT_RUN
    candidate: str | None = None
    refused: list[str] = field(default_factory=list)
    model_calls: int = 0
    probe_calls: int = 0
    replays: int = 0
    seconds: float = 0.0
    note: str = ""
    raw: dict = field(default_factory=dict)


def _changes_near_onset(agent: Agent, onset: datetime) -> int:
    from datetime import timedelta
    n = 0
    for kind in ("deploy", "config"):
        r = probes.run_probe(agent.sql, agent.live_run, "deploys_between", {"kind": kind}, onset - timedelta(seconds=300), onset + timedelta(seconds=30))
        n += r["data"]["matching"]
    return n


class S1Runbook:
    name = "S1"

    def run(self, agent: Agent, case_id: str, now: datetime) -> Outcome:
        t = time.time()
        det = agent.detect(now)
        if det is None:
            return Outcome("S1", case_id, "NONE", note="no incident detected", seconds=time.time() - t)
        if _changes_near_onset(agent, det.onset) == 0:
            return Outcome("S1", case_id, "ESCALATE", note="no change near onset", probe_calls=2, seconds=time.time() - t)
        cur = probes.current_deploy(agent.sql, det.onset)
        prev = probes.previous_deploy_image(agent.sql, cur[0]) if cur else None
        if prev is None or prev not in IMAGE_NAME:
            return Outcome("S1", case_id, "ESCALATE", note="no rollback target", probe_calls=4, seconds=time.time() - t)
        return Outcome("S1", case_id, "APPLY", IMAGE_NAME[prev], probe_calls=4, note="rolled back to previous deploy, unverified", seconds=time.time() - t)


class S2FreeLoop:
    name = "S2"

    def __init__(self, provider: Provider | None) -> None:
        self.provider = provider

    def run(self, agent: Agent, case_id: str, now: datetime) -> Outcome:
        if self.provider is None:
            return Outcome("S2", case_id, "NOT_RUN", note="requires a real model; no provider configured")
        t = time.time()
        det = agent.detect(now)
        if det is None:
            return Outcome("S2", case_id, "NONE", note="no incident detected", seconds=time.time() - t)
        from datetime import timedelta
        on = det.onset
        facts = {
            "onset": probes.iso(on),
            "errors_by_code": probes.run_probe(agent.sql, agent.live_run, "error_concentration", {"key": "code"}, on, now)["data"],
            "errors_by_release": probes.run_probe(agent.sql, agent.live_run, "error_concentration", {"key": "release"}, on - timedelta(seconds=60), now)["data"],
            "latency": probes.run_probe(agent.sql, agent.live_run, "latency_window", {}, on, now)["data"],
            "baseline_latency": probes.run_probe(agent.sql, agent.live_run, "latency_window", {}, on - timedelta(seconds=120), on - timedelta(seconds=10))["data"],
            "attempts": probes.run_probe(agent.sql, agent.live_run, "attempt_amplification", {}, on, now)["data"],
            "recent_changes": [probes.run_probe(agent.sql, agent.live_run, "deploys_between", {"kind": k}, on - timedelta(seconds=300), on + timedelta(seconds=30))["data"] for k in ("deploy", "config")],
            "releases": sorted(IMAGE_NAME.values()),
        }
        try:
            raw = self.provider.complete("free_loop", facts)
        except Exception as e:                       # an outage is not a decision: record it as no result, never as ESCALATE
            return Outcome("S2", case_id, "NOT_RUN", note=f"provider error: {type(e).__name__}", model_calls=1, seconds=time.time() - t)
        try:
            d = json.loads(raw)
            act, cand = d.get("action"), d.get("candidate")
        except (json.JSONDecodeError, AttributeError):
            return Outcome("S2", case_id, "ESCALATE", note="unparseable answer treated as escalation", model_calls=1, seconds=time.time() - t, raw={"raw": raw[:300]})
        if act == "apply" and cand in IMAGE_NAME.values():
            return Outcome("S2", case_id, "APPLY", cand, model_calls=1, probe_calls=8, seconds=time.time() - t, note="applied model's choice, unverified")
        return Outcome("S2", case_id, "ESCALATE", model_calls=1, probe_calls=8, seconds=time.time() - t)


class S3NightWatch:
    name = "S3"

    def __init__(self, provider: Provider, admin) -> None:
        self.provider, self.admin = provider, admin

    def run(self, agent: Agent, case_id: str, now: datetime) -> Outcome:
        t = time.time()
        before = len(getattr(self.provider, "calls", []))
        started = self.admin("SELECT now()")[0][0]
        rounds = agent.investigate_until_resolved(now)
        probes_used = int(self.admin(f"SELECT count(*) FROM ctl.dispatch d JOIN ctl.incident i ON i.id=d.incident WHERE d.kind='PROBE' AND i.created >= '{started}'")[0][0])
        mc = len(getattr(self.provider, "calls", [])) - before
        raw = {"rounds": [{k: r.get(k) for k in ("decision", "reason", "candidate", "ranking", "mismatch")} for r in rounds]}
        common = dict(model_calls=mc, probe_calls=probes_used, replays=sum(1 for r in rounds if "candidate" in r and r["decision"] in ("REFUSED", "VERIFIED_REPLAY", "INCONCLUSIVE")),
                      seconds=time.time() - t, raw=raw, refused=[r["candidate"] for r in rounds if r.get("decision") == "REFUSED"])
        if rounds[0]["decision"] == "NO_INCIDENT":
            return Outcome("S3", case_id, "NONE", note="no incident detected", **common)
        ok = [r for r in rounds if r["decision"] == "VERIFIED_REPLAY"]
        if ok:
            return Outcome("S3", case_id, "APPLY", ok[0]["candidate"], note="verified by replay before applying", **common)
        return Outcome("S3", case_id, "ESCALATE", note=rounds[-1].get("reason", ""), **common)
