"""Runs the master-schema SQL suite when a PostgreSQL server install is present; skips otherwise."""
import glob, os, subprocess, sys
import pytest

ROOT = os.path.dirname(os.path.dirname(__file__))
HAVE_PG = sys.platform != "win32" and bool(glob.glob("/usr/lib/postgresql/*/bin/initdb"))


@pytest.mark.skipif(not HAVE_PG, reason="no PostgreSQL server binaries; use `make test-master-sql-docker`")
def test_master_sql_suite():
    r = subprocess.run(["bash", os.path.join(ROOT, "deploy", "run_master_sql_tests.sh")],
                       capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "MASTER SQL TESTS: ALL PASSED" in r.stdout
    assert "SEAL RACE: PASSED" in r.stdout
