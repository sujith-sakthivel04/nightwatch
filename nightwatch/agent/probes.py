"""Probe catalogue. A probe is a fixed, parameterised, read-only query run as role nw_probe2 (read-only, 2 s timeout,
SELECT on obs.* only). The model can name a probe and pick whitelisted params; it can never write SQL or choose windows."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from nightwatch.replay import ids
from nightwatch.replay.sqlio import Sql, lit

PROBES: dict[str, dict] = {
    "deploys_between":     {"params": {"kind": {"deploy", "config"}}, "lineage": "obs.deploy"},
    "error_concentration": {"params": {"key": {"code", "release"}},   "lineage": "obs.span"},
    "latency_window":      {"params": {},                              "lineage": "obs.span"},
    "attempt_amplification": {"params": {},                            "lineage": "obs.span"},
}


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat()


def key_for(probe: str, params: dict, start: datetime, end: datetime) -> str:
    return ids.digest(f"{probe}|{sorted(params.items())}|{iso(start)}|{iso(end)}")


def check_params(probe: str, params: dict) -> None:
    spec = PROBES.get(probe)
    if spec is None:
        raise ValueError(f"unknown probe {probe!r}")
    if set(params) != set(spec["params"]):
        raise ValueError(f"probe {probe} takes exactly {sorted(spec['params'])}")
    for k, allowed in spec["params"].items():
        if params[k] not in allowed:
            raise ValueError(f"param {k}={params[k]!r} not allowed for {probe}")


def run_probe(sql: Sql, run: str, probe: str, params: dict, start: datetime, end: datetime) -> dict:
    check_params(probe, params)
    s, e, r = lit(iso(start)), lit(iso(end)), lit(run)
    span_win = f"run={r}::uuid AND start_at >= {s}::timestamptz AND start_at < {e}::timestamptz"
    P = lambda q: sql.run("nw_probe2", q)  # noqa: E731
    if probe == "deploys_between":
        rows = P(f"SELECT at,image,kind FROM obs.deploy WHERE service='shop' AND at >= {s}::timestamptz AND at <= {e}::timestamptz ORDER BY at")
        dep = [{"at": a, "image": i, "kind": k} for a, i, k in rows]
        data = {"deploys": dep, "matching": sum(1 for d in dep if d["kind"] == params["kind"])}
        quality = {"n": len(dep)}
    elif probe == "error_concentration":
        col = "attrs->>'code'" if params["key"] == "code" else "attrs->>'release'"
        rows = P(f"SELECT {col},count(*),count(*) FILTER (WHERE status::int >= 500) FROM obs.span WHERE {span_win} GROUP BY 1 ORDER BY 1")
        data = {"groups": {g or "-": {"n": int(n), "err": int(x)} for g, n, x in rows}}
        quality = {"n": sum(int(n) for _, n, _ in rows)}
    elif probe == "latency_window":
        n, p95 = P(f"SELECT count(*),percentile_disc(0.95) WITHIN GROUP (ORDER BY duration_us) FROM obs.span WHERE {span_win}")[0]
        data, quality = {"n": int(n), "p95_us": int(p95) if p95 else None}, {"n": int(n)}
    else:  # attempt_amplification
        n, r2 = P(f"SELECT count(*),count(*) FILTER (WHERE attempt > 1) FROM obs.span WHERE {span_win}")[0]
        data, quality = {"n": int(n), "retried": int(r2)}, {"n": int(n)}
    return {"data": data, "quality": quality, "lineage": ids.digest(f"{PROBES[probe]['lineage']}:{run if 'span' in PROBES[probe]['lineage'] else 'shop'}"),
            "source": ids.digest(f"{probe}|{sorted(params.items())}")}


def series(sql: Sql, run: str, start: datetime, end: datetime, bucket_s: int) -> list[tuple[float, int, int]]:
    """(seconds since start, requests, 5xx) per bucket, only buckets that saw traffic."""
    rows = sql.run("nw_probe2", f"SELECT floor(extract(epoch from start_at - {lit(iso(start))}::timestamptz)/{bucket_s})::int, count(*), "
                                f"count(*) FILTER (WHERE status::int >= 500) FROM obs.span WHERE run={lit(run)}::uuid AND "
                                f"start_at >= {lit(iso(start))}::timestamptz AND start_at < {lit(iso(end))}::timestamptz GROUP BY 1 ORDER BY 1")
    return [(int(b) * bucket_s, int(n), int(x)) for b, n, x in rows]


def previous_deploy_image(sql: Sql, current_at: datetime) -> str | None:
    rows = sql.run("nw_probe2", f"SELECT image FROM obs.deploy WHERE service='shop' AND kind='deploy' AND at < {lit(iso(current_at))}::timestamptz ORDER BY at DESC LIMIT 1")
    return rows[0][0] if rows else None


def current_deploy(sql: Sql, onset: datetime) -> tuple[datetime, str] | None:
    rows = sql.run("nw_probe2", f"SELECT at,image FROM obs.deploy WHERE service='shop' AND kind='deploy' AND at <= {lit(iso(onset + timedelta(seconds=30)))}::timestamptz ORDER BY at DESC LIMIT 1")
    return (datetime.fromisoformat(rows[0][0].replace(" ", "T")), rows[0][1]) if rows else None
