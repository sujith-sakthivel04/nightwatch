import asyncio

from nightwatch.replay import driver, workload


def test_p95_nearest_rank_boundaries_at_600():
    fast, dead = 10, 2_000_000
    assert driver.p95_nearest_rank(list(range(1, 101))) == 95
    assert driver.p95_nearest_rank([fast] * 576 + [dead] * 24) == fast      # 4.0% timeouts: rank 570 still fast
    assert driver.p95_nearest_rank([fast] * 570 + [dead] * 30) == fast      # 5.0% timeouts: boundary, rank 570 still fast
    assert driver.p95_nearest_rank([fast] * 569 + [dead] * 31) == dead      # 5.17%: p95 is the deadline
    assert driver.p95_nearest_rank([]) is None


def test_timeouts_are_failures_charged_the_deadline_and_stay_counted():
    async def scenario():
        async def handle(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            body = await reader.read(0)
            if not hasattr(handle, "n"):
                handle.n = 0
            handle.n += 1
            if handle.n % 2 == 0:
                await asyncio.sleep(5)                       # never answers within the deadline
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
            await writer.drain()
            writer.close()
        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        offers = workload.make_offers(workload.Protocol(seed=1, warm=0, measure=10, challenge=0, rate=50, deadline_s=0.4))
        res = await driver.drive("127.0.0.1", port, offers, 50, 0.4)
        srv.close()
        return offers, res
    offers, res = asyncio.run(scenario())
    assert len(res) == 10                                           # nothing silently dropped
    to = [a for a in res if a.timeout]
    assert len(to) == 5 and all(a.elapsed_us == 400_000 and a.outcome == "UNKNOWN" and a.http is None for a in to)
    assert all(driver.is_failure("ACCEPT", a) for a in to)
    assert driver.p95_nearest_rank([a.elapsed_us for a in res]) == 400_000


def test_workload_is_frozen_identical_and_oracle_labelled():
    p = workload.Protocol(seed=5, warm=3, measure=20)
    a, b = workload.make_offers(p), workload.make_offers(p)
    assert workload.workload_digest(a) == workload.workload_digest(b)
    assert workload.workload_digest(a) != workload.workload_digest(workload.make_offers(workload.Protocol(seed=6, warm=3, measure=20)))
    assert len({o.req for o in a}) == len(a)
    assert {o.expected for o in workload.make_offers(workload.Protocol(seed=5, warm=0, measure=300))} == {"ACCEPT", "REJECT"}
    assert [o.phase for o in a].count("WARM") == 3


def test_challenge_set_is_candidate_independent_and_catches_rounding_defects():
    import sys; sys.path.insert(0, "services/shoplite")
    from shoplite import catalog
    offs = workload.make_offers(workload.Protocol(seed=1101, warm=0, measure=0, challenge=60))
    assert {o.phase for o in offs} == {"CHALLENGE"} and len(offs) == 60
    bad = [o for o in offs if catalog.charge_amount(catalog.RELEASES["v1r"], list(o.items), o.code) != o.amount]
    ok = [o for o in offs if catalog.charge_amount(catalog.RELEASES["v2fix"], list(o.items), o.code) != o.amount]
    assert len(bad) >= 5 and not ok
