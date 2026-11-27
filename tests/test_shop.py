"""ShopLite checkout against a REAL PostgreSQL running the master schema, over real HTTP."""
import ast
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch import oracle                                   # noqa: E402
from shoplite import catalog                                    # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlStore  # noqa: E402

# ---------------------------------------------------------------- pure (no database)

def rand_basket(rng):
    items = [(rng.choice(sorted(catalog.PRICES_PAISE)), rng.randint(1, 5)) for _ in range(rng.randint(1, 4))]
    return items, rng.choice([None, "SAVE10", "VIP20", "WELCOME5"])


def test_oracle_matches_healthy_release_on_10k_random_baskets():
    rng = random.Random(7)
    for _ in range(10_000):
        items, code = rand_basket(rng)
        verdict, total = oracle.expected(items, code)
        assert verdict == "ACCEPT"
        assert catalog.order_total(catalog.RELEASES["healthy"], items, code) == total
        assert catalog.charge_amount(catalog.RELEASES["v2fix"], items, code) == total


def test_rollback_release_charges_wrong_on_a_real_fraction_of_discounted_baskets():
    rng = random.Random(11)
    wrong = disc = 0
    for _ in range(5_000):
        items, code = rand_basket(rng)
        if code is None:
            continue
        disc += 1
        _, total = oracle.expected(items, code)
        assert catalog.order_total(catalog.RELEASES["v1r"], items, code) == total      # the order looks right
        wrong += catalog.charge_amount(catalog.RELEASES["v1r"], items, code) != total  # the charge does not
    assert 0.05 < wrong / disc < 0.9, wrong / disc          # subtle but frequent enough to be measured


def test_v2_defect_is_a_crash_on_dropped_codes_only():
    v2 = catalog.RELEASES["v2"]
    assert catalog.order_total(v2, [("tee", 1)], "SAVE10") == oracle.expected([("tee", 1)], "SAVE10")[1]
    for code in ("VIP20", "WELCOME5"):
        with pytest.raises(KeyError):
            catalog.order_total(v2, [("tee", 1)], code)


def test_oracle_rejects_what_the_business_rejects():
    assert oracle.expected([("nope", 1)], None)[0] == "REJECT"
    assert oracle.expected([("tee", 0)], None)[0] == "REJECT"
    assert oracle.expected([("tee", 1)], "BOGUS")[0] == "REJECT"
    assert oracle.expected([], None)[0] == "REJECT"


