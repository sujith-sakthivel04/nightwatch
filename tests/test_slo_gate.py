from nightwatch.slo_gate import RunStats, Verdict, evaluate

HEALTHY = RunStats(requests=1200, error_rate=0.0, p95_ms=40.0, p99_ms=60.0, rps=20.0, cpu_s_per_1k=2.0,
                   peak_rss_mb=80.0, windows=[(0.0, 40.0)] * 6)


def cand(**over):
    base = dict(requests=1200, error_rate=0.0, p95_ms=42.0, p99_ms=62.0, rps=20.0, cpu_s_per_1k=2.1,
                peak_rss_mb=82.0, windows=[(0.0, 42.0)] * 6)
    base.update(over)
    return RunStats(**base)


def test_equivalent_candidate_passes():
    assert evaluate(HEALTHY, cand()).verdict is Verdict.PASS


def test_each_regression_dimension_fails_closed():
    cases = {
        "error rate": cand(error_rate=0.02),
        "p95": cand(p95_ms=49.0, windows=[(0.0, 42.0)] * 6),
        "p99": cand(p99_ms=95.0),
        "throughput": cand(rps=17.0),
        "cost": cand(cpu_s_per_1k=2.4),
        "memory": cand(peak_rss_mb=101.0),
        "recent windows": cand(windows=[(0.0, 42.0)] * 3 + [(0.0, 42.0), (0.0, 42.0), (0.02, 42.0)]),
        "too few windows": cand(windows=[(0.0, 42.0)] * 2),
    }
    for name, c in cases.items():
        out = evaluate(HEALTHY, c)
        assert out.verdict is Verdict.FAIL and out.failures, name


def test_too_few_requests_is_inconclusive_not_pass():
    assert evaluate(HEALTHY, cand(requests=50)).verdict is Verdict.INCONCLUSIVE


def test_error_ceiling_is_one_percent_absolute_even_if_healthy_baseline_is_noisy():
    noisy = RunStats(**{**HEALTHY.__dict__, "error_rate": 0.03})
    assert evaluate(noisy, cand(error_rate=0.03)).verdict is Verdict.FAIL
