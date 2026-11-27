import random

from nightwatch.cusum import (CusumConfig, Status, detect, rank_candidates, robust_baseline, simultaneous)


def series(seed, n, mu, sd):
    r = random.Random(seed)
    return [max(0.0, r.gauss(mu, sd)) for _ in range(n)]


def window(values, t0=1000.0, step=5.0):
    return [(t0 + i * step, v) for i, v in enumerate(values)]


def test_detects_step_change_and_estimates_onset_within_two_samples():
    base = series(1, 60, 0.0, 0.003)
    w = series(2, 40, 0.0, 0.003)
    for i in range(20, 40):
        w[i] += 0.20                                      # error rate jumps to ~20% at index 20
    res = detect(base, window(w), "error_rate")
    assert res.status is Status.ONSET
    onset_idx = (res.onset_t - 1000.0) / 5.0
    assert 18 <= onset_idx <= 22 and res.alarm_t >= res.onset_t


def test_no_false_alarm_on_stationary_noise_across_many_seeds():
    false = 0
    for seed in range(200):
        base = series(seed, 60, 100.0, 5.0)
        w = series(10_000 + seed, 60, 100.0, 5.0)
        if detect(base, window(w), "p95_ms").status is Status.ONSET:
            false += 1
    assert false <= 4                                    # <=2% on pure noise at k=0.5, h=5


def test_flat_zero_baseline_does_not_alarm_on_a_single_blip():
    base = [0.0] * 60
    w = [0.0] * 10 + [0.015] + [0.0] * 10                # one 1.5% blip: floor keeps sigma sane
    assert detect(base, window(w), "error_rate").status is Status.NO_CHANGE


def test_insufficient_baseline_is_reported_not_guessed():
    assert detect([0.0] * 29, window([1.0] * 20), "error_rate").status is Status.INSUFFICIENT_BASELINE
    assert detect([float("nan")] * 60, window([1.0] * 20), "error_rate").status is Status.INSUFFICIENT_BASELINE


def test_nan_samples_are_skipped():
    base = series(3, 60, 100.0, 5.0)
    w = series(4, 40, 100.0, 5.0)
    for i in range(20, 40):
        w[i] += 60
    w[22] = float("nan")
    assert detect(base, window(w), "p95_ms").status is Status.ONSET


def test_downward_direction_for_throughput_collapse():
    base = series(5, 60, 50.0, 2.0)
    w = series(6, 40, 50.0, 2.0)
    for i in range(15, 40):
        w[i] = 5.0
    assert detect(base, window(w), "rps", direction="down").status is Status.ONSET


def test_robust_baseline_ignores_outliers():
    mu, sigma = robust_baseline([10.0] * 50 + [1000.0] * 3, abs_floor=1.0)
    assert mu == 10.0 and sigma >= 1.0


def test_simultaneity_window_is_two_sample_intervals():
    assert simultaneous(100.0, 110.0) and not simultaneous(100.0, 110.1)


def test_ranking_is_deterministic_and_flags_ambiguity():
    r = rank_candidates({"orders": 0.80, "payments": 0.78, "gateway": 0.2}, {"orders": 50.0, "payments": 40.0})
    assert r.order[:2] == ("orders", "payments") and r.ambiguous                  # gap 0.02 < 0.10
    clear = rank_candidates({"orders": 0.9, "payments": 0.3}, {})
    assert not clear.ambiguous
    tie = rank_candidates({"b": 0.5, "a": 0.5}, {"a": 20.0, "b": 10.0})
    assert tie.order == ("b", "a")                                                 # earlier onset wins ties
    assert rank_candidates({"b": 0.5, "a": 0.5}, {}).order == ("a", "b")           # then name
    assert rank_candidates({}, {}).ambiguous
