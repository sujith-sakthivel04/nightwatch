"""Runs db/tests/invariants.sql against a throwaway PostgreSQL cluster (skips if no server binaries)."""

import glob
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not glob.glob("/usr/lib/postgresql/*/bin/initdb") or not shutil.which("bash"),
                    reason="PostgreSQL server binaries not installed")
def test_sql_invariants_pass_on_real_postgres():
    r = subprocess.run(["bash", str(ROOT / "deploy/run_sql_tests.sh")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "SQL INVARIANTS: ALL PASSED" in r.stdout and "PRIVILEGES: ALL PASSED" in r.stdout and "PROBE ROLE SETTINGS: ALL PASSED" in r.stdout
