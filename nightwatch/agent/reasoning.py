"""Deterministic reasoning over registered predictions. The model proposes; this module validates and decides.

Outcomes: SUPPORTS / UNSUPPORTED / CONTRADICTS / INCONCLUSIVE. Only a failed NECESSARY claim contradicts (a hypothesis
is eliminated only by something it cannot do without); a failed non-necessary claim is merely unsupported. A leader needs
exactly one surviving hypothesis AND supports from >= 2 independent lineages."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from nightwatch.sanitize import injection_hits

from . import probes

CATEGORIES = ("bad_deploy", "config_error", "slow_dependency", "retry_amplification")
RULES = {"deploys_between": {"exists"}, "error_concentration": {"concentrated", "contrast"},
         "latency_window": {"p95_ratio_ge"}, "attempt_amplification": {"share_ge"}}
MIN_N = 30
CONTRAST_Z = 3.0      # |z| of the two-proportion test, worst group vs all other groups pooled (a fixed rule, not model-chosen)


def _two_prop_z(x1: int, n1: int, x2: int, n2: int) -> float:
    """Pooled two-proportion z. Zero variance with different rates is a certain difference (inf); equal rates give 0."""
    p = (x1 + x2) / (n1 + n2)
    se = (p * (1 - p) * (1 / n1 + 1 / n2)) ** 0.5
    if se == 0:
        return float("inf") if x1 / n1 != x2 / n2 else 0.0
    return (x1 / n1 - x2 / n2) / se
ID_RE = re.compile(r"^h[0-9]{1,2}$")


@dataclass(frozen=True)
class PredSpec:
    probe: str
    params: dict
    rule: str
    expected: dict
    necessary: bool


@dataclass(frozen=True)
class HypSpec:
    id: str
    category: str
    subject: str
    claim: str
    predictions: tuple[PredSpec, ...]


def _num(x, lo, hi, name):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not lo <= x <= hi:
        raise ValueError(f"{name} must be a number in [{lo},{hi}]")
    return float(x)


def validate_expected(rule: str, e) -> dict:
    if not isinstance(e, dict):
        raise ValueError("expected must be an object")
    if rule == "exists":
        if e:
            raise ValueError("exists takes no parameters")
        return {}
    if rule == "concentrated":
        if set(e) != {"hi", "lo"}:
            raise ValueError("concentrated takes hi, lo")
        return {"hi": _num(e["hi"], 0.2, 1, "hi"), "lo": _num(e["lo"], 0, 0.2, "lo")}
    if rule == "contrast":
        if set(e) != {"gap"}:
            raise ValueError("contrast takes gap")
        return {"gap": _num(e["gap"], 0.05, 1, "gap")}
    if rule == "p95_ratio_ge":
        if set(e) != {"ratio"}:
            raise ValueError("p95_ratio_ge takes ratio")
        return {"ratio": _num(e["ratio"], 1.2, 20, "ratio")}
    if rule == "share_ge":
        if set(e) != {"share"}:
            raise ValueError("share_ge takes share")
        return {"share": _num(e["share"], 0.01, 1, "share")}
    raise ValueError(f"unknown rule {rule!r}")


def validate_hypotheses(raw: str) -> list[HypSpec]:
    try:
        doc = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        raise ValueError("not JSON") from None
    if not isinstance(doc, dict) or set(doc) != {"hypotheses"} or not isinstance(doc["hypotheses"], list) or not 1 <= len(doc["hypotheses"]) <= 6:
        raise ValueError("expected {hypotheses:[1..6]}")
    out, seen_ids, seen_cats = [], set(), set()
    for h in doc["hypotheses"]:
        if not isinstance(h, dict) or set(h) != {"id", "category", "subject", "claim", "predictions"}:
            raise ValueError("bad hypothesis fields")
        if not isinstance(h["id"], str) or not ID_RE.match(h["id"]) or h["id"] in seen_ids:
            raise ValueError("bad or duplicate id")
        if h["category"] not in CATEGORIES or h["category"] in seen_cats:
            raise ValueError("unknown or duplicate category")
        if h["subject"] != "shop":
            raise ValueError("subject must be a known service")
        if not isinstance(h["claim"], str) or not 1 <= len(h["claim"]) <= 200 or injection_hits(h["claim"]):
            raise ValueError("claim must be 1..200 chars and clean")
        preds = h["predictions"]
        if not isinstance(preds, list) or not 1 <= len(preds) <= 3:
            raise ValueError("1..3 predictions per hypothesis")
        ps = []
        for p in preds:
            if not isinstance(p, dict) or set(p) != {"probe", "params", "rule", "expected", "necessary"}:
                raise ValueError("bad prediction fields")
            if p["probe"] not in RULES or p["rule"] not in RULES[p["probe"]] or not isinstance(p["necessary"], bool):
                raise ValueError("probe/rule not allowed")
            if not isinstance(p["params"], dict):
                raise ValueError("params must be an object")
            probes.check_params(p["probe"], p["params"])
            ps.append(PredSpec(p["probe"], dict(p["params"]), p["rule"], validate_expected(p["rule"], p["expected"]), p["necessary"]))
        seen_ids.add(h["id"]); seen_cats.add(h["category"])
        out.append(HypSpec(h["id"], h["category"], h["subject"], h["claim"], tuple(ps)))
    return out


def validate_candidate(raw: str, allowed: set[str]) -> tuple[str, str]:
    try:
        doc = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        raise ValueError("not JSON") from None
    if not isinstance(doc, dict) or set(doc) != {"candidate", "rationale"}:
        raise ValueError("expected {candidate, rationale}")
    if doc["candidate"] not in allowed:
        raise ValueError("candidate is not an eligible release")
    r = doc["rationale"]
    if not isinstance(r, str) or not 1 <= len(r) <= 300 or injection_hits(r):
        raise ValueError("bad rationale")
    return doc["candidate"], r


def assess(rule: str, expected: dict, necessary: bool, data: dict, quality: dict) -> tuple[str, str]:
    if rule != "exists" and quality.get("n", 0) < MIN_N:
        return "INCONCLUSIVE", f"insufficient_data n={quality.get('n', 0)} < {MIN_N}"
    fail = "CONTRADICTS" if necessary else "UNSUPPORTED"
    if rule == "exists":
        return ("SUPPORTS", f"{data['matching']} matching change(s) in window") if data["matching"] >= 1 else (fail, "no matching change in window")
    if rule == "concentrated":
        rates = [g["err"] / g["n"] for g in data["groups"].values() if g["n"] >= 5]
        if len(rates) < 2:
            return "INCONCLUSIVE", "fewer than two groups with n>=5"
        ok = max(rates) >= expected["hi"] and min(rates) <= expected["lo"]
        return ("SUPPORTS" if ok else fail), f"max_rate={max(rates):.3f} min_rate={min(rates):.3f} need hi>={expected['hi']} lo<={expected['lo']}"
    if rule == "contrast":
        gs = [(g["err"], g["n"]) for g in data["groups"].values() if g["n"] >= 5]
        if len(gs) < 2:
            return "INCONCLUSIVE", "fewer than two groups with n>=5"
        worst = max(gs, key=lambda x: x[0] / x[1])
        rest = [g for g in gs if g is not worst]
        r1 = worst[0] / worst[1]
        r2 = sum(g[0] for g in rest) / sum(g[1] for g in rest)
        z = _two_prop_z(worst[0], worst[1], sum(g[0] for g in rest), sum(g[1] for g in rest))
        ok = r1 - r2 >= expected["gap"] and z >= CONTRAST_Z
        return ("SUPPORTS" if ok else fail), f"worst_group_rate={r1:.3f} rest_rate={r2:.3f} gap={r1 - r2:.3f} z={z:.1f} need gap>={expected['gap']} and z>={CONTRAST_Z}"
    if rule == "p95_ratio_ge":
        base = expected.get("baseline_p95_us")
        if not base or data["p95_us"] is None:
            return "INCONCLUSIVE", "no baseline or no p95"
        ratio = data["p95_us"] / base
        return ("SUPPORTS" if ratio >= expected["ratio"] else fail), f"p95_ratio={ratio:.2f} need >= {expected['ratio']}"
    if rule == "share_ge":
        share = data["retried"] / data["n"]
        return ("SUPPORTS" if share >= expected["share"] else fail), f"retried_share={share:.3f} need >= {expected['share']}"
    raise ValueError(rule)


@dataclass(frozen=True)
class Ranking:
    status: str                 # LEADER | AMBIGUOUS | WEAK | NO_SUPPORT
    leader: str | None
    eliminated: tuple[str, ...]
    survivors: tuple[str, ...]
    lineages: int


def rank(table: dict[str, list[tuple[str, str]]]) -> Ranking:
    """table: hypothesis id -> [(outcome, lineage), ...]"""
    elim = tuple(sorted(h for h, rows in table.items() if any(o == "CONTRADICTS" for o, _ in rows)))
    surv = tuple(sorted(h for h, rows in table.items() if h not in elim and any(o == "SUPPORTS" for o, _ in rows)))
    if not surv:
        return Ranking("NO_SUPPORT", None, elim, surv, 0)
    if len(surv) > 1:
        return Ranking("AMBIGUOUS", None, elim, surv, 0)
    lin = len({l for o, l in table[surv[0]] if o == "SUPPORTS"})
    return Ranking("LEADER" if lin >= 2 else "WEAK", surv[0] if lin >= 2 else None, elim, surv, lin)
