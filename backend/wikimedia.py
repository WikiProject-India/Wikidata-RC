"""Batched, polite calls to Wikimedia APIs."""

import asyncio
import json
import logging
from datetime import datetime

import httpx

from . import config

log = logging.getLogger(__name__)

API = "https://www.wikidata.org/w/api.php"
RISK = "https://api.wikimedia.org/service/lw/inference/v1/models/revertrisk-wikidata:predict"
STREAM = "https://stream.wikimedia.org/v2/stream/mediawiki.recentchange"
BATCH = 50


def chunks(values, size=BATCH):
    values = list(values)
    return [values[i:i + size] for i in range(0, len(values), size)]


class Wikimedia:
    def __init__(self, client=None):
        self.http = client or httpx.AsyncClient(
            headers={"User-Agent": config.USER_AGENT}, timeout=20
        )
        # Wikimedia asks for at most 3 requests at once.
        self._api = asyncio.Semaphore(3)
        # The scoring service has its own limit: 15 a second for anonymous clients.
        # Each score takes about 0.7 seconds, so 8 at once stays below it.
        self._risk = asyncio.Semaphore(8)

    async def _request(self, limiter, method, url, **kwargs):
        """Send a request, backing off when told to. Raises httpx.HTTPError on failure."""
        for attempt in range(3):
            async with limiter:
                response = await self.http.request(method, url, **kwargs)
                if response.status_code in (429, 503) and attempt < 2:
                    try:
                        wait = float(response.headers.get("retry-after", ""))
                    except ValueError:
                        wait = 5 * 2 ** attempt
                    log.warning("%s from %s, waiting %ss", response.status_code, url, wait)
                    await asyncio.sleep(min(wait, 60))
                    continue
            response.raise_for_status()
            return response

    async def _query(self, **params):
        return (await self._post(**params))["query"]

    async def _post(self, **params):
        # POST keeps long title lists out of the URL.
        response = await self._request(
            self._api, "POST", API,
            data={"action": "query", "format": "json", "formatversion": "2", **params},
        )
        body = response.json()
        if "error" in body:
            raise httpx.HTTPError(f"API error: {body['error'].get('code')}")
        return body

    async def _gather(self, function, values, size=BATCH):
        """Run a batched lookup, leaving out any batch that failed."""
        found = {}
        results = await asyncio.gather(
            *(function(c) for c in chunks(values, size)), return_exceptions=True
        )
        for result in results:
            if isinstance(result, (httpx.HTTPError, ValueError, KeyError)):
                log.warning("Lookup failed: %r", result)
            elif isinstance(result, BaseException):
                raise result
            else:
                found.update(result)
        return found

    async def items(self, ids):
        """{item: {label, description, lat, lon}}"""
        async def lookup(batch):
            query = await self._query(
                prop="coordinates|entityterms", titles="|".join(batch),
                colimit="max", wbetlanguage="en",
            )
            out = {}
            for page in query["pages"]:
                terms = page.get("entityterms", {})
                # Items can be on the Moon or Mars; only Earth fits this map.
                place = next(
                    (c for c in page.get("coordinates", []) if c.get("globe", "earth") == "earth"),
                    {},
                )
                out[page["title"]] = {
                    "label": terms.get("label", [None])[0],
                    "description": (terms.get("description", [None])[0] or "")[:255] or None,
                    "lat": place.get("lat"),
                    "lon": place.get("lon"),
                }
            return out
        return await self._gather(lookup, ids)

    async def contents(self, rev_ids):
        """{rev id: item content, or None if that version was deleted}"""
        async def lookup(batch):
            out, more = {}, {}
            while True:
                body = await self._post(
                    prop="revisions", rvprop="ids|content", rvslots="main",
                    revids="|".join(map(str, batch)), **more,
                )
                query = body["query"]
                for rev_id in query.get("badrevids", {}):
                    out[int(rev_id)] = None
                for page in query.get("pages", []):
                    for revision in page.get("revisions", []):
                        content = revision.get("slots", {}).get("main", {}).get("content")
                        out[revision["revid"]] = json.loads(content) if content else None
                # Very large items are spread over several answers.
                if not (more := body.get("continue")):
                    return out
        return await self._gather(lookup, rev_ids, size=20)

    async def users(self, names):
        """{user: {user_edits, user_since}}"""
        async def lookup(batch):
            query = await self._query(
                list="users", ususers="|".join(batch), usprop="editcount|registration"
            )
            out = {}
            for user in query["users"]:
                since = user.get("registration")
                out[user["name"]] = {
                    "user_edits": user.get("editcount"),
                    "user_since": datetime.fromisoformat(since).replace(tzinfo=None)
                    if since else None,
                }
            return out
        return await self._gather(lookup, names)

    async def risks(self, rev_ids):
        """{rev id: probability of being reverted, or None if it can't be scored}"""
        async def score(rev_id):
            try:
                response = await self._request(self._risk, "POST", RISK, json={"rev_id": rev_id})
                return rev_id, response.json()["output"]["probabilities"]["true"]
            except httpx.HTTPStatusError as error:
                if 400 <= error.response.status_code < 500 and error.response.status_code != 429:
                    return rev_id, None  # the model can't score this one; don't retry
                log.warning("Scoring %s failed: %r", rev_id, error)
            except (httpx.HTTPError, ValueError, KeyError) as error:
                log.warning("Scoring %s failed: %r", rev_id, error)
            return None
        return dict(r for r in await asyncio.gather(*map(score, rev_ids)) if r)

    async def events(self, last_id=None):
        """Yield (event id, event) until the server closes the connection."""
        headers = {"Accept": "text/event-stream"}
        if last_id:
            headers["Last-Event-ID"] = last_id
        timeout = httpx.Timeout(20, read=60)
        async with self.http.stream("GET", STREAM, headers=headers, timeout=timeout) as response:
            if response.is_error:
                reason = (await response.aread()).decode(errors="replace")[:300]
                log.warning("The stream refused the connection: %s", reason)
            response.raise_for_status()
            event_id = last_id
            async for line in response.aiter_lines():
                if line.startswith("id:"):
                    event_id = line[3:].strip()
                elif line.startswith("data:"):
                    try:
                        yield event_id, json.loads(line[5:])
                    except ValueError:
                        log.warning("Skipped an unreadable event")
