import asyncio
import json
from datetime import timedelta

from urllib.parse import parse_qs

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


def content(lat):
    place = {"latitude": lat, "longitude": 13.4, "globe": "http://www.wikidata.org/entity/Q2"}
    return json.dumps({"labels": [], "claims": {
        name: [{"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {"value": value}}}]
        for name, value in (("P625", place), ("P17", {"id": "Q183"}))}})


def answer(request):
    body = request.content.decode()
    if "prop=revisions" in body:
        # Every even version is in one place and every odd one in another.
        ids = [int(i) for i in parse_qs(body)["revids"][0].split("|")]
        return httpx.Response(200, json={"query": {"pages": [{"revisions": [
            {"revid": i, "slots": {"main": {"content": content(52.5 if i % 2 == 0 else 10)}}}
            for i in ids]}]}})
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


def test_flags_and_countries_are_added(store):
    waiting, patrolled, bot = (
        make_row(rev, complete=False, patrolled=rev == 104, user_kind=kind)
        for rev, kind in ((102, "registered"), (104, "registered"), (106, "bot")))
    asyncio.run(Ingester(store, fake(answer)).add_details([waiting, patrolled, bot]))
    assert (waiting["countries"], waiting["flags"]) == (" Q183 ", " moved ")
    assert waiting["moved_km"] > 4000
    # Patrolled edits get a country, but their versions are not compared.
    assert (patrolled["countries"], patrolled["flags"]) == (" Q183 ", None)
    assert all(r["complete"] for r in (waiting, patrolled, bot))


def test_failed_content_lookups_are_repeated(store):
    def broken(request):
        return httpx.Response(500) if b"revisions" in request.content else answer(request)
    row = make_row(patrolled=False, complete=False)
    asyncio.run(Ingester(store, fake(broken)).add_details([row]))
    assert row["label"] == "Berlin" and not row["complete"]


def test_large_and_deleted_versions():
    def paged(request):
        more = b"rvcontinue" in request.content
        page = {"revisions": [{"revid": 2 if more else 1, "slots": {"main": {"content": "{}"}}}]}
        body = {"query": {"pages": [page], "badrevids": {"3": {"revid": 3, "missing": True}}}}
        return httpx.Response(200, json=body if more else {**body, "continue": {"rvcontinue": "x"}})
    assert asyncio.run(fake(paged).contents([1, 2, 3])) == {1: {}, 2: {}, 3: None}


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


def test_a_stalled_request_does_not_hold_up_edits(store, engine, monkeypatch):
    async def stall(request):
        if "models" in str(request.url):
            await asyncio.sleep(60)
        return answer(request)

    async def run():
        worker = Ingester(store, fake(stall))
        worker.queue.put_nowait(("id", "edit", make_row(2, ts=now(), patrolled=False, complete=False)))
        task = asyncio.create_task(worker.process())
        async with asyncio.timeout(5):
            while store.last_event_id() is None:
                await asyncio.sleep(0.01)
        task.cancel()
    monkeypatch.setattr(ingester, "BATCH_SECONDS", 0.05)
    monkeypatch.setattr(ingester, "DETAILS_SECONDS", 0.5)
    asyncio.run(run())
    with engine.connect() as conn:
        # What did arrive is kept, and the edit stays marked for another try.
        assert conn.execute(select(edits.c.label, edits.c.risk, edits.c.complete)).one() == ("Berlin", None, False)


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
