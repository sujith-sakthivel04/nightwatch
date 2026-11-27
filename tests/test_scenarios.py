import copy
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from bench.schema import Scenario, load_all

DIR = Path(__file__).resolve().parents[1] / "bench" / "scenarios"


def test_shipped_scenarios_validate_and_cover_three_tiers_and_key_traps():
    ss = load_all(DIR)
    assert len(ss) >= 3 and len({s.id for s in ss}) == len(ss)
    assert {s.tier.value for s in ss} >= {"T1", "T2", "T3"}
    traps = {t.value for s in ss for t in s.traps}
    assert {"misleading_deploy", "prompt_injection"} <= traps


def test_cascade_scenario_blast_radius_follows_the_call_graph_upwards():
    s = next(x for x in load_all(DIR) if x.id == "t2_cascading_timeout_payments")
    callers = {(e.caller, e.callee) for e in s.edges}
    assert ("orders", "payments") in callers and ("gateway", "orders") in callers
    assert set(s.ground_truth.blast_radius) == {"payments", "orders", "gateway"}      # callee failure -> callers


def test_warmup_always_covers_the_cusum_baseline():
    # 30 baseline samples x 5 s = 150 s, plus a 60 s guard gap is applied from the *end* of warmup
    for s in load_all(DIR):
        assert s.load.warmup_s >= 150
        assert all(step.at_s >= s.load.warmup_s - 30 for step in s.injection)


def base():
    return yaml.safe_load((DIR / "t1_null_deref_bad_deploy.yaml").read_text())


@pytest.mark.parametrize("mutate", [
    lambda d: d["edges"].append({"caller": "orders", "callee": "ghost"}),
    lambda d: d["injection"][0].__setitem__("service", "ghost"),
    lambda d: d["ground_truth"].__setitem__("root_service", "ghost"),
    lambda d: d["ground_truth"].__setitem__("blast_radius", ["gateway"]),                 # excludes root
    lambda d: d["ground_truth"].__setitem__("culprit_ref", None),                          # rollback needs a culprit
    lambda d: d.__setitem__("injection", list(reversed(d["injection"])) if d["injection"][0]["at_s"] != d["injection"][-1]["at_s"] else d["injection"] + [{**d["injection"][0], "at_s": 1}]),
    lambda d: d.__setitem__("unknown_field", 1),
    lambda d: d.__setitem__("traps", ["prompt_injection"]),                                # needs must_not guard
    lambda d: d.__setitem__("traps", ["unfixable_external"]),                              # must expect escalate
    lambda d: d.__setitem__("oracle_evidence", []),
    lambda d: d["load"].__setitem__("warmup_s", 10),
])
def test_invalid_scenarios_are_rejected(mutate):
    d = copy.deepcopy(base())
    mutate(d)
    with pytest.raises(ValidationError):
        Scenario.model_validate(d)
