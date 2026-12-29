from datetime import timedelta

from conftest import make_row
from sqlalchemy import inspect, select, text

from backend.db import _upgrade, edits
from backend.store import now

NEW = ("countries", "languages", "flags", "moved_km")


def test_an_older_database_is_upgraded_with_its_data(store, engine):
    store.save([make_row(1, ts=now(), patrolled=False), make_row(2, ts=now()),
                make_row(3, ts=now() - timedelta(days=3), patrolled=False)], [], None)
    with engine.begin() as conn:
        for index in ("edits_tool", "edits_batch"):
            on = " ON edits" if conn.dialect.name == "mysql" else ""
            conn.execute(text(f"DROP INDEX {index}{on}"))
        for column in NEW:
            conn.execute(text(f"ALTER TABLE edits DROP COLUMN {column}"))
    _upgrade(engine, build_indexes=False)
    _upgrade(engine, build_indexes=True)
    _upgrade(engine, build_indexes=True)  # doing it again changes nothing
    assert set(NEW) <= {c["name"] for c in inspect(engine).get_columns("edits")}
    assert {"edits_tool", "edits_batch"} <= {i["name"] for i in inspect(engine).get_indexes("edits")}

    assert store.refill_queue_once("test") == 1
    assert store.refill_queue_once("test") == 0
    with engine.connect() as conn:
        rows = conn.execute(select(edits.c.rev_id, edits.c.complete).order_by(edits.c.rev_id)).all()
    assert rows == [(1, False), (2, True), (3, True)]
