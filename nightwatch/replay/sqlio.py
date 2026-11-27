"""Tiny SQL boundary. The engine builds literal SQL (quoted by `lit`) and runs it AS a named role.

Production: PgSql (psycopg 3). Tests/sandbox: tests.support.pgcluster.PsqlSql (psql subprocess), same interface.
Rows come back as tuples of str (None for NULL) so both implementations agree.
"""
from __future__ import annotations

import json
from typing import Any, Protocol

import re

_ROLE = re.compile(r"[a-z][a-z0-9_]*")            # role names are interpolated into DSNs: allow only this shape


def check_role(role: str) -> str:
    """Raises ValueError (not assert: must survive `python -O`) unless the role name is a plain lowercase identifier."""
    if not _ROLE.fullmatch(role):
        raise ValueError(f"unsafe role name: {role!r}")
    return role


def lit(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (dict, list)):
        v = json.dumps(v, sort_keys=True, separators=(",", ":"))
    return "'" + str(v).replace("'", "''") + "'"


class Sql(Protocol):
    def run(self, role: str, sql: str) -> list[tuple]: ...


class PgSql:
    """One autocommit connection per role (roles: nw_agent, nw_runner, nw_reader)."""

    def __init__(self, dsn_for_role) -> None:
        import psycopg
        self._pg, self._dsn, self._conns = psycopg, dsn_for_role, {}

    def run(self, role: str, sql: str) -> list[tuple]:
        check_role(role)
        c = self._conns.get(role)
        if c is None or c.closed:
            c = self._conns[role] = self._pg.connect(self._dsn(role), autocommit=True)
        cur = c.execute(sql)            # no params: literals are pre-quoted, so '%' is never interpreted
        if cur.description is None:
            return []
        return [tuple(None if x is None else str(x) for x in row) for row in cur.fetchall()]
