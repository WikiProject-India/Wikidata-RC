"""Database tables. Works on MariaDB (Toolforge) and SQLite (local, tests)."""

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, Float, Index, Integer, MetaData,
    String, Table, Text, create_engine, event,
)

from . import config

metadata = MetaData()
_mysql = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_bin",
}

# All times are UTC, stored without a timezone.
edits = Table(
    "edits", metadata,
    Column("rev_id", BigInteger, primary_key=True, autoincrement=False),
    Column("old_rev_id", BigInteger),
    # Raised on every insert or change; browsers ask for "everything after N".
    Column("version", BigInteger, nullable=False),
    Column("item", String(32), nullable=False),
    Column("ts", DateTime, nullable=False),
    Column("user", String(255), nullable=False),
    Column("user_kind", String(12), nullable=False),  # bot, temp, new, registered
    Column("user_edits", Integer),
    Column("user_since", DateTime),
    Column("is_new_item", Boolean, nullable=False),
    Column("patrolled", Boolean, nullable=False),
    Column("reverted", Boolean, nullable=False, default=False),
    Column("comment", Text, nullable=False),
    Column("action", String(64), nullable=False),
    Column("property", String(16)),
    Column("tool", String(32)),
    Column("batch", String(64)),
    Column("size_diff", Integer, nullable=False),
    Column("label", String(255)),
    Column("description", String(255)),
    Column("lat", Float),
    Column("lon", Float),
    Column("risk", Float),
    # False when a lookup failed or needs repeating.
    Column("complete", Boolean, nullable=False),
    Index("edits_version", "version"),
    Index("edits_ts", "ts"),
    Index("edits_queue", "patrolled", "rev_id"),
    Index("edits_item", "item", "rev_id"),
    Index("edits_user", "user", "rev_id"),
    Index("edits_complete", "complete", "ts"),
    # For filters that match few edits, which would otherwise read the whole table.
    Index("edits_property", "property", "rev_id"),
    Index("edits_kind", "user_kind", "rev_id"),
    Index("edits_risk", "risk"),
    **_mysql,
)

hourly = Table(
    "hourly", metadata,
    Column("hour", DateTime, primary_key=True),
    Column("action", String(64), primary_key=True),
    Column("edits", Integer, nullable=False),
    Column("unpatrolled", Integer, nullable=False),
    Column("with_location", Integer, nullable=False),
    **_mysql,
)

state = Table(
    "state", metadata,
    Column("name", String(64), primary_key=True),
    Column("value", Text, nullable=False),
    **_mysql,
)


def make_engine(url=None):
    engine = create_engine(
        url or config.database_url(),
        pool_pre_ping=True, pool_recycle=280, pool_size=3, max_overflow=2,
    )
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _wal(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
    metadata.create_all(engine)
    return engine
