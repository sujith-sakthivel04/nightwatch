import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "shoplite"))
from bench.loadgen import make_request, trace_id_for  # noqa: E402
from shoplite.common.faults import FaultSpec, applies, parse_deploy, parse_emit_log, parse_fault  # noqa: E402


def test_fault_targeting_is_deterministic_per_trace_and_roughly_matches_pct():
    spec = FaultSpec(kind="null_deref_orders", pct=40)
    ids = [trace_id_for(1101, i) for i in range(2000)]
    first = [applies(spec, t) for t in ids]
    assert first == [applies(spec, t) for t in ids]                        # same ids => same decisions
    assert 0.35 < sum(first) / len(first) < 0.45
    assert not any(applies(FaultSpec(kind="none"), t) for t in ids)


def test_loadgen_is_reproducible_for_a_seed_and_differs_across_seeds():
    a = [make_request(r) for r in [random.Random(5)] for _ in range(50)]
    b = [make_request(r) for r in [random.Random(5)] for _ in range(50)]
    c = [make_request(r) for r in [random.Random(6)] for _ in range(50)]
    assert a == b and a != c
    assert trace_id_for(1, 2) == trace_id_for(1, 2) != trace_id_for(1, 3)
    assert len(trace_id_for(1, 2)) == 32


@pytest.mark.parametrize("service,body", [
    ("orders", {"kind": "slow_payments", "delay_ms": 5}),      # wrong service for this fault
    ("payments", {"kind": "slow_payments"}),                   # missing delay
    ("payments", {"kind": "slow_payments", "delay_ms": 10_001}),
    ("orders", {"kind": "null_deref_orders", "pct": 0}),
    ("orders", {"kind": "null_deref_orders", "pct": 101}),
    ("orders", {"kind": "null_deref_orders", "pct": True}),    # bool is not an int here
    ("orders", {"kind": "drop_tables"}),
    ("gateway", {"kind": "null_deref_orders"}),
    ("orders", {"kind": "none", "extra": 1}),
    ("orders", "none"),
])
def test_invalid_fault_specs_rejected(service, body):
    with pytest.raises(ValueError):
        parse_fault(service, body)


def test_deploy_and_emit_log_validation():
    assert parse_deploy({"change_id": "c-a3f9", "kind": "deploy", "description": "x"})["change_id"] == "c-a3f9"
    for bad in ({"change_id": "a3f9", "kind": "deploy", "description": "x"},
                {"change_id": "c-a3f9", "kind": "hotfix", "description": "x"},
                {"change_id": "c-a3f9", "kind": "deploy", "description": "x" * 201},
                {"change_id": "c-a3f9", "kind": "deploy"}):
        with pytest.raises(ValueError):
            parse_deploy(bad)
    with pytest.raises(ValueError):
        parse_emit_log({"message": ""})
    with pytest.raises(ValueError):
        parse_emit_log({"message": "x" * 301})
