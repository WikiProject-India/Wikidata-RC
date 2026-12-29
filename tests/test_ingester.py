import asyncio
from datetime import timedelta

import httpx
import pytest
from conftest import make_row
from sqlalchemy import select

from backend import ingester, wikimedia
from backend.db import edits, hourly
from backend.ingester import Ingester
from backend.store import now
from backend.wikimedia import Wikimedia


def fake(handler):
    return Wikimedia(httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def answer(request):
    body = request.content.decode()
    if "models" in str(request.url):
        return httpx.Response(200, json={"output": {"probabilities": {"true": 0.7}}})
    if "list=users" in body:
        return httpx.Response(200, json={"query": {"users": [
            {"name": "Alice", "editcount": 3, "registration": "2024-12-14T07:27:28Z"}]}})
    return httpx.Response(200, json={"query": {"pages": [{
        "title": "Q1", "entityterms": {"label": ["Berlin"]},
        "coordinates": [{"lat": 52.5, "lon": 13.4, "globe": "earth"}]}]}})


def test_details_are_added(store):
    row = make_row(patrolled=False, complete=False)
    asyncio.run(Ingester(store, fake(answer)).add_details([row]))
    assert (row["label"], row["lat"], row["risk"], row["user_kind"]) == ("Berlin", 52.5, 0.7, "new")
    assert row["complete"]


def test_failed_lookups_leave_the_edit_incomplete(store):
    row = make_row(patrolled=False, complete=False)
    asyncio.run(Ingester(store, fake(lambda _: httpx.Response(500))).add_details([row]))
    assert not row["complete"]


def test_items_on_other_planets_are_not_mapped():
    wm = fake(lambda _: httpx.Response(200, json={"query": {"pages": [
        {"title": "Q1", "coordinates": [{"lat": 1, "lon": 2, "globe": "mars"}]}]}}))
    assert asyncio.run(wm.items(["Q1"]))["Q1"]["lat"] is None


def test_rate_limits_are_respected(monkeypatch):
    waits, replies = [], [httpx.Response(429, headers={"retry-after": "7"}), None]

    async def sleep(seconds):
        waits.append(seconds)
    monkeypatch.setattr(wikimedia.asyncio, "sleep", sleep)
    wm = fake(lambda request: replies.pop(0) or answer(request))
    assert "Q1" in asyncio.run(wm.items(["Q1"]))
    assert waits == [7]


@pytest.mark.parametrize("status, known", [(400, True), (500, False)])
def test_only_unscorable_edits_are_given_up_on(status, known):
    risks = asyncio.run(fake(lambda _: httpx.Response(status)).risks([5]))
    assert (5 in risks) is known


@pytest.mark.parametrize("age, looked_up", [(timedelta(seconds=5), True), (timedelta(hours=3), False)])
def test_old_edits_are_saved_without_waiting_for_details(store, engine, age, looked_up):
    async def run():
        worker = Ingester(store, fake(answer))
        worker.queue.put_nowait(("id", "edit", make_row(1, ts=now() - age, complete=False)))
        task = asyncio.create_task(worker.process())
        while store.last_event_id() is None:
            await asyncio.sleep(0.01)
        task.cancel()
    ingester.BATCH_SECONDS, before = 0.05, ingester.BATCH_SECONDS
    try:
        asyncio.run(run())
    finally:
        ingester.BATCH_SECONDS = before
    with engine.connect() as conn:
        label, complete = conn.execute(select(edits.c.label, edits.c.complete)).one()
    assert (label == "Berlin", complete) == (looked_up, looked_up)


def test_details_are_filled_in_later(store, engine):
    store.save([make_row(1, ts=now() - timedelta(hours=3), complete=False)], [], None)
    asyncio.run(Ingester(store, fake(answer)).repair_once())
    with engine.connect() as conn:
        assert conn.execute(select(edits.c.label, edits.c.complete)).one() == ("Berlin", True)
        assert conn.execute(select(hourly.c.with_location)).scalar() == 1


def test_unpatrolled_then_newest_are_filled_in_first(store):
    ages = {1: 5, 2: 4, 3: 3, 4: 2}
    store.save([make_row(n, ts=now() - timedelta(hours=h), patrolled=n != 1, complete=False)
                for n, h in ages.items()], [], None)
    assert [r["rev_id"] for r in store.incomplete(3)] == [1, 4, 3]


def test_repeated_failures_are_given_up_on(store, monkeypatch):
    monkeypatch.setattr(ingester, "REPAIR_ATTEMPTS", 2)
    store.save([make_row(1, ts=now() - timedelta(hours=1), complete=False)], [], None)
    worker = Ingester(store, fake(lambda _: httpx.Response(500)))
    asyncio.run(worker.repair_once())
    assert len(store.incomplete(5)) == 1
    asyncio.run(worker.repair_once())
    assert store.incomplete(5) == []
