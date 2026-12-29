"""Automatic warnings, worked out from an item's content before and after an edit."""

from math import asin, cos, radians, sin, sqrt

MOVED = "moved"
COORDINATES_REMOVED = "coordinates-removed"
BLANKED = "blanked"
SITELINK_REMOVED = "sitelink-removed"
EDIT_WAR = "edit-war"
BURST = "burst"

# Starting points from the plan, to be tuned with patrollers.
MOVED_KM = 50
WAR_REVERTS, WAR_HOURS = 3, 24
BURST_EDITS, BURST_MINUTES = 20, 10

REVERTS = ("undo", "restore", "rollback")
# Merging empties one of the items. A client sitelink goes when its article is deleted.
_EXPECTED_REMOVALS = ("wbmergeitems", "wbcreateredirect", "clientsitelink")
MAX_COUNTRIES = 5


def join(values):
    """Store a list as " a b ", so one value can be found with LIKE '% a %'."""
    return f" {' '.join(values)} " if values else None


def split(text):
    return text.split() if text else []


def _values(entity, prop):
    """Values of a property at its best rank, leaving out those that have ended."""
    claims = [
        c for c in (entity.get("claims") or {}).get(prop, [])
        if c["mainsnak"]["snaktype"] == "value" and "P582" not in (c.get("qualifiers") or {})
    ]
    for rank in ("preferred", "normal"):
        if best := [c["mainsnak"]["datavalue"]["value"] for c in claims if c["rank"] == rank]:
            return best
    return []


def places(entity):
    """[(lat, lon)] on Earth."""
    return [(v["latitude"], v["longitude"]) for v in _values(entity, "P625")
            if v["globe"].endswith("/Q2")]


def countries(entity):
    """Taken only from the item's own statements: country, else citizenship, else origin."""
    for prop in ("P17", "P27", "P495"):
        if found := [v["id"] for v in _values(entity, prop) if "id" in v]:
            return list(dict.fromkeys(found))[:MAX_COUNTRIES]
    return []


def distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * asin(min(1, sqrt(h)))


def compare(old, new, action, trusted):
    """Return (flags, distance moved in km or None, last known place or None).

    `trusted` editors' reverts are not flagged: they usually put things right.
    """
    if (not old or not new or "redirect" in old or "redirect" in new
            or action.startswith(_EXPECTED_REMOVALS) or (trusted and action in REVERTS)):
        return [], None, None
    flags, moved, last_place = [], None, None
    before, after = places(old), places(new)
    if before and not after:
        flags.append(COORDINATES_REMOVED)
        last_place = before[0]
    elif before and before[0] not in after:
        distance = round(min(distance_km(before[0], place) for place in after))
        if distance > MOVED_KM:
            flags.append(MOVED)
            moved = distance
    if any(set(old.get(part) or {}) - set(new.get(part) or {}) for part in ("labels", "descriptions")):
        flags.append(BLANKED)
    if set(old.get("sitelinks") or {}) - set(new.get("sitelinks") or {}):
        flags.append(SITELINK_REMOVED)
    return flags, moved, last_place
