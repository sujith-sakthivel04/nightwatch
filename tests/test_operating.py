"""The operating-characteristics study: its releases behave as labelled and its statistics are right. No database needed."""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from incidentbench import operating_main as op        # noqa: E402
from nightwatch.agent.loop import IMAGE_NAME           # noqa: E402
from nightwatch.replay import ids                      # noqa: E402
from shoplite import catalog                           # noqa: E402


def test_study_releases_are_fixed_for_the_dropped_codes_defect_and_registered():
    for name, _ in op.VARIANTS:
        rel = catalog.RELEASES[name]
        assert rel.table == "full" and rel.rounding == "total", name          # no wrong charge, no dropped codes: only the labelled extra defect
        assert IMAGE_NAME[ids.release_image(name)] == name


def test_flaky_per_mille_hits_the_labelled_rate_and_is_deterministic():
    for name, pm in (("v5p5", 5), ("v5p10", 10), ("v5p30", 30), ("v5p60", 60), ("v5p100", 100)):
        rel = catalog.RELEASES[name]
        assert rel.flaky_pm == pm and rel.flaky_pct == 0
        hit = sum(int(hashlib.sha256(f"req-{i}".encode()).hexdigest()[8:16], 16) % 1000 < pm for i in range(20000))
        assert abs(hit / 20000 - pm / 1000) < 0.006, (name, hit / 20000)


def test_existing_releases_are_unchanged():
    assert catalog.RELEASES["v4"].flaky_pct == 30 and catalog.RELEASES["v4"].flaky_pm == 0 and catalog.RELEASES["v4"].delay_ms == 0
    assert catalog.RELEASES["v2fix"].flaky_pm == 0 and catalog.RELEASES["v2fix"].delay_ms == 0


def test_wilson_interval_and_summary_table():
    lo, hi = op.wilson(0, 10)
    assert lo == 0.0 and 0.25 < hi < 0.32
    lo, hi = op.wilson(10, 10)
    assert hi == 1.0 and 0.68 < lo < 0.75
    rows = [{"variant": "v2fix", "seed": s, "decision": "VERIFIED_REPLAY", "reason": "ALL_CHECKS_PASSED", "failed_rules": [], "f_failed": 0, "f_p95_us": 100, "healthy_p95_us": 100}
            for s in range(4)] + [{"variant": "v5p30", "seed": s, "decision": "REFUSED", "reason": "RECOVERY_THRESHOLD", "failed_rules": ["f_failure_ceiling"],
                                   "f_failed": 18, "f_p95_us": 120, "healthy_p95_us": 100} for s in range(4)]
    s = op.summarize(rows)
    assert [(x["variant"], x["accepted"], x["refused"]) for x in s] == [("v2fix", 4, 0), ("v5p30", 0, 4)]
    assert s[1]["reasons"] == {"RECOVERY_THRESHOLD:f_failure_ceiling": 4}
    t = op.table(s, 600)
    assert "| v5p30 |" in t and "0% (" in t
