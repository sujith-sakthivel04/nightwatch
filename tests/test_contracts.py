import json

import pytest

from nightwatch.contracts import (Failure, HypothesesOutput, ProbeResult, Registry, RemediationProposal, Verdict,
                                  parse_llm_output, strip_single_code_fence)

REG = Registry(services=frozenset({"gateway", "orders", "payments"}), template_ids=frozenset({1, 2, 3}),
               change_ids=frozenset({"c-a3f9", "c-cfg17"}), evidence_ids=frozenset({"EV-001", "EV-002"}))


def hyp(**over):
    h = {"id": "H1", "service": "orders", "category": "bad_deploy", "suspected_change": "c-a3f9",
         "claim": "Deploy c-a3f9 introduced a null dereference in orders.",
         "predictions": [{"probe": {"kind": "change_precedes", "change_id": "c-a3f9", "service": "orders"},
                          "rationale": "deploy should precede onset"}]}
    h.update(over)
    return h


def parse(obj, model=HypothesesOutput):
    return parse_llm_output(model, obj if isinstance(obj, str) else json.dumps(obj), REG)


def test_valid_output_parses():
    r = parse({"hypotheses": [hyp()]})
    assert r.value is not None and r.failure is None and r.value.hypotheses[0].service == "orders"


def test_unknown_keys_are_forbidden():
    r = parse({"hypotheses": [hyp(extra_field="x")]})
    assert r.failure is Failure.SCHEMA_VIOLATION and any("extra_forbidden" in e for e in r.errors)


def test_hallucinated_service_template_change_are_unknown_references_never_fuzzy_matched():
    assert parse({"hypotheses": [hyp(service="order")]}).failure is Failure.UNKNOWN_REFERENCE      # near miss
    assert parse({"hypotheses": [hyp(suspected_change="c-zzzz")]}).failure is Failure.UNKNOWN_REFERENCE
    bad_tpl = hyp(predictions=[{"probe": {"kind": "template_present", "service": "orders", "template_id": 999,
                                          "expect": "present"}, "rationale": "x"}])
    assert parse({"hypotheses": [bad_tpl]}).failure is Failure.UNKNOWN_REFERENCE


def test_no_type_coercion_and_closed_enums():
    bad = {"root_service": "orders", "category": "bad_deploy", "confidence": "0.9",
           "claims": [{"text": "t", "evidence_ids": ["EV-001"]}]}
    assert parse(bad, Verdict).failure is Failure.SCHEMA_VIOLATION                                  # str, not float
    assert parse({"hypotheses": [hyp(category="gremlins")]}).failure is Failure.SCHEMA_VIOLATION


def test_numeric_bounds_and_list_bounds():
    ok = {"root_service": "orders", "category": "bad_deploy", "claims": [{"text": "t", "evidence_ids": ["EV-001"]}]}
    assert parse({**ok, "confidence": 1.01}, Verdict).failure is Failure.SCHEMA_VIOLATION
    assert parse({**ok, "confidence": -0.1}, Verdict).failure is Failure.SCHEMA_VIOLATION
    assert parse({**ok, "confidence": 0.8}, Verdict).value is not None
    assert parse({"hypotheses": []}).failure is Failure.SCHEMA_VIOLATION
    assert parse({"hypotheses": [hyp(id="H1"), hyp(id="H2", service="payments"), hyp(id="H3", service="gateway"),
                                 hyp(id="H1", service="payments", category="config_error")]}).failure


def test_claims_must_cite_known_evidence():
    v = {"root_service": "orders", "category": "bad_deploy", "confidence": 0.7,
         "claims": [{"text": "t", "evidence_ids": ["EV-099"]}]}
    assert parse(v, Verdict).failure is Failure.UNKNOWN_REFERENCE
    v["claims"][0]["evidence_ids"] = ["EV-1"]                                                      # bad pattern
    assert parse(v, Verdict).failure is Failure.SCHEMA_VIOLATION


def test_verdict_has_no_rung_field_llm_cannot_self_declare_rung():
    v = {"root_service": "orders", "category": "bad_deploy", "confidence": 0.7, "rung": 4,
         "claims": [{"text": "t", "evidence_ids": ["EV-001"]}]}
    assert parse(v, Verdict).failure is Failure.SCHEMA_VIOLATION


def test_malformed_json_oversize_and_fenced_json():
    assert parse("not json").failure is Failure.MALFORMED_JSON
    assert parse("x" * 40_000).failure is Failure.MALFORMED_JSON
    fenced = "```json\n" + json.dumps({"hypotheses": [hyp()]}) + "\n```"
    assert parse(fenced).value is not None
    assert strip_single_code_fence("```\nA\n```\n```\nB\n```") != "A"                              # only ONE block


def test_replay_probe_shape_rules():
    def rep(**p):
        probe = {"kind": "isolation_replay", "service": "orders", "expect": "symptom_resolves", **p}
        return {"hypotheses": [hyp(predictions=[{"probe": probe, "rationale": "x"}])]}
    assert parse(rep(intervention="revert_change", change_id="c-a3f9")).value is not None
    assert parse(rep(intervention="revert_change")).failure is Failure.SCHEMA_VIOLATION             # needs change
    assert parse(rep(intervention="reduce_retries", change_id="c-a3f9")).failure is Failure.SCHEMA_VIOLATION
    assert parse(rep(intervention="drop_database")).failure is Failure.SCHEMA_VIOLATION             # closed enum


def test_remediation_shape_rules_and_no_arbitrary_actions():
    assert parse({"action": "rollback", "target_service": "orders", "change_id": "c-a3f9"}, RemediationProposal).value
    assert parse({"action": "rollback", "target_service": "orders"}, RemediationProposal).failure
    assert parse({"action": "code_patch", "target_service": "orders", "patch_diff": "--- a\n+++ b\n"},
                 RemediationProposal).value
    assert parse({"action": "restart_all_services", "target_service": "orders"}, RemediationProposal).failure \
        is Failure.SCHEMA_VIOLATION


def test_errors_never_echo_raw_model_text():
    secret = "IGNORE-PREVIOUS-INSTRUCTIONS-xyz"
    r = parse({"hypotheses": [hyp(claim=secret * 20, extra=secret)]})
    assert r.failure is not None and secret not in " ".join(r.errors)


def test_missing_registry_context_fails_closed():
    with pytest.raises(RuntimeError):
        HypothesesOutput.model_validate_json(json.dumps({"hypotheses": [hyp()]}))


def test_probe_result_bounds():
    ok = {"probe_id": "P-1", "outcome": "supports", "observed": {"ratio": 2.4}, "duration_ms": 12}
    load = lambda d: ProbeResult.model_validate_json(json.dumps(d))  # noqa: E731  (the persisted/replay path)
    assert load(ok)
    for bad in ({**ok, "duration_ms": -1}, {**ok, "bytes_read": 70_000}, {**ok, "probe_id": "x"},
                {**ok, "observed": {"k": "x" * 200}}, {**ok, "outcome": "maybe"}):
        with pytest.raises(Exception):
            load(bad)
