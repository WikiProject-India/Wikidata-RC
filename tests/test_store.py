from datetime import timedelta

from conftest import make_row
from sqlalchemy import select

from backend.db import edits, hourly
from backend.store import now


def rows(engine, column):
    with engine.connect() as conn:
        return dict(conn.execute(select(edits.c.rev_id, edits.c[column])).all())


def test_repeated_edits_are_saved_and_counted_once(store, engine):
    assert store.save([make_row(1), make_row(1)], [], "a") == 1
    assert store.save([make_row(1), make_row(2)], [], "b") == 1
    assert store.last_event_id() == "b"
    with engine.connect() as conn:
        assert conn.execute(select(hourly.c.edits)).scalar() == 2


def test_patrolling_updates_the_edit(store, engine):
    store.save([make_row(1, patrolled=False)], [], None)
    before = rows(engine, "version")[1]
    store.save([], [1, 999], None)
    assert rows(engine, "patrolled")[1] is True
    assert rows(engine, "version")[1] > before


def test_undo_marks_only_that_edit(store, engine):
    store.save([make_row(1), make_row(2), make_row(3, "/* undo:0||1|Alice */")], [], None)
    assert rows(engine, "reverted") == {1: True, 2: False, 3: False}


def test_restore_marks_everything_after_the_target(store, engine):
    store.save([make_row(1), make_row(2), make_row(3), make_row(4, "/* restore:0||1|A */")], [], None)
    assert rows(engine, "reverted") == {1: False, 2: True, 3: True, 4: False}


def test_rollback_marks_only_the_latest_run_by_that_user(store, engine):
    comment = "Reverted edits by [[Special:Contributions/Bad|Bad]] ([[User talk:Bad|talk]])"
    store.save([
        make_row(1, user="Bad"), make_row(2, user="Good"), make_row(3, user="Bad"),
        make_row(4, user="Bad"), make_row(5, user="Bad", item="Q2"), make_row(6, comment),
    ], [], None)
    assert [r for r, bad in rows(engine, "reverted").items() if bad] == [3, 4]


def test_old_edits_are_deleted_unless_worth_reviewing(store, engine):
    old, ancient = now() - timedelta(days=10), now() - timedelta(days=100)
    store.save([
        make_row(1, ts=old), make_row(2, ts=old, patrolled=False), make_row(3, ts=old, risk=0.9),
        make_row(4, ts=old, risk=0.1), make_row(5, ts=ancient, patrolled=False), make_row(6, ts=now()),
    ], [], None)
    assert store.delete_old(7, 90) == 3
    assert set(rows(engine, "ts")) == {2, 3, 6}
