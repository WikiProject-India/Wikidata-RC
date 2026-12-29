import itertools

import pytest
from conftest import make_row
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.db import edits
from backend.filters import Filters
from backend.web import create_app


@pytest.fixture
def client(engine):
    return TestClient(create_app(engine))


def test_newest_first_with_paging(store, client):
    store.save([make_row(n) for n in range(1, 6)], [], None)
    first = client.get("/api/edits?limit=2").json()["edits"]
    assert [e["rev_id"] for e in first] == [5, 4]
    assert first[0]["ts"].endswith("Z")
    assert [e["rev_id"] for e in client.get("/api/edits?limit=2&before=4").json()["edits"]] == [3, 2]


def test_bad_input_is_rejected(client):
    assert client.get("/api/edits?item=Q1'--").status_code == 422
    assert client.get("/api/edits?limit=9999").status_code == 422
    assert client.get("/api/edits/1").status_code == 404


def test_status_and_headers(client):
    response = client.get("/api/status")
    assert response.json()["seconds_behind"] is None
    assert "script-src 'self'" in response.headers["content-security-policy"]


def test_live_filter_agrees_with_database_filter(store, engine):
    options = itertools.product(
        ("bot", "temp", "registered"), (True, False), (None, 0.2, 0.9), (None, 1.0), (None, "OR"))
    store.save([
        make_row(n, user_kind=kind, patrolled=patrolled, reverted=patrolled, risk=risk, lat=lat, tool=tool)
        for n, (kind, patrolled, risk, lat, tool) in enumerate(options, 1)
    ], [], None)
    for filters in (
        Filters(min_risk=None, user=None, item=None, property=None, **chosen) for chosen in (
            {}, {"patrolled": False}, {"bots": True}, {"user_kind": "bot"}, {"located": True},
            {"hide_reverted": True}, {"hide_tools": True})
    ):
        check(engine, filters)
    check(engine, Filters(min_risk=0.5, user="Alice", item="Q1", property=None))


def check(engine, filters):
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(select(edits)).mappings()]
        found = set(conn.execute(select(edits.c.rev_id).where(*filters.sql())).scalars())
    assert found and found == {r["rev_id"] for r in rows if filters.matches(r)}
