"""Where an arm's release runs. One fresh instance per arm; nothing shared between arms except the database cluster
(isolated by run id and by the run guard)."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable, Protocol

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(port: int) -> None:
    for _ in range(200):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=0.5)
            return
        except Exception:
            time.sleep(0.05)
    raise RuntimeError("target did not become healthy")


def scrape(port: int) -> str:
    return urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=2).read().decode()


class Target(Protocol):
    def start(self, release: str, run: str) -> int: ...      # returns port on 127.0.0.1
    def stop(self) -> None: ...


class ThreadTarget:
    """In-process uvicorn. `store_factory()` -> shoplite Store. Used by tests and quick local runs."""

    def __init__(self, store_factory: Callable[[], object], payment_latency_ms: int = 0, extra_env: dict | None = None) -> None:
        self.store_factory, self.lat, self.extra_env = store_factory, payment_latency_ms, dict(extra_env or {})
        self._srv = self._t = None

    def start(self, release: str, run: str) -> int:
        import uvicorn
        sys.path.insert(0, str(ROOT / "services" / "shoplite"))
        from shoplite.shop import create_shop_app
        port = _free_port()
        app = create_shop_app({"RELEASE": release, "RUN_ID": run, "PAYMENT_LATENCY_MS": str(self.lat), **self.extra_env}, self.store_factory())
        self._srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        self._t = threading.Thread(target=self._srv.run, daemon=True)
        self._t.start()
        _wait(port)
        return port

    def stop(self) -> None:
        if self._srv:
            self._srv.should_exit = True
            self._t.join(5)


class ProcessTarget:
    """Separate OS process per arm (uses PgStore => needs psycopg and DATABASE_URL for role nw_shop)."""

    def __init__(self, database_url: str, payment_latency_ms: int = 0) -> None:
        self.url, self.lat, self._p = database_url, payment_latency_ms, None

    def start(self, release: str, run: str) -> int:
        port = _free_port()
        env = {**os.environ, "RELEASE": release, "RUN_ID": run, "DATABASE_URL": self.url,
               "PAYMENT_LATENCY_MS": str(self.lat), "PYTHONPATH": str(ROOT / "services" / "shoplite")}
        self._p = subprocess.Popen([sys.executable, "-m", "uvicorn", "shoplite.shop:create_app", "--factory",
                                    "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _wait(port)
        return port

    def stop(self) -> None:
        if self._p:
            self._p.terminate()
            self._p.wait(10)
