"""Throwaway PostgreSQL cluster + a driver-free test Store that talks to it through psql (no pip needed)."""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BIN = (sorted(glob.glob("/usr/lib/postgresql/*/bin")) or [None])[-1]
AVAILABLE = BIN is not None and shutil.which("runuser") is not None and os.name != "nt"
MIGRATIONS = ["010_master_ctl.sql", "020_master_procedures.sql", "021_shop_read.sql", "022_replay.sql", "023_agent.sql", "024_more_releases.sql", "025_executor.sql", "026_study_releases.sql", "027_h3_release.sql"]


def _lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, int):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


class Cluster:
    def __init__(self, port: int = 54331) -> None:
        self.port = port
        self.dir = Path(tempfile.mkdtemp(prefix="nwpg_"))
        os.chmod(self.dir, 0o777)

    def _pg(self, *args: str, **kw):
        return subprocess.run(["runuser", "-u", "postgres", "--", *args], capture_output=True, text=True, **kw)

    def start(self) -> "Cluster":
        d = self.dir / "data"
        assert self._pg(f"{BIN}/initdb", "-D", str(d), "-A", "trust", "-U", "postgres").returncode == 0
        r = self._pg(f"{BIN}/pg_ctl", "-D", str(d), "-o", f"-p {self.port} -k {self.dir} -c listen_addresses=''",
                     "-l", str(self.dir / "log"), "-w", "start")
        assert r.returncode == 0, r.stderr
        self.sql("CREATE DATABASE nw", db="postgres")
        for m in MIGRATIONS:
            self.run_file(ROOT / "db" / "migrations" / m)
        self.sql("ALTER ROLE nw_shop LOGIN; ALTER ROLE nw_runner LOGIN; ALTER ROLE nw_agent LOGIN; ALTER ROLE nw_reader LOGIN; ALTER ROLE nw_probe2 LOGIN; ALTER ROLE nw_operator LOGIN; ALTER ROLE nw_executor LOGIN")
        return self

    def stop(self) -> None:
        self._pg(f"{BIN}/pg_ctl", "-D", str(self.dir / "data"), "-m", "immediate", "stop")
        shutil.rmtree(self.dir, ignore_errors=True)

    def _psql(self, user: str, db: str, *extra: str):
        return ["psql", "-h", str(self.dir), "-p", str(self.port), "-U", user, "-d", db, "-v", "ON_ERROR_STOP=1", "-X", *extra]

    def run_file(self, path: Path) -> None:
        r = subprocess.run(self._psql("postgres", "nw", "-q", "-f", str(path)), capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    def sql(self, q: str, user: str = "postgres", db: str = "nw"):
        r = subprocess.run(self._psql(user, db, "-At", "-F", "|", "-q", "-c", q), capture_output=True, text=True)
        if r.returncode != 0:
            raise SqlError(r.stderr)
        return [tuple(line.split("|")) for line in r.stdout.splitlines() if line]


class SqlError(Exception):
    def __init__(self, stderr: str) -> None:
        super().__init__(stderr)
        self.stderr = stderr


class PsqlStore:
    """Implements shoplite.store.Store through psql as role nw_shop. Test-only; production uses PgStore."""

    def __init__(self, cluster: Cluster) -> None:
        self.c = cluster

    def _call(self, q: str):
        from shoplite.store import Conflict, Sealed
        try:
            return self.c.sql(q, user="nw_shop")
        except SqlError as e:
            if "request_id reused" in e.stderr:
                raise Conflict(e.stderr) from None
            if "run is sealed" in e.stderr:
                raise Sealed(e.stderr) from None
            raise

    def begin(self, run, req, basket, amount):
        return self._call(f"SELECT shop.begin_checkout({_lit(run)}::uuid,{_lit(req)}::uuid,{_lit(json.dumps(basket, sort_keys=True))}::jsonb,{amount},'INR')")[0][0]

    def commit(self, run, req, order_amount, charge_amount):
        self._call(f"SELECT shop.commit_checkout({_lit(run)}::uuid,{_lit(req)}::uuid,{order_amount},{charge_amount})")

    def reject(self, run, req):
        self._call(f"SELECT shop.reject_checkout({_lit(run)}::uuid,{_lit(req)}::uuid)")

    def spans(self, run, items):
        self._call(f"SELECT obs.record_spans({_lit(run)}::uuid,{_lit(json.dumps(items, separators=(',', ':')))}::jsonb)")

    def get(self, run, req):
        from shoplite.store import Checkout
        rows = self._call(f"SELECT state,amount,order_amount,charge_amount,order_id FROM shop.get_checkout({_lit(run)}::uuid,{_lit(req)}::uuid)")
        if not rows:
            return None
        s, a, o, c, oid = rows[0]
        n = lambda x: int(x) if x != "" else None
        return Checkout(s, n(a), n(o), n(c), oid or None)


class PsqlSql:
    """nightwatch.replay.sqlio.Sql through psql (statement text on stdin, so size is unlimited). Test-only."""

    def __init__(self, cluster: Cluster) -> None:
        self.c = cluster

    def run(self, role: str, sql: str):
        from nightwatch.replay.sqlio import check_role
        check_role(role)                                     # same guard as the real PgSql, so a bad role name fails here too
        r = subprocess.run(self.c._psql(role, "nw", "-At", "-F", "|", "-q", "-f", "-"), input=sql, capture_output=True, text=True)
        if r.returncode != 0:
            raise SqlError(r.stderr)
        return [tuple(None if x == "" else x for x in line.split("|")) for line in r.stdout.splitlines() if line]
