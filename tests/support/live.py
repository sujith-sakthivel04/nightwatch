"""Seeds the 'live' telemetry the agent investigates. SYNTHETIC: generated with SQL arithmetic so tests are exact and fast.
(The real demo produces the same rows from the running shop via SPANS=1.)"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from nightwatch.replay import ids

LIVE_RUN = "11111111-1111-4111-8111-111111111111"
T0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
NOW = T0 + timedelta(seconds=120)
BREAK = T0 + timedelta(seconds=80)


def seed(cluster, mode: str) -> None:
    assert mode in {"quiet", "v2", "slow", "both"}
    codes = "ARRAY['-','-','-','-','SAVE10','SAVE10','VIP20','VIP20','WELCOME5','WELCOME5']"
    brk = int((BREAK - T0).total_seconds() * 10)
    if mode in ("quiet",):
        status, dur = "'200'", "20000 + (i%7)*1000"
    elif mode in ("v2", "both"):
        status = f"CASE WHEN i >= {brk} AND code IN ('VIP20','WELCOME5') THEN '500' ELSE '200' END"
        dur = "20000 + (i%7)*1000"
    else:  # slow: uniform failures and 6x latency, no deploy
        status = f"CASE WHEN i >= {brk} AND (i/10)%3 = 0 THEN '500' ELSE '200' END"
        dur = f"CASE WHEN i >= {brk} THEN 120000 + (i%7)*1000 ELSE 20000 + (i%7)*1000 END"
    cluster.sql(f"""
      INSERT INTO obs.span(run,trace,span,parent,service,peer,route,start_at,duration_us,status,attempt,attrs)
      SELECT '{LIVE_RUN}','t'||i,'s'||i,NULL,'shop',NULL,'/checkout',
             '{T0.isoformat()}'::timestamptz + i * interval '100 milliseconds', {dur}, {status}, 1,
             jsonb_build_object('code', code, 'release', CASE WHEN i >= {brk} AND '{mode}' IN ('v2','both') THEN 'v2' ELSE 'v1r' END)
        FROM (SELECT i, ({codes})[1+(i%10)] AS code FROM generate_series(0,1199) i) g""")
    img = ids.release_image
    cfg = ids.CONFIG
    dep = lambda at, name, kind="deploy": cluster.sql(f"SELECT obs.record_deploy('shop','{at.isoformat()}'::timestamptz,'{img(name)}','{cfg}','{kind}')")
    dep(T0 - timedelta(hours=2), "healthy")
    dep(T0 - timedelta(hours=1), "v1r")
    if mode in ("v2", "both"):
        dep(BREAK - timedelta(seconds=1), "v2")
    if mode == "both":
        cluster.sql(f"SELECT obs.record_deploy('shop','{(BREAK - timedelta(seconds=2)).isoformat()}'::timestamptz,'{img('v2')}','{ids.digest('config:changed')}','config')")


def reset(cluster) -> None:
    """Between scenarios: clear live data and any non-terminal incident (superuser, test-only)."""
    cluster.sql("ALTER TABLE obs.span DISABLE TRIGGER USER; ALTER TABLE obs.deploy DISABLE TRIGGER USER; "
                f"DELETE FROM obs.span WHERE run='{LIVE_RUN}'; DELETE FROM obs.deploy; "
                "ALTER TABLE obs.span ENABLE TRIGGER USER; ALTER TABLE obs.deploy ENABLE TRIGGER USER; "
                "UPDATE ctl.incident SET phase='ABORTED', owner=NULL, lease_until=NULL WHERE phase IN "
                "('DETECTED','LOCALIZED','INVESTIGATING','REPLAY_PENDING','REPLAYING','ASSESSING')")
