"""Persistence boundary for the shop. All writes go through shop.* SECURITY DEFINER functions (db/migrations/020, 021).

The service connects as role nw_shop, which cannot read or write tables directly.
"""
from __future__ import annotations

import json
import queue
from dataclasses import dataclass
from typing import Protocol


class Conflict(Exception):        # SQLSTATE NW409: request_id reused with a changed payload
    pass


class Sealed(Exception):          # SQLSTATE NW423: the run is sealed; late writes are refused
    pass


@dataclass(frozen=True)
class Checkout:
    state: str
    amount: int | None
    order_amount: int | None
    charge_amount: int | None
    order_id: str | None


class Store(Protocol):
    def begin(self, run: str, req: str, basket: list[dict], amount: int) -> str: ...
    def commit(self, run: str, req: str, order_amount: int, charge_amount: int) -> None: ...
    def reject(self, run: str, req: str) -> None: ...
    def get(self, run: str, req: str) -> Checkout | None: ...
    def spans(self, run: str, items: list[dict]) -> None: ...


def map_sqlstate(code: str | None, msg: str) -> Exception | None:
    if code == "NW409":
        return Conflict(msg)
    if code == "NW423":
        return Sealed(msg)
    return None


class PgStore:
    """psycopg 3, autocontext per call, tiny connection pool. One statement == one transaction."""

    def __init__(self, dsn: str, size: int = 4) -> None:
        import psycopg                                    # imported lazily so unit tests need no driver
        self._pg, self._dsn = psycopg, dsn
        self._pool: queue.LifoQueue = queue.LifoQueue()
        for _ in range(size):
            self._pool.put(None)

    def _run(self, sql: str, params: tuple):
        conn = self._pool.get()
        try:
            if conn is None or conn.closed:
                conn = self._pg.connect(self._dsn, autocommit=True)
            try:
                return conn.execute(sql, params).fetchall()
            except self._pg.errors.Error as e:
                mapped = map_sqlstate(getattr(e, "sqlstate", None), str(e))
                if mapped:
                    raise mapped from None
                try:
                    conn.close()
                finally:
                    conn = None
                raise
        finally:
            self._pool.put(conn)

    def begin(self, run, req, basket, amount):
        return self._run("SELECT shop.begin_checkout(%s::uuid,%s::uuid,%s::jsonb,%s::bigint,'INR')",
                         (run, req, json.dumps(basket, sort_keys=True), amount))[0][0]

    def commit(self, run, req, order_amount, charge_amount):
        self._run("SELECT shop.commit_checkout(%s::uuid,%s::uuid,%s::bigint,%s::bigint)", (run, req, order_amount, charge_amount))

    def reject(self, run, req):
        self._run("SELECT shop.reject_checkout(%s::uuid,%s::uuid)", (run, req))

    def get(self, run, req):
        rows = self._run("SELECT state,amount,order_amount,charge_amount,order_id::text FROM shop.get_checkout(%s::uuid,%s::uuid)", (run, req))
        return Checkout(*rows[0]) if rows else None

    def spans(self, run, items):
        self._run("SELECT obs.record_spans(%s::uuid,%s::jsonb)", (run, json.dumps(items, separators=(",", ":"))))
