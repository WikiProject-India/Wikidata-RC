"""The website: JSON API, live updates and the built frontend."""

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import case, func, select

from . import flags
from .db import edits, make_engine, state, tags
from .filters import Filters
from .store import now

log = logging.getLogger("web")

DIST = Path(__file__).resolve().parent.parent / "dist"
POLL_SECONDS = 2
STATUS_SECONDS = 15
COUNTRIES_SECONDS = 600
POLL_ROWS = 1000
MAX_LISTENERS = 500

# Allow only what the site uses: map images, and diffs from Wikidata.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https://tile.openstreetmap.bzh; "
        "connect-src 'self' https://www.wikidata.org; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


def public(row):
    out = {k: v for k, v in row.items() if k != "complete"}
    for name in ("ts", "user_since"):
        if isinstance(out[name], datetime):
            out[name] = out[name].isoformat() + "Z"
    for name in ("countries", "languages", "flags"):
        out[name] = flags.split(out[name])
    return out


class Broadcaster:
    """Reads changed rows once and shares them with every connected browser."""

    def __init__(self, engine):
        self.engine = engine
        self.listeners = set()
        self.version = None

    def _changes(self):
        with self.engine.connect() as conn:
            if self.version is None:
                self.version = conn.execute(select(func.max(edits.c.version))).scalar() or 0
                return []
            rows = conn.execute(
                select(edits).where(edits.c.version > self.version)
                .order_by(edits.c.version).limit(POLL_ROWS)
            ).mappings()
            rows = [dict(r) for r in rows]
        if rows:
            self.version = rows[-1]["version"]
        return rows

    async def run(self):
        while True:
            rows = []
            try:
                rows = await asyncio.to_thread(self._changes)
                for listener in list(self.listeners):
                    if rows:
                        try:
                            listener.put_nowait(rows)
                        except asyncio.QueueFull:
                            # Too slow to keep up: drop it, and the browser will reload.
                            self.listeners.discard(listener)
                            while not listener.empty():
                                listener.get_nowait()
                            listener.put_nowait(None)
            except Exception:
                log.exception("Could not read new edits")
            # A full read means there is more waiting, such as after an outage.
            await asyncio.sleep(0 if len(rows) == POLL_ROWS else POLL_SECONDS)


def create_app(engine=None):
    engine = engine or make_engine()
    broadcaster = Broadcaster(engine)
    cached = {}
    countries_cache = {}

    @asynccontextmanager
    async def lifespan(_):
        task = asyncio.create_task(broadcaster.run())
        yield
        task.cancel()

    app = FastAPI(title="Wikidata Recent Changes", lifespan=lifespan)

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith("/docs"):
            response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/assets/") and response.status_code == 200:
            # These names change whenever their content does, so they never go stale.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    FilterParams = Annotated[Filters, Depends()]

    @app.get("/api/edits")
    def list_edits(
        filters: FilterParams,
        before: Optional[int] = None,
        limit: int = Query(50, ge=1, le=200),
    ):
        """Newest edits first. Pass the last rev_id as `before` to get the next page."""
        query, rev_id = select(edits).where(*filters.sql()), edits.c.rev_id
        if tag := filters.tag():
            # Walk the tag's edits, newest first, instead of the whole table. MariaDB is
            # told to keep this order, as it may otherwise collect every match and sort.
            rev_id = tags.c.rev_id
            query = (
                query.select_from(tags.join(edits, edits.c.rev_id == rev_id))
                .where(tags.c.tag == tag).prefix_with("STRAIGHT_JOIN", dialect="mysql")
            )
        if before:
            query = query.where(rev_id < before)
        with engine.connect() as conn:
            rows = conn.execute(query.order_by(rev_id.desc()).limit(limit)).mappings()
            return {"edits": [public(r) for r in rows]}

    @app.get("/api/edits/{rev_id}")
    def one_edit(rev_id: int):
        with engine.connect() as conn:
            row = conn.execute(select(edits).where(edits.c.rev_id == rev_id)).mappings().first()
        if row is None:
            raise HTTPException(404, "This edit is not stored here.")
        return public(row)

    @app.get("/api/countries")
    def countries():
        """Countries with the most stored edits. Names come from Wikidata, in the browser."""
        if not countries_cache or time.monotonic() - countries_cache["at"] > COUNTRIES_SECONDS:
            with engine.connect() as conn:
                ids = conn.execute(
                    select(tags.c.tag).where(tags.c.tag.between("Q", "Q~"))
                    .group_by(tags.c.tag).order_by(func.count().desc(), tags.c.tag).limit(100)
                ).scalars().all()
            countries_cache.update(at=time.monotonic(), ids=ids)
        return {"countries": countries_cache["ids"]}

    @app.get("/api/status")
    def status():
        """Traffic in the last hour, and whether the ingester is keeping up."""
        # Every open page asks for this, so count at most once every few seconds.
        if cached and time.monotonic() - cached["at"] < STATUS_SECONDS:
            return cached["status"]
        since = now() - timedelta(hours=1)
        with engine.connect() as conn:
            total, waiting = conn.execute(
                select(
                    func.count(),
                    func.coalesce(func.sum(case((edits.c.patrolled.is_(False), 1), else_=0)), 0),
                ).where(edits.c.ts > since)
            ).one()
            newest = conn.execute(select(func.max(edits.c.ts))).scalar()
        cached["at"] = time.monotonic()
        cached["status"] = {
            "edits_last_hour": total,
            "unpatrolled_last_hour": int(waiting),
            "seconds_behind": max(0, round((now() - newest).total_seconds())) if newest else None,
        }
        return cached["status"]

    @app.get("/api/health")
    def health():
        with engine.connect() as conn:
            conn.execute(select(state.c.name).limit(1))
        return {"ok": True}

    @app.get("/api/live")
    async def live(filters: FilterParams):
        """Server-sent events: `edits` holds new and changed edits; `removed` holds
        ids of edits that no longer match, such as ones just patrolled."""
        if len(broadcaster.listeners) >= MAX_LISTENERS:
            raise HTTPException(503, "Too many live connections, please try again later.")

        async def send():
            queue = asyncio.Queue(maxsize=30)
            broadcaster.listeners.add(queue)
            try:
                yield "retry: 5000\nevent: ready\ndata: {}\n\n"
                while True:
                    try:
                        rows = await asyncio.wait_for(queue.get(), 20)
                    except TimeoutError:
                        yield ": still here\n\n"  # stops proxies closing a quiet connection
                        continue
                    if rows is None:
                        return
                    matching = [public(r) for r in rows if filters.matches(r)]
                    removed = [r["rev_id"] for r in rows if not filters.matches(r)
                               and (r["patrolled"] or r["reverted"])]
                    if matching or removed:
                        body = json.dumps({"edits": matching, "removed": removed})
                        yield f"event: edits\ndata: {body}\n\n"
            finally:
                broadcaster.listeners.discard(queue)

        return StreamingResponse(
            send(), media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    if DIST.is_dir():
        # Toolforge builds date every file 1 January 1980. Served as a plain file, the
        # page would look decades old and unchanged, and browsers would keep an old copy.
        page = (DIST / "index.html").read_text(encoding="utf-8")

        @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
        def index():
            return HTMLResponse(page, headers={"Cache-Control": "no-store"})

        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app


def __getattr__(name):
    # Built on first use, so tests can import this module without a database.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
