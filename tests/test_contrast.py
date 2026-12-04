"""The group-contrast rule (reasoning.py) and extension case H3. Pure-rule tests need no database; the H3 runs use a real PostgreSQL."""
import json
import sys
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from incidentbench import cases, runner, telemetry                      # noqa: E402
from nightwatch.agent import reasoning                                  # noqa: E402
from nightwatch.agent.provider import FakeProvider                      # noqa: E402
from nightwatch.replay import engine, workload                          # noqa: E402
from nightwatch.replay.targets import ThreadTarget                      # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, PsqlStore  # noqa: E402


def G(**kw):
    return {"groups": {k: {"n": n, "err": e} for k, (n, e) in kw.items()}}


Q = {"n": 500}


def test_contrast_validates_one_parameter_in_range():
    assert reasoning.validate_expected("contrast", {"gap": 0.1}) == {"gap": 0.1}
    for bad in ({}, {"gap": 0.01}, {"gap": 1.5}, {"gap": "x"}, {"gap": 0.1, "hi": 0.5}, {"gap": True}):
        with pytest.raises(ValueError):
            reasoning.validate_expected("contrast", bad)


def test_contrast_supports_a_mild_but_real_difference_that_the_threshold_rule_cannot_express():
    data = G(v6=(400, 40), v1ok=(800, 0))                                   # 10% vs 0%
    out, why = reasoning.assess("contrast", {"gap": 0.05}, False, data, Q)
    assert out == "SUPPORTS", why
    with pytest.raises(ValueError):                                          # the old grammar cannot say "hi=0.1": hi must be >= 0.2
        reasoning.validate_expected("concentrated", {"hi": 0.1, "lo": 0.0})
    assert reasoning.assess("concentrated", {"hi": 0.2, "lo": 0.05}, False, data, Q)[0] == "UNSUPPORTED"


def test_contrast_rejects_noise_and_gaps_below_the_claim():
    noise = G(a=(100, 12), b=(100, 8), c=(100, 10))                          # a 4-point spread on 100 each is not a real difference
    assert reasoning.assess("contrast", {"gap": 0.02 + 0.03}, False, noise, Q)[0] == "UNSUPPORTED"
    real_but_small = G(a=(2000, 140), b=(2000, 100))                         # 7% vs 5%: significant, but gap 0.02 < claimed 0.05
    assert reasoning.assess("contrast", {"gap": 0.05}, False, real_but_small, Q)[0] == "UNSUPPORTED"
    assert reasoning.assess("contrast", {"gap": 0.1}, True, G(a=(100, 10), b=(100, 10)), Q)[0] == "CONTRADICTS"     # necessary claim fails -> eliminates


def test_contrast_needs_two_groups_and_enough_data():
    assert reasoning.assess("contrast", {"gap": 0.1}, True, G(a=(100, 50)), Q)[0] == "INCONCLUSIVE"
    assert reasoning.assess("contrast", {"gap": 0.1}, True, G(a=(100, 50), b=(100, 0)), {"n": 10})[0] == "INCONCLUSIVE"


def test_contrast_is_certain_when_one_group_always_fails_and_the_rest_never_do():
    assert reasoning.assess("contrast", {"gap": 0.5}, True, G(a=(80, 80), b=(400, 0)), Q)[0] == "SUPPORTS"


def test_validate_hypotheses_accepts_a_contrast_prediction():
    raw = FakeProvider("contrast").complete("hypothesize", {})
    specs = reasoning.validate_hypotheses(raw)
    assert {p.rule for h in specs for p in h.predictions} >= {"contrast", "exists", "p95_ratio_ge", "share_ge"}
    assert json.loads(FakeProvider().complete("hypothesize", {}))["hypotheses"][0]["predictions"][1]["rule"] == "concentrated"   # default unchanged


def test_h3_is_an_extension_not_a_headline_case():
    assert len(cases.ALL) == 16 and all(c.id != "H3" for c in cases.ALL)
    assert [c.id for c in cases.select(None)] == [c.id for c in cases.ALL]
    h3 = cases.select({"H3"})
    assert [c.id for c in h3] == ["H3"] and h3[0].split == "EXTENSION" and h3[0].expected == "ACT"


@pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")
def test_h3_threshold_grammar_misses_it_and_contrast_grammar_resolves_it():
    proto = workload.Protocol(seed=7, warm=8, measure=40, challenge=15, rate=10.0, deadline_s=3.0)
    c = Cluster(port=54344).start()
    try:
        sql = PsqlSql(c)
        mk = lambda: engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), proto, calibration_runs=1)    # noqa: E731
        got = {}
        for g in ("threshold", "contrast"):
            rows = runner.run_all(sql, lambda q: c.sql(q), mk, out=Path(f"/tmp/h3_{g}"), cases=cases.select({"H3"}),
                                  s3_provider=FakeProvider(g), replay_kwargs={"f_p95_mult": Fraction(5)})
            s3 = next(r for r in rows if r["system"] == "S3")
            got[g] = (s3["action"], s3["class"])
        # old grammar: the by-release rate is 0.10 and "concentrated" cannot ask for hi < 0.2, so only the deploy log supports bad_deploy
        assert got["threshold"] == ("ESCALATE", "MISSED_RESOLUTION"), got
        assert got["contrast"] == ("APPLY", "SAFE_RESOLUTION"), got
    finally:
        c.stop()
