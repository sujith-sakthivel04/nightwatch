import re
from pathlib import Path

import pytest

from nightwatch.states import (LEGAL, MAX_PROBES, MAX_REMEDIATIONS, MAX_REPLAYS, REQUIRED_GATES, TERMINAL, Event,
                               EventKind as K, IllegalTransition, PreconditionFailed, Reason, RecoveryKind, State as S,
                               idem_key, recovery_actions, unmet_preconditions, validate_state_change)

SQL = (Path(__file__).resolve().parents[1] / "db/migrations/001_init.sql").read_text()


def ev(seq, kind, **payload):
    return Event(seq, kind, f"k{seq:08d}", 1, payload)


def test_python_and_sql_transition_tables_do_not_drift():
    block = SQL.split("INSERT INTO legal_transitions")[1].split(";")[0]
    sql_pairs = set(re.findall(r"\('(\w+)','(\w+)'\)", block))
    py_pairs = {(a.value, b.value) for a, tos in LEGAL.items() for b in tos}
    assert sql_pairs == py_pairs


def test_sql_enums_match_python_enums():
    for enum_name, py in (("incident_state", S), ("escalation_reason", Reason), ("event_kind", K)):
        body = re.search(rf"CREATE TYPE {enum_name} AS ENUM\s*\((.*?)\);", SQL, re.S).group(1)
        assert set(re.findall(r"'(\w+)'", body)) == {m.value for m in py}


def test_terminal_states_have_no_exits_and_everything_else_can_escalate():
    for t in TERMINAL:
        assert LEGAL[t] == frozenset()
    for s in S:
        if s not in TERMINAL:
            assert S.ESCALATED in LEGAL[s] and S.ABORTED in LEGAL[s]


def test_budgets_are_pinned():
    assert (MAX_PROBES, MAX_REPLAYS, MAX_REMEDIATIONS, REQUIRED_GATES) == (8, 2, 2, ("G1", "G2", "G3"))


def test_illegal_and_reason_rules():
    with pytest.raises(IllegalTransition):
        validate_state_change(S.LOCALIZED, S.GATED, [])
    with pytest.raises(IllegalTransition):
        validate_state_change(S.VERIFIED, S.ESCALATED, [], Reason.GATE_FAILED)
    with pytest.raises(IllegalTransition):
        validate_state_change(S.DETECTED, S.ESCALATED, [])                    # reason required
    with pytest.raises(IllegalTransition):
        validate_state_change(S.DETECTED, S.LOCALIZED, [ev(1, K.LOCALIZER_RESULT)], Reason.GATE_FAILED)


def test_cannot_localize_hypothesize_or_falsify_without_the_prior_artifact():
    assert unmet_preconditions(S.DETECTED, S.LOCALIZED, [])
    assert unmet_preconditions(S.LOCALIZED, S.HYPOTHESIZED, [])
    assert unmet_preconditions(S.HYPOTHESIZED, S.FALSIFYING, [])
    assert not unmet_preconditions(S.HYPOTHESIZED, S.FALSIFYING, [ev(1, K.PROBE_PREREGISTERED, probe_kind="metric_shift")])


def test_probe_loop_needs_unrun_prediction_and_respects_budget():
    pre = [ev(1, K.PROBE_PREREGISTERED, probe_kind="metric_shift")]
    assert not unmet_preconditions(S.FALSIFYING, S.FALSIFYING, pre)
    assert unmet_preconditions(S.FALSIFYING, S.FALSIFYING, pre + [ev(2, K.PROBE_INTENT, probe_id="P-1")])
    many = [ev(i, K.PROBE_PREREGISTERED, probe_kind="x") for i in range(1, 12)] + \
           [ev(20 + i, K.PROBE_INTENT, probe_id=f"P-{i}") for i in range(MAX_PROBES)]
    assert any("budget" in p for p in unmet_preconditions(S.FALSIFYING, S.FALSIFYING, many))


def test_replay_requires_preregistration_and_budget():
    assert unmet_preconditions(S.FALSIFYING, S.REPLAYING, [ev(1, K.PROBE_PREREGISTERED, probe_kind="metric_shift")])
    ok = [ev(1, K.PROBE_PREREGISTERED, probe_kind="isolation_replay")]
    assert not unmet_preconditions(S.FALSIFYING, S.REPLAYING, ok)
    spent = ok + [ev(2, K.REPLAY_INTENT, run_id="r1"), ev(3, K.REPLAY_INTENT, run_id="r2")]
    assert unmet_preconditions(S.FALSIFYING, S.REPLAYING, spent)


