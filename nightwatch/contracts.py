"""Rigid contracts for everything an LLM emits or a probe returns.

Rules (docs/SPEC.md section 2):
  * extra="forbid", strict=True, frozen=True on every model. No coercion, no unknown keys.
  * Closed enums for every decision. Bounded numerics and string lengths.
  * Every reference (service, template id, change id, evidence id) is checked against a
    Registry passed as validation context. Unknown references are NEVER fuzzy-matched.
  * Missing registry context fails closed (programming error, not an LLM error).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, ValidationInfo, field_validator, model_validator
from pydantic_core import PydanticCustomError

STRICT = ConfigDict(extra="forbid", strict=True, frozen=True)
MAX_RAW_BYTES = 32 * 1024

ServiceName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{1,31}$")]
ChangeId = Annotated[str, StringConstraints(pattern=r"^c-[a-z0-9]{3,16}$")]
EvidenceId = Annotated[str, StringConstraints(pattern=r"^EV-\d{3,5}$")]
TemplateId = Annotated[int, Field(ge=1, le=1_000_000_000)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=280)]


@dataclass(frozen=True)
class Registry:
    """Ground truth for this incident, built by code from the DB. Never from the LLM."""

    services: frozenset[str]
    template_ids: frozenset[int]
    change_ids: frozenset[str]
    evidence_ids: frozenset[str] = frozenset()


def _registry(info: ValidationInfo) -> Registry:
    ctx = info.context
    if not isinstance(ctx, Registry):
        raise RuntimeError("validation context must be a Registry (fail closed)")
    return ctx


def _unknown(kind: str) -> PydanticCustomError:
    return PydanticCustomError("unknown_ref", "unknown {kind} reference", {"kind": kind})


# ------------------------------------------------------------------------- enums
class Category(StrEnum):
    BAD_DEPLOY = "bad_deploy"
    CONFIG_ERROR = "config_error"
    RESOURCE_EXHAUSTION = "resource_exhaustion"
    SLOW_DEPENDENCY = "slow_dependency"
    RETRY_AMPLIFICATION = "retry_amplification"
    DATA_CORRUPTION = "data_corruption"
    EXTERNAL_OUTAGE = "external_outage"


class Direction(StrEnum):
    UP = "up"
    DOWN = "down"
    FLAT = "flat"


class Presence(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"


class Health(StrEnum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"


class Metric(StrEnum):
    ERROR_RATE = "error_rate"
    P95_MS = "p95_ms"
    RPS = "rps"


class Intervention(StrEnum):
    REVERT_CHANGE = "revert_change"
    RESTORE_CONFIG = "restore_config"
    REDUCE_RETRIES = "reduce_retries"


class ReplayExpect(StrEnum):
    SYMPTOM_RESOLVES = "symptom_resolves"
    SYMPTOM_PERSISTS = "symptom_persists"


class Action(StrEnum):
    ROLLBACK = "rollback"
    CONFIG_REVERT = "config_revert"
    CODE_PATCH = "code_patch"
    ESCALATE = "escalate"


class Outcome(StrEnum):
    SUPPORTS = "supports"
    REFUTES = "refutes"
    INCONCLUSIVE = "inconclusive"


# ------------------------------------------------------------------------ probes
class _Probe(BaseModel):
    model_config = STRICT


class ChangePrecedes(_Probe):
    kind: Literal["change_precedes"]
    change_id: ChangeId
    service: ServiceName

    @field_validator("change_id")
    @classmethod
    def _chg(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).change_ids:
            raise _unknown("change")
        return v

    @field_validator("service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v


class MetricShift(_Probe):
    kind: Literal["metric_shift"]
    service: ServiceName
    metric: Metric
    expect: Direction
    min_ratio: Annotated[float, Field(ge=1.1, le=10.0)] = 1.5

    @field_validator("service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v


class TemplatePresent(_Probe):
    kind: Literal["template_present"]
    service: ServiceName
    template_id: TemplateId
    expect: Presence

    @field_validator("service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v

    @field_validator("template_id")
    @classmethod
    def _tpl(cls, v: int, info: ValidationInfo) -> int:
        if v not in _registry(info).template_ids:
            raise _unknown("template")
        return v


class DependencyHealth(_Probe):
    kind: Literal["dependency_health"]
    callee: ServiceName
    expect: Health

    @field_validator("callee")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v


class InvariantCheck(_Probe):
    kind: Literal["invariant_check"]
    name: Literal["order_total_matches_items"]
    expect: Literal["holds", "violated"]


class IsolationReplay(_Probe):
    kind: Literal["isolation_replay"]
    service: ServiceName
    intervention: Intervention
    change_id: ChangeId | None = None
    expect: ReplayExpect

    @field_validator("service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v

    @model_validator(mode="after")
    def _needs_change(self, info: ValidationInfo) -> "IsolationReplay":
        needs = self.intervention in (Intervention.REVERT_CHANGE, Intervention.RESTORE_CONFIG)
        if needs and self.change_id is None:
            raise PydanticCustomError("missing_change", "intervention requires change_id")
        if not needs and self.change_id is not None:
            raise PydanticCustomError("extra_change", "change_id not allowed for this intervention")
        if self.change_id is not None and self.change_id not in _registry(info).change_ids:
            raise _unknown("change")
        return self


ProbeSpec = Annotated[
    ChangePrecedes | MetricShift | TemplatePresent | DependencyHealth | InvariantCheck | IsolationReplay,
    Field(discriminator="kind"),
]


class Prediction(BaseModel):
    model_config = STRICT
    probe: ProbeSpec
    rationale: ShortText


class Hypothesis(BaseModel):
    model_config = STRICT
    id: Literal["H1", "H2", "H3"]
    service: ServiceName
    category: Category
    suspected_change: ChangeId | None = None
    claim: ShortText
    predictions: Annotated[list[Prediction], Field(min_length=1, max_length=3)]

    @field_validator("service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v

    @field_validator("suspected_change")
    @classmethod
    def _chg(cls, v: str | None, info: ValidationInfo) -> str | None:
        if v is not None and v not in _registry(info).change_ids:
            raise _unknown("change")
        return v


class HypothesesOutput(BaseModel):
    model_config = STRICT
    hypotheses: Annotated[list[Hypothesis], Field(min_length=1, max_length=3)]

    @model_validator(mode="after")
    def _unique(self) -> "HypothesesOutput":
        ids = [h.id for h in self.hypotheses]
        pairs = [(h.service, h.category) for h in self.hypotheses]
        if len(set(ids)) != len(ids) or len(set(pairs)) != len(pairs):
            raise PydanticCustomError("duplicate", "duplicate hypothesis id or (service, category)")
        return self


class Claim(BaseModel):
    model_config = STRICT
    text: ShortText
    evidence_ids: Annotated[list[EvidenceId], Field(min_length=1, max_length=8)]

    @field_validator("evidence_ids")
    @classmethod
    def _ev(cls, v: list[str], info: ValidationInfo) -> list[str]:
        known = _registry(info).evidence_ids
        if any(e not in known for e in v):
            raise _unknown("evidence")
        return v


class Verdict(BaseModel):
    """The LLM proposes; code decides the evidence-ladder rung. There is no `rung` field."""

    model_config = STRICT
    root_service: ServiceName
    category: Category
    confidence: Annotated[float, Field(ge=0.0, le=1.0)]
    claims: Annotated[list[Claim], Field(min_length=1, max_length=6)]

    @field_validator("root_service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v


class RemediationProposal(BaseModel):
    model_config = STRICT
    action: Action
    target_service: ServiceName
    change_id: ChangeId | None = None
    patch_diff: Annotated[str, StringConstraints(max_length=8000)] | None = None

    @field_validator("target_service")
    @classmethod
    def _svc(cls, v: str, info: ValidationInfo) -> str:
        if v not in _registry(info).services:
            raise _unknown("service")
        return v

    @model_validator(mode="after")
    def _shape(self, info: ValidationInfo) -> "RemediationProposal":
        if self.action in (Action.ROLLBACK, Action.CONFIG_REVERT):
            if self.change_id is None or self.patch_diff is not None:
                raise PydanticCustomError("bad_shape", "rollback/config_revert need change_id and no patch")
            if self.change_id not in _registry(info).change_ids:
                raise _unknown("change")
        elif self.action is Action.CODE_PATCH:
            if not self.patch_diff or self.change_id is not None:
                raise PydanticCustomError("bad_shape", "code_patch needs patch_diff and no change_id")
        else:  # ESCALATE
            if self.change_id is not None or self.patch_diff is not None:
                raise PydanticCustomError("bad_shape", "escalate carries no change or patch")
        return self


class ProbeResult(BaseModel):
    """Produced by code, never by the LLM. Still validated: it is persisted and replayed."""

    model_config = STRICT
    probe_id: Annotated[str, StringConstraints(pattern=r"^P-\d{1,3}$")]
    outcome: Outcome
    observed: Annotated[dict[str, float | int | bool | str], Field(max_length=12)]
    duration_ms: Annotated[int, Field(ge=0, le=120_000)]
    bytes_read: Annotated[int, Field(ge=0, le=65_536)] = 0

    @field_validator("observed")
    @classmethod
    def _bounded_strings(cls, v: dict[str, Any]) -> dict[str, Any]:
        for k, val in v.items():
            if len(k) > 40 or (isinstance(val, str) and len(val) > 120):
                raise PydanticCustomError("too_long", "observed key/value too long")
        return v


# ---------------------------------------------------------------------- parsing
class Failure(StrEnum):
    MALFORMED_JSON = "MALFORMED_JSON"
    SCHEMA_VIOLATION = "SCHEMA_VIOLATION"
    UNKNOWN_REFERENCE = "UNKNOWN_REFERENCE"


T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class ParseResult(Generic[T]):
    value: T | None
    failure: Failure | None = None
    # Machine-readable "path:error_type" only. Raw model text is never echoed back,
    # so a repair prompt cannot become an injection channel.
    errors: tuple[str, ...] = ()


_FENCE = re.compile(r"\A\s*```(?:json)?\s*\n(.*)\n```\s*\Z", re.DOTALL)


def strip_single_code_fence(raw: str) -> str:
    m = _FENCE.match(raw)
    return m.group(1) if m else raw


def parse_llm_output(model: type[T], raw: str, registry: Registry) -> ParseResult[T]:
    if len(raw.encode("utf-8", errors="replace")) > MAX_RAW_BYTES:
        return ParseResult(None, Failure.MALFORMED_JSON, ("$:too_large",))
    text = strip_single_code_fence(raw).strip()
    try:
        json.loads(text)
    except ValueError:
        return ParseResult(None, Failure.MALFORMED_JSON, ("$:json_invalid",))
    try:
        return ParseResult(model.model_validate_json(text, context=registry))
    except ValidationError as exc:
        errs = tuple(f"{'.'.join(str(p) for p in e['loc'])}:{e['type']}" for e in exc.errors())
        only_refs = all(e["type"] == "unknown_ref" for e in exc.errors())
        return ParseResult(None, Failure.UNKNOWN_REFERENCE if only_refs else Failure.SCHEMA_VIOLATION, errs)
