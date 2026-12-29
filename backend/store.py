"""Everything the ingester writes. One ingester runs at a time."""

import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, insert, or_, select, update

from . import flags
from .db import edits, hourly, state, tags
from .parse import find_reverted_user, find_revert

HIGH_RISK = 0.8


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Store:
    def __init__(self, engine):
        self.engine = engine
        with engine.connect() as conn:
            self._version = conn.execute(
                select(edits.c.version).order_by(edits.c.version.desc()).limit(1)
            ).scalar() or 0

    def _next_version(self):
        # Based on the clock, so it never goes backwards even if rows are deleted.
        self._version = max(self._version + 1, time.time_ns() // 1000)
        return self._version

    def last_event_id(self):
        with self.engine.connect() as conn:
            return conn.execute(select(state.c.value).where(state.c.name == "last_event_id")).scalar()

    def known(self, rev_ids):
        with self.engine.connect() as conn:
            return set(conn.execute(select(edits.c.rev_id).where(edits.c.rev_id.in_(rev_ids))).scalars())

    def save(self, rows, patrolled, last_event_id):
        """Save one batch. Rows and stream position are written together, so a
        crash can neither lose nor double-count edits."""
        with self.engine.begin() as conn:
            if rows:
                seen = set(conn.execute(
                    select(edits.c.rev_id).where(edits.c.rev_id.in_([r["rev_id"] for r in rows]))
                ).scalars())
                rows = list({r["rev_id"]: r for r in rows if r["rev_id"] not in seen}.values())
            if rows:
                self._add_history_flags(conn, rows)
                conn.execute(insert(edits), [{**r, "version": self._next_version()} for r in rows])
                self._save_tags(conn, rows)
                self._count(conn, rows)
                for row in rows:
                    self._mark_reverted(conn, row)
            for rev_id in patrolled:
                self._change(conn, and_(edits.c.rev_id == rev_id, edits.c.patrolled.is_(False)),
                             patrolled=True)
            if last_event_id:
                self._set_state(conn, "last_event_id", last_event_id)
            self._set_state(conn, "last_saved", now().isoformat())
        return len(rows)

    def _add_history_flags(self, conn, rows):
        """Flag edit wars and bursts, which depend on other recent edits."""
        war, burst = timedelta(hours=flags.WAR_HOURS), timedelta(minutes=flags.BURST_MINUTES)
        first = min(r["ts"] for r in rows)
        fields = [edits.c[n] for n in ("rev_id", "item", "user", "ts", "action", "comment")]
        watched = {r["user"] for r in rows if r["user_kind"] in ("temp", "new")}

        def recent(where, period):
            """Stored edits and the ones being saved, each once."""
            stored = conn.execute(select(*fields).where(where, edits.c.ts > first - period)).mappings()
            return {r["rev_id"]: r for r in [*stored, *rows]}.values()

        reverts, activity = defaultdict(list), defaultdict(list)
        for r in recent(and_(edits.c.item.in_({r["item"] for r in rows}),
                             edits.c.action.in_(flags.REVERTS)), war):
            # Undoing your own edit is tidying up, not a war.
            if r["action"] in flags.REVERTS and find_reverted_user(r["comment"]) != r["user"]:
                reverts[r["item"]].append(r)
        if watched:
            for r in recent(edits.c.user.in_(watched), burst):
                activity[r["user"]].append(r)

        def count(others, row, period):
            return sum(o["rev_id"] <= row["rev_id"] and o["ts"] > row["ts"] - period for o in others)

        for row in rows:
            found = [f for f in flags.split(row["flags"]) if f not in (flags.EDIT_WAR, flags.BURST)]
            if count(reverts[row["item"]], row, war) >= flags.WAR_REVERTS:
                found.append(flags.EDIT_WAR)
            if row["user"] in watched and count(activity[row["user"]], row, burst) > flags.BURST_EDITS:
                found.append(flags.BURST)
            row["flags"] = flags.join(found)

    def _save_tags(self, conn, rows):
        found = [
            {"tag": tag, "rev_id": row["rev_id"]} for row in rows for tag in dict.fromkeys([
                *flags.split(row["countries"]),
                *(f"lang:{code}" for code in flags.split(row["languages"])),
                *(f"flag:{flag}" for flag in flags.split(row["flags"])),
                *(["flag:any"] if row["flags"] else []),
            ])
        ]
        if found:
            conn.execute(insert(tags), found)

    def refill_queue_once(self, name):
        """After an upgrade, look up new details for edits still waiting to be patrolled."""
        with self.engine.begin() as conn:
            if conn.execute(select(state.c.name).where(state.c.name == name)).first():
                return 0
            self._set_state(conn, name, now().isoformat())
            return conn.execute(update(edits).where(
                edits.c.patrolled.is_(False), edits.c.ts > now() - timedelta(hours=24),
            ).values(complete=False)).rowcount

    def _change(self, conn, where, **values):
        conn.execute(update(edits).where(where).values(version=self._next_version(), **values))

    def _set_state(self, conn, name, value):
        if not conn.execute(update(state).where(state.c.name == name).values(value=value)).rowcount:
            # MariaDB reports 0 when the value is unchanged, so check before inserting.
            if conn.execute(select(state.c.name).where(state.c.name == name)).first() is None:
                conn.execute(insert(state).values(name=name, value=value))

    def _mark_reverted(self, conn, row):
        revert = find_revert(row["comment"])
        if not revert:
            return
        kind, target = revert
        earlier = and_(edits.c.item == row["item"], edits.c.rev_id < row["rev_id"])
        if kind == "undo":
            self._change(conn, and_(earlier, edits.c.rev_id == target), reverted=True)
        elif kind == "restore":
            self._change(conn, and_(earlier, edits.c.rev_id > target), reverted=True)
        else:
            # Rollback undoes the unbroken run of latest edits by one user.
            run = []
            for rev_id, user in conn.execute(
                select(edits.c.rev_id, edits.c.user).where(earlier)
                .order_by(edits.c.rev_id.desc()).limit(500)
            ):
                if user != target:
                    break
                run.append(rev_id)
            if run:
                self._change(conn, edits.c.rev_id.in_(run), reverted=True)

    def _count(self, conn, rows):
        totals = defaultdict(lambda: [0, 0, 0])
        for row in rows:
            total = totals[row["ts"].replace(minute=0, second=0, microsecond=0), row["action"]]
            total[0] += 1
            total[1] += not row["patrolled"]
            total[2] += row["lat"] is not None
        for (hour, action), (count, unpatrolled, located) in totals.items():
            changed = conn.execute(
                update(hourly).where(hourly.c.hour == hour, hourly.c.action == action).values(
                    edits=hourly.c.edits + count,
                    unpatrolled=hourly.c.unpatrolled + unpatrolled,
                    with_location=hourly.c.with_location + located,
                )
            ).rowcount
            if not changed:
                conn.execute(insert(hourly).values(
                    hour=hour, action=action, edits=count,
                    unpatrolled=unpatrolled, with_location=located,
                ))

    def incomplete(self, limit):
        """Rows still missing details: unpatrolled ones first, then the newest."""
        query = select(edits).where(
            edits.c.complete.is_(False),
            edits.c.ts < now() - timedelta(seconds=30),
            edits.c.ts > now() - timedelta(hours=25),
        ).order_by(edits.c.ts.desc())
        with self.engine.connect() as conn:
            rows = []
            for patrolled in (False, True):
                rows += conn.execute(
                    query.where(edits.c.patrolled.is_(patrolled)).limit(limit - len(rows))
                ).mappings().all()
            return [dict(r) for r in rows]

    def update_details(self, rows):
        fields = ("label", "description", "lat", "lon", "risk", "user_kind",
                  "user_edits", "user_since", "complete", "countries", "flags", "moved_km")
        with self.engine.begin() as conn:
            self._add_history_flags(conn, rows)
            conn.execute(delete(tags).where(tags.c.rev_id.in_([r["rev_id"] for r in rows])))
            self._save_tags(conn, rows)
            unlocated = set(conn.execute(select(edits.c.rev_id).where(
                edits.c.rev_id.in_([r["rev_id"] for r in rows]), edits.c.lat.is_(None)
            )).scalars())
            for row in rows:
                self._change(conn, edits.c.rev_id == row["rev_id"], **{f: row[f] for f in fields})
                if row["lat"] is not None and row["rev_id"] in unlocated:
                    # The hourly totals were counted before the location was known.
                    conn.execute(update(hourly).where(
                        hourly.c.hour == row["ts"].replace(minute=0, second=0, microsecond=0),
                        hourly.c.action == row["action"],
                    ).values(with_location=hourly.c.with_location + 1))

    def delete_old(self, keep_all_days, keep_review_days):
        # coalesce: comparing a missing score gives NULL, which would never be deleted.
        worth_keeping = or_(
            edits.c.patrolled.is_(False), edits.c.reverted.is_(True),
            func.coalesce(edits.c.risk, 0) >= HIGH_RISK,
        )
        old = now() - timedelta(days=keep_all_days)
        very_old = now() - timedelta(days=keep_review_days)
        # Small steps keep locks on the shared database short.
        deleted = 0
        for where in (edits.c.ts < very_old, and_(edits.c.ts < old, ~worth_keeping)):
            while True:
                with self.engine.begin() as conn:
                    ids = conn.execute(select(edits.c.rev_id).where(where).limit(1000)).scalars().all()
                    if not ids:
                        break
                    conn.execute(delete(tags).where(tags.c.rev_id.in_(ids)))
                    conn.execute(delete(edits).where(edits.c.rev_id.in_(ids)))
                    deleted += len(ids)
        return deleted
