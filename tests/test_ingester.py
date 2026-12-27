import asyncio

import httpx
import pytest
from conftest import make_row

from backend import wikimedia
from backend.ingester import Ingester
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