def test_release_code_never_imports_the_oracle():
    for p in (ROOT / "services" / "shoplite" / "shoplite").rglob("*.py"):
        for node in ast.walk(ast.parse(p.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any("oracle" in n or n.startswith("nightwatch") for n in names), f"{p} imports {names}"


# ---------------------------------------------------------------- real Postgres + real HTTP
pytestmark_db = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")


@pytest.fixture(scope="module")
def cluster():
    c = Cluster().start()
    yield c
    c.stop()


class Server:
    def __init__(self, cluster, release, run):
        import uvicorn
        from shoplite.shop import create_shop_app
        self.run = run
        app = create_shop_app({"RELEASE": release, "RUN_ID": run}, PsqlStore(cluster))
        self.port = 18000 + random.randint(0, 900)
        self.srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error"))
        self.t = threading.Thread(target=self.srv.run, daemon=True)
        self.t.start()
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/healthz", timeout=0.5)
                return
            except Exception:
                time.sleep(0.05)
        raise RuntimeError("server did not start")

    def post(self, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/checkout", data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def close(self):
        self.srv.should_exit = True
        self.t.join(5)


def open_run(cluster):
    run = str(uuid.uuid4())
    cluster.sql(f"SELECT shop.open_run('{run}')", user="nw_runner")
    return run


@pytestmark_db
def test_checkout_accepts_persists_and_replays_idempotently(cluster):
    run = open_run(cluster); s = Server(cluster, "healthy", run)
    try:
        rid = str(uuid.uuid4())
        body = {"request_id": rid, "items": [{"sku": "tee", "qty": 2}], "discount_code": "VIP20"}
        st, r1 = s.post(body)
        assert st == 200 and r1["total_paise"] == r1["charged_paise"] == oracle.expected([("tee", 2)], "VIP20")[1]
        st, r2 = s.post(body)                                   # replay: same answer, no second charge
        assert st == 200 and r2["order_id"] == r1["order_id"]
        assert cluster.sql(f"SELECT count(*) FROM shop.charge WHERE run='{run}'") == [("1",)]
        st, _ = s.post({**body, "items": [{"sku": "tee", "qty": 3}]})   # same key, changed basket
        assert st == 409
        assert cluster.sql(f"SELECT count(*) FROM shop.charge WHERE run='{run}'") == [("1",)]
    finally:
        s.close()


@pytestmark_db
def test_rejections_and_validation(cluster):
    run = open_run(cluster); s = Server(cluster, "healthy", run)
    try:
        for items, code in ([{"sku": "nope", "qty": 1}], None), ([{"sku": "tee", "qty": 100}], None), ([{"sku": "tee", "qty": 1}], "BOGUS"):
            st, _ = s.post({"request_id": str(uuid.uuid4()), "items": items, **({"discount_code": code} if code else {})})
            assert st == 422
        assert cluster.sql(f"SELECT count(*) FROM shop.charge WHERE run='{run}'") == [("0",)]
        assert s.post({"request_id": "not-a-uuid", "items": [{"sku": "tee", "qty": 1}]})[0] == 400
        assert s.post({"request_id": str(uuid.uuid4()), "items": [], "extra": 1})[0] == 400
    finally:
        s.close()


@pytestmark_db
def test_v2_incident_returns_500_for_dropped_codes_and_writes_nothing(cluster):
    run = open_run(cluster); s = Server(cluster, "v2", run)
    try:
        assert s.post({"request_id": str(uuid.uuid4()), "items": [{"sku": "tee", "qty": 1}], "discount_code": "WELCOME5"})[0] == 500
        assert s.post({"request_id": str(uuid.uuid4()), "items": [{"sku": "tee", "qty": 1}], "discount_code": "SAVE10"})[0] == 200
        assert cluster.sql(f"SELECT count(*) FROM shop.intent WHERE run='{run}'") == [("1",)]
    finally:
        s.close()


@pytestmark_db
def test_green_http_wrong_charge_is_visible_only_in_the_books(cluster):
    """The headline: v1r answers 200 every time, yet some baskets are charged a different amount than the oracle says."""
    run = open_run(cluster); s = Server(cluster, "v1r", run)
    rng = random.Random(3); offers = {}
    try:
        for _ in range(25):
            items, code = rand_basket(rng)
            if code is None:
                continue
            rid = str(uuid.uuid4()); offers[rid] = oracle.expected(items, code)[1]
            st, _ = s.post({"request_id": rid, "items": [{"sku": k, "qty": q} for k, q in items], "discount_code": code})
            assert st == 200                                   # HTTP never goes red
        charged = {r: int(a) for r, a in cluster.sql(f"SELECT req,amount FROM shop.charge WHERE run='{run}'")}
        wrong = [r for r in offers if charged[r] != offers[r]]
        assert wrong, "the rollback release must mischarge at least one basket in this sample"
        ordered = {r: int(a) for r, a in cluster.sql(f"SELECT req,amount FROM shop.shop_order WHERE run='{run}'")}
        assert all(ordered[r] == offers[r] for r in offers)    # orders look right; only the charge is off
    finally:
        s.close()


@pytestmark_db
def test_sealed_run_refuses_late_checkout_with_503_and_no_row(cluster):
    run = open_run(cluster); s = Server(cluster, "healthy", run)
    try:
        assert s.post({"request_id": str(uuid.uuid4()), "items": [{"sku": "pen", "qty": 1}]})[0] == 200
        cluster.sql(f"SELECT shop.seal_run('{run}')", user="nw_runner")
        late = str(uuid.uuid4())
        assert s.post({"request_id": late, "items": [{"sku": "pen", "qty": 1}]})[0] == 503
        assert cluster.sql(f"SELECT count(*) FROM shop.intent WHERE run='{run}' AND req='{late}'") == [("0",)]
    finally:
        s.close()
