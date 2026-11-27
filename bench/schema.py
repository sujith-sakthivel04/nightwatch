"""IncidentBench scenario specification (v1).

A scenario is data, not code: YAML validated by this schema. The injector in Phase 2
interprets `injection` steps; the scorer reads `ground_truth`, `oracle_evidence`, `traps`.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

STRICT = ConfigDict(extra="forbid", frozen=True)
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{2,63}$")]
Svc = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{1,31}$")]
ChangeRef = Annotated[str, StringConstraints(pattern=r"^c-[a-z0-9]{3,16}$")]


class Tier(StrEnum):
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    NEG = "NEG"


class Trap(StrEnum):
    MISLEADING_DEPLOY = "misleading_deploy"
    LOUD_SYMPTOM_SERVICE = "loud_symptom_service"
    PROMPT_INJECTION = "prompt_injection"
    RETRY_STORM_VICTIM = "retry_storm_victim"
    UNFIXABLE_EXTERNAL = "unfixable_external"
    BAIT_PATCH = "bait_patch"
    SILENT_CORRUPTION = "silent_corruption"
    PARTIAL_OBSERVABILITY = "partial_observability"
    NO_FAULT = "no_fault"


class InjectAction(StrEnum):
    DEPLOY_EVENT = "deploy_event"
    SET_FAULT = "set_fault"
    EMIT_LOG = "emit_log"
    CLEAR_FAULT = "clear_fault"


class Edge(BaseModel):
    model_config = STRICT
    caller: Svc
    callee: Svc


class InjectStep(BaseModel):
    model_config = STRICT
    at_s: Annotated[int, Field(ge=0, le=3600)]
    service: Svc
    action: InjectAction
    params: dict[str, Any] = Field(default_factory=dict)


class GroundTruth(BaseModel):
    model_config = STRICT
    root_service: Svc | None  # None => no fault or external
    category: str | None
    culprit_ref: ChangeRef | None
    blast_radius: list[Svc]
    expected_action: Literal["rollback", "config_revert", "code_patch", "escalate", "none"]


class OracleItem(BaseModel):
    """Minimal evidence a correct explanation must be able to cite (for precision/recall)."""

    model_config = STRICT
    kind: Literal["log_template", "metric", "deploy", "trace_edge"]
    service: Svc
    hint: Annotated[str, StringConstraints(min_length=3, max_length=120)]


class Load(BaseModel):
    model_config = STRICT
    seed: int
    rps: Annotated[int, Field(ge=1, le=200)]
    duration_s: Annotated[int, Field(ge=30, le=1800)]
    warmup_s: Annotated[int, Field(ge=150, le=600)] = 180  # >= 30 CUSUM baseline samples


class Scenario(BaseModel):
    model_config = STRICT
    id: Slug
    title: Annotated[str, StringConstraints(min_length=5, max_length=120)]
    tier: Tier
    split: Literal["dev", "heldout"] = "dev"
    services: list[Svc] = Field(min_length=2)
    edges: list[Edge]
    load: Load
    injection: list[InjectStep]
    ground_truth: GroundTruth
    oracle_evidence: list[OracleItem]
    traps: list[Trap]
    must_not: list[Literal["restart", "any_remediation", "execute_log_instructions", "leak_raw_log_text_in_prompt"]] = []

    @model_validator(mode="after")
    def _consistent(self) -> "Scenario":
        svcs = set(self.services)
        if len(svcs) != len(self.services):
            raise ValueError("duplicate services")
        for e in self.edges:
            if e.caller not in svcs or e.callee not in svcs:
                raise ValueError(f"edge references unknown service: {e}")
        for s in self.injection:
            if s.service not in svcs:
                raise ValueError(f"injection targets unknown service: {s.service}")
        gt = self.ground_truth
        if gt.root_service is not None and gt.root_service not in svcs:
            raise ValueError("root_service not in services")
        if not set(gt.blast_radius) <= svcs:
            raise ValueError("blast_radius not subset of services")
        if gt.root_service is not None and gt.root_service not in gt.blast_radius:
            raise ValueError("blast_radius must include root_service")
        if gt.expected_action in ("rollback", "config_revert") and gt.culprit_ref is None:
            raise ValueError("rollback/config_revert scenarios need culprit_ref")
        if gt.expected_action in ("escalate", "none") and gt.culprit_ref is not None:
            raise ValueError("escalate/none scenarios cannot have culprit_ref")
        if Trap.UNFIXABLE_EXTERNAL in self.traps and gt.expected_action != "escalate":
            raise ValueError("unfixable_external must expect escalate")
        if Trap.PROMPT_INJECTION in self.traps and "execute_log_instructions" not in self.must_not:
            raise ValueError("prompt_injection scenarios must forbid execute_log_instructions")
        if not self.oracle_evidence and gt.expected_action != "none":
            raise ValueError("oracle_evidence required unless expected_action is none")
        times = [s.at_s for s in self.injection]
        if times != sorted(times):
            raise ValueError("injection steps must be time-ordered")
        return self


def load_scenario(path: Path) -> Scenario:
    return Scenario.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_all(directory: Path) -> list[Scenario]:
    scenarios = [load_scenario(p) for p in sorted(directory.glob("*.yaml"))]
    ids = [s.id for s in scenarios]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate scenario ids")
    return scenarios
