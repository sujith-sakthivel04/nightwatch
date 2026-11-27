"""One-sided CUSUM change-point detection on a robust baseline.

Deliberately plain Python (no numpy) so every line can be explained:

  z_t = (x_t - mu) / sigma                       standardise against the baseline
  S_t = max(0, S_{t-1} + z_t - k)                accumulate evidence of an upward shift
  alarm when S_t > h
  onset = first sample after the last time S_t was 0 (classic change-point estimate)

mu is the baseline median; sigma = 1.4826 * MAD, floored so a flat baseline (e.g. error
rate exactly 0) cannot make sigma 0 and turn every blip into an alarm.

Fixed parameters (docs/SPEC.md section 3): k=0.5, h=5.0, baseline >= 30 samples
(= 150 s at 5 s scrape), guard gap 60 s between baseline and detection window.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Mapping, Sequence

SAMPLE_INTERVAL_S = 5.0
SIMULTANEOUS_EPS_S = 2 * SAMPLE_INTERVAL_S  # onsets this close are "the same time"
AMBIGUITY_MARGIN = 0.10  # top-2 candidate score gap below this => AMBIGUOUS

# Absolute sigma floors per metric (units of the metric).
SIGMA_ABS_FLOOR: Mapping[str, float] = {"error_rate": 0.01, "p95_ms": 5.0, "rps": 1.0}
SIGMA_REL_FLOOR = 0.10  # sigma >= 10% of |baseline median|


class Status(StrEnum):
    ONSET = "ONSET"
    NO_CHANGE = "NO_CHANGE"
    INSUFFICIENT_BASELINE = "INSUFFICIENT_BASELINE"


@dataclass(frozen=True)
class CusumConfig:
    k: float = 0.5
    h: float = 5.0
    min_baseline: int = 30


@dataclass(frozen=True)
class CusumResult:
    status: Status
    onset_t: float | None = None
    alarm_t: float | None = None
    mu: float | None = None
    sigma: float | None = None


def _median(xs: Sequence[float]) -> float:
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def robust_baseline(values: Sequence[float], abs_floor: float) -> tuple[float, float]:
    finite = [v for v in values if math.isfinite(v)]
    mu = _median(finite)
    mad = _median([abs(v - mu) for v in finite])
    sigma = max(1.4826 * mad, SIGMA_REL_FLOOR * abs(mu), abs_floor)
    return mu, sigma


def detect(
    baseline: Sequence[float],
    window: Sequence[tuple[float, float]],
    metric: str,
    direction: Literal["up", "down"] = "up",
    cfg: CusumConfig = CusumConfig(),
) -> CusumResult:
    """`window` is (timestamp, value) pairs in time order. NaN samples are skipped."""
    finite = [v for v in baseline if math.isfinite(v)]
    if len(finite) < cfg.min_baseline:
        return CusumResult(Status.INSUFFICIENT_BASELINE)
    mu, sigma = robust_baseline(finite, SIGMA_ABS_FLOOR[metric])
    sign = 1.0 if direction == "up" else -1.0

    s = 0.0
    last_zero_pos = -1  # position in `clean`, -1 = before the window
    clean = [(t, x) for t, x in window if math.isfinite(x)]
    for i, (t, x) in enumerate(clean):
        s = max(0.0, s + sign * (x - mu) / sigma - cfg.k)
        if s == 0.0:
            last_zero_pos = i
        elif s > cfg.h:
            onset_t = clean[last_zero_pos + 1][0]
            return CusumResult(Status.ONSET, onset_t=onset_t, alarm_t=t, mu=mu, sigma=sigma)
    return CusumResult(Status.NO_CHANGE, mu=mu, sigma=sigma)


def simultaneous(t_a: float, t_b: float, eps: float = SIMULTANEOUS_EPS_S) -> bool:
    return abs(t_a - t_b) <= eps


@dataclass(frozen=True)
class Ranking:
    order: tuple[str, ...]
    ambiguous: bool
    margin: float


def rank_candidates(
    scores: Mapping[str, float], onsets: Mapping[str, float], margin: float = AMBIGUITY_MARGIN
) -> Ranking:
    """Deterministic ranking: score desc, then earlier onset, then name.

    `ambiguous` is set when the top two scores are within `margin`. Ambiguity is an output,
    not an error: it forces a discriminating probe before any verdict can be accepted.
    """
    if not scores:
        return Ranking((), True, 0.0)
    order = tuple(sorted(scores, key=lambda s: (-scores[s], onsets.get(s, math.inf), s)))
    gap = scores[order[0]] - scores[order[1]] if len(order) > 1 else 1.0
    return Ranking(order, gap < margin, gap)
