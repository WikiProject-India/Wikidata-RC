"""Reads the Wikimedia stream and saves Wikidata edits. Run: python -m backend.ingester"""

import asyncio
import json
import logging
import time
from collections import Counter, OrderedDict
from datetime import timedelta

import httpx

from . import config, flags
from .db import make_engine
from .parse import parse_event, user_kind
from .store import Store, now
from .wikimedia import Wikimedia

log = logging.getLogger("ingester")

BATCH_SECONDS = 2
BATCH_ROWS = 500
MAX_CATCH_UP_HOURS = 24
USER_CACHE_SECONDS = 600
REPAIR_SECONDS = 30
REPAIR_ROWS = 200
REPAIR_ATTEMPTS = 20
# When further behind than this, save edits at once and look up details later.
BEHIND = timedelta(minutes=5)
# One stalled request must not hold up new edits. Missing details are filled in later.
DETAILS_SECONDS = 6


def too_old(event_id):
    """True if resuming from this stream position would replay more than a day."""
    try:
        stamps = [p["timestamp"] for p in json.loads(event_id) if "timestamp" in p]
        return bool(stamps) and time.time() - max(stamps) / 1000 > MAX_CATCH_UP_HOURS * 3600
    except (ValueError, TypeError):
        return True


class Ingester:
    def __init__(self, store, wikimedia):
        self.store = store
        self.wm = wikimedia
        self.queue = asyncio.Queue(maxsize=5000)
        self._users = OrderedDict()
        self._countries = OrderedDict()  # item -> stored text, for busy items on the map
        self._attempts = Counter()

    async def read_stream(self):
        last_id = await asyncio.to_thread(self.store.last_event_id)
        if last_id and too_old(last_id):
            log.warning("Saved position is too old, starting from now")
            last_id = None
        delay = 1
        while True:
            try:
                async for event_id, event in self.wm.events(last_id):
                    last_id, delay = event_id, 1
                    try:
                        parsed = parse_event(event)
                    except (KeyError, TypeError, ValueError) as error:
                        log.warning("Skipped an unexpected event: %r", error)
                        continue
                    if parsed:
                        await self.queue.put((event_id, *parsed))
                log.info("Stream closed, reconnecting")  # normal, about every 15 minutes
            except httpx.HTTPError as error:
                log.warning("Stream error, retrying in %ss: %r", delay, error)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def next_batch(self):
        batch = [await self.queue.get()]
        deadline = time.monotonic() + BATCH_SECONDS
        while len(batch) < BATCH_ROWS:
            try:
                batch.append(await asyncio.wait_for(
                    self.queue.get(), max(0, deadline - time.monotonic())))
            except TimeoutError:
                break
        return batch

    async def process(self):
        while True:
            batch = await self.next_batch()
            rows = [value for _, kind, value in batch if kind == "edit"]
            patrolled = [value for _, kind, value in batch if kind == "patrol"]
            # After a restart some edits arrive twice; don't look them up again.
            known = await asyncio.to_thread(self.store.known, [r["rev_id"] for r in rows])
            rows = [r for r in rows if r["rev_id"] not in known]
            if rows and now() - rows[-1]["ts"] < BEHIND:
                try:
                    async with asyncio.timeout(DETAILS_SECONDS):
                        await self.add_details(rows)
                except TimeoutError:
                    log.info("Lookups are slow, saving %s edits without all details", len(rows))
            for row in rows:
                # Wikidata indexes new items and coordinates a little later, so look again.
                if row["is_new_item"] or row["property"] == "P625":
                    row["complete"] = False
            await asyncio.to_thread(self.store.save, rows, patrolled, batch[-1][0])

    async def user_details(self, names):
        cutoff = time.monotonic() - USER_CACHE_SECONDS
        missing = [n for n in names if self._users.get(n, (0, None))[0] < cutoff or n not in self._users]
        for name, details in (await self.wm.users(missing)).items():
            self._users[name] = (time.monotonic(), details)
            self._users.move_to_end(name)
        while len(self._users) > 20000:
            self._users.popitem(last=False)
        return {n: self._users[n][1] for n in names if n in self._users}

    async def add_details(self, rows):
        """Fill in item, editor and risk fields, noting whether everything worked."""
        if not rows:
            return
        items, users = await asyncio.gather(
            self.wm.items({r["item"] for r in rows}),
            self.user_details({r["user"] for r in rows if r["user_kind"] != "bot"}),
        )
        for row in rows:
            row.update(items.get(row["item"], {}))
            row.update(users.get(row["user"], {}))
            row["user_kind"] = user_kind(row["user"], row["user_kind"] == "bot", row["user_edits"])
        # Score what patrollers will look at: the queue, and people's edits on the map.
        to_score = {
            r["rev_id"] for r in rows
            if r["risk"] is None
            and (not r["patrolled"] or (r["lat"] is not None and r["user_kind"] != "bot"))
        }
        # Side by side, as each takes about a second and new edits are waiting.
        contents_known, risks = await asyncio.gather(self.add_flags(rows), self.wm.risks(to_score))
        for row in rows:
            row["risk"] = risks.get(row["rev_id"], row["risk"])
            row["complete"] = (
                row["item"] in items
                and (row["user_kind"] == "bot" or row["user"] in users)
                and (row["rev_id"] not in to_score or row["rev_id"] in risks)
                and row["rev_id"] in contents_known
            )

    async def add_flags(self, rows):
        """Add countries, and flags from comparing versions. Returns the rev ids that worked."""
        needed, compared = {}, set()
        for row in rows:
            row["flags"], row["moved_km"] = None, None
            wanted = set()
            if row["user_kind"] != "bot":
                if (not row["patrolled"] or row["property"] == "P625"
                        or (row["action"].startswith("wbset") and row["action"].endswith("-remove"))):
                    compared.add(row["rev_id"])
                    wanted = {row["rev_id"], row["old_rev_id"]} - {None, 0}
                elif row["lat"] is not None and row["item"] not in self._countries:
                    wanted = {row["rev_id"]}
            needed[row["rev_id"]] = wanted
        contents = await self.wm.contents(set().union(*needed.values()))
        worked = set()
        for row in rows:
            rev_id = row["rev_id"]
            if not needed[rev_id] <= contents.keys():
                continue
            worked.add(rev_id)
            new = contents.get(rev_id)
            if new:
                self._countries[row["item"]] = flags.join(flags.countries(new))
                self._countries.move_to_end(row["item"])
            if row["user_kind"] != "bot":
                row["countries"] = self._countries.get(row["item"], row["countries"])
            if rev_id in compared:
                found, row["moved_km"], place = flags.compare(
                    contents.get(row["old_rev_id"]), new, row["action"],
                    trusted=row["user_kind"] == "registered")
                row["flags"] = flags.join(found)
                if place and row["lat"] is None:
                    row["lat"], row["lon"] = place  # where it was, so it still shows on the map
        while len(self._countries) > 20000:
            self._countries.popitem(last=False)
        return worked

    async def repair(self):
        while True:
            if not await self.repair_once():
                await asyncio.sleep(REPAIR_SECONDS)

    async def repair_once(self):
        """Fill in missing details. Returns True if there is more to do right away."""
        rows = await asyncio.to_thread(self.store.incomplete, REPAIR_ROWS)
        await self.add_details(rows)
        failed = 0
        for row in rows:
            if row["complete"]:
                self._attempts.pop(row["rev_id"], None)
                continue
            failed += 1
            self._attempts[row["rev_id"]] += 1
            if self._attempts[row["rev_id"]] >= REPAIR_ATTEMPTS:
                del self._attempts[row["rev_id"]]
                row["complete"] = True  # give up, so it doesn't hold up the others
        if rows:
            await asyncio.to_thread(self.store.update_details, rows)
        return len(rows) == REPAIR_ROWS and not failed

    async def clean_up(self):
        while True:
            deleted = await asyncio.to_thread(
                self.store.delete_old, config.KEEP_ALL_DAYS, config.KEEP_REVIEW_DAYS)
            log.info("Deleted %s old edits", deleted)
            await asyncio.sleep(3600)

    async def run(self):
        # If any part crashes the whole job stops, and Toolforge restarts it.
        async with asyncio.TaskGroup() as tasks:
            for part in (self.read_stream, self.process, self.repair, self.clean_up):
                tasks.create_task(part())


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def start():
        store = Store(make_engine(build_indexes=True))
        if count := store.refill_queue_once("phase2_details"):
            log.info("Looking up flags and countries for %s waiting edits", count)
        await Ingester(store, Wikimedia()).run()
    asyncio.run(start())


if __name__ == "__main__":
    main()
