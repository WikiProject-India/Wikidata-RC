import os

import pytest

from backend.db import make_engine, metadata
from backend.parse import parse_event
from backend.store import Store


def make_event(rev=100, comment="", **changes):
    return {
        "meta": {"domain": "www.wikidata.org"}, "wiki": "wikidatawiki", "namespace": 0,
        "type": "edit", "title": "Q1", "user": "Alice", "bot": False, "patrolled": True,
        "timestamp": 1798250624, "comment": comment,
        "revision": {"old": rev - 1, "new": rev}, "length": {"old": 10, "new": 15}, **changes,
    }


def make_row(rev=100, comment="", event=None, **changes):
    return {**parse_event(make_event(rev, comment, **(event or {})))[1], "complete": True, **changes}


@pytest.fixture
def engine(tmp_path):
    # TEST_DATABASE_URL must be a throwaway database: its tables are dropped.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 't.db').as_posix()}"
    engine = make_engine(url)
    metadata.drop_all(engine)
    metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def store(engine):
    return Store(engine)
