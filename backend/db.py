"""Database tables. Works on MariaDB (Toolforge) and SQLite (local, tests)."""

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, Float, Index, Integer, MetaData,
    String, Table, Text, create_engine, event, inspect, text,
)
from sqlalchemy.schema import CreateColumn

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
    # Lists, stored as " a b ". See flags.join.
    Column("countries", String(80)),
    Column("languages", String(255)),
    Column("flags", String(120)),
    Column("moved_km", Integer),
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
    Index("edits_tool", "tool", "rev_id"),
    Index("edits_batch", "batch", "rev_id"),
    **_mysql,
)

# The countries (Q668), languages (lang:hi) and flags (flag:moved) of each edit once
# more, so that edits with a rare one can be found without reading the whole table.
tags = Table(
    "tags", metadata,
    Column("tag", String(40), primary_key=True),
    Column("rev_id", BigInteger, primary_key=True, autoincrement=False),
    Index("tags_rev", "rev_id"),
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


def _upgrade(engine, build_indexes):
    """Bring the edits table of an older version up to date, keeping its data."""
    with engine.connect() as conn:
        mariadb = conn.dialect.name == "mysql"
        if mariadb:
            # The website and the ingester may start together; one of them does the work.
            conn.execute(text("SELECT GET_LOCK('wdrc_upgrade', 30)"))
        try:
            columns = {c["name"] for c in inspect(conn).get_columns("edits")}
            for column in edits.columns:
                if column.name not in columns:
                    definition = CreateColumn(column).compile(dialect=conn.dialect)
                    conn.execute(text(f"ALTER TABLE edits ADD COLUMN {definition}"))
            conn.commit()
        finally:
            if mariadb:
                conn.execute(text("SELECT RELEASE_LOCK('wdrc_upgrade')"))
        if build_indexes:
            indexes = {i["name"] for i in inspect(conn).get_indexes("edits")}
            for index in edits.indexes:
                if index.name not in indexes:
                    index.create(conn)
            conn.commit()


def make_engine(url=None, build_indexes=False):
    """Indexes can take a minute to build on a full table, so only the ingester does it."""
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
    _upgrade(engine, build_indexes)
    return engine