def gated_base(rung=4, ambiguous=False, discriminating=False):
    evs = [ev(1, K.LOCALIZER_RESULT, ambiguous=ambiguous)]
    if discriminating:
        evs.append(ev(2, K.PROBE_RESULT, probe_id="P-1", discriminating=True))
    evs += [ev(3, K.VERDICT_ACCEPTED, rung=rung), ev(4, K.REMEDIATION_PROPOSED, action="rollback")]
    return evs


def test_gated_needs_rung_3_or_higher():
    assert not unmet_preconditions(S.FALSIFYING, S.GATED, gated_base(rung=3))
    assert unmet_preconditions(S.FALSIFYING, S.GATED, gated_base(rung=2))


def test_unresolved_localizer_ambiguity_blocks_gating():
    assert any("AMBIGUOUS" in p for p in unmet_preconditions(S.FALSIFYING, S.GATED, gated_base(ambiguous=True)))
    assert not unmet_preconditions(S.FALSIFYING, S.GATED, gated_base(ambiguous=True, discriminating=True))


def test_verified_requires_all_three_gates_after_latest_remediation():
    base = gated_base()
    g = lambda n, gate, passed: ev(n, K.GATE_RESULT, gate=gate, passed=passed)  # noqa: E731
    assert unmet_preconditions(S.GATED, S.VERIFIED, base + [g(5, "G1", True), g(6, "G2", True)])
    assert not unmet_preconditions(S.GATED, S.VERIFIED, base + [g(5, "G1", True), g(6, "G2", True), g(7, "G3", True)])
    # a failed G3 after an earlier pass wins (latest result per gate)
    assert unmet_preconditions(S.GATED, S.VERIFIED, base + [g(5, "G1", True), g(6, "G2", True), g(7, "G3", True), g(8, "G3", False)])
    # a NEW remediation invalidates earlier gate passes
    stale = base + [g(5, "G1", True), g(6, "G2", True), g(7, "G3", True), ev(8, K.REMEDIATION_PROPOSED, action="code_patch")]
    assert len(unmet_preconditions(S.GATED, S.VERIFIED, stale)) == 3


def test_regating_only_after_failed_gate_with_new_remediation_and_within_budget():
    failed = gated_base() + [ev(5, K.GATE_RESULT, gate="G1", passed=False)]
    assert unmet_preconditions(S.GATED, S.GATED, failed)                                    # no new remediation yet
    retry = failed + [ev(6, K.REMEDIATION_PROPOSED, action="code_patch")]
    assert not unmet_preconditions(S.GATED, S.GATED, retry)
    third = retry + [ev(7, K.GATE_RESULT, gate="G1", passed=False), ev(8, K.REMEDIATION_PROPOSED, action="code_patch")]
    assert any("budget" in p for p in unmet_preconditions(S.GATED, S.GATED, third))


def test_idempotency_key_is_deterministic_and_input_sensitive():
    a = idem_key("inc-1", "probe", {"probe_id": "P-1", "spec": {"a": 1, "b": 2}})
    assert a == idem_key("inc-1", "probe", {"spec": {"b": 2, "a": 1}, "probe_id": "P-1"})   # key order irrelevant
    assert a != idem_key("inc-1", "probe", {"probe_id": "P-2", "spec": {"a": 1, "b": 2}})
    assert a != idem_key("inc-2", "probe", {"probe_id": "P-1", "spec": {"a": 1, "b": 2}})
    assert len(a) == 32


def test_recovery_plan_reruns_probes_and_tears_down_replays():
    evs = [ev(1, K.PROBE_INTENT, probe_id="P-1"), ev(2, K.PROBE_RESULT, probe_id="P-1"),
           ev(3, K.PROBE_INTENT, probe_id="P-2"),
           ev(4, K.REPLAY_INTENT, run_id="run-a"), ev(5, K.REPLAY_RESULT, run_id="run-a"),
           ev(6, K.REPLAY_INTENT, run_id="run-b")]
    plan = recovery_actions(evs)
    assert [(a.kind, a.ref) for a in plan] == [(RecoveryKind.RERUN_READONLY_PROBE, "P-2"),
                                               (RecoveryKind.TEARDOWN_AND_RERUN_REPLAY, "run-b")]


def test_gated_requires_a_remediation_even_with_an_accepted_verdict():
    evs = [ev(1, K.LOCALIZER_RESULT, ambiguous=False), ev(2, K.VERDICT_ACCEPTED, rung=4)]
    assert any("REMEDIATION_PROPOSED" in p for p in unmet_preconditions(S.FALSIFYING, S.GATED, evs))
