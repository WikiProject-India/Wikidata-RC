"""Turn raw stream events into the fields we store. No network, no database."""

import re
from datetime import datetime, timezone

from .flags import join

_ACTION = re.compile(r"^/\* ([\w-]+)")
_PROPERTY = re.compile(r"\[\[Property:(P\d+)")
_UNDO = re.compile(r"^/\* undo:\d+\|[^|]*\|(\d+)\|")
_RESTORE = re.compile(r"^/\* restore:\d+\|[^|]*\|(\d+)\|")
_ROLLBACK = re.compile(r"^Reverted edits by \[\[Special:Contributions/([^|\]]+)\|")
_QUICKSTATEMENTS = re.compile(
    r"quickstatements/#/batch/(\d+)|#(temporary_batch_\d+)", re.I
)
# QuickStatements 3 numbers its batches separately, so it keeps its own name.
_QUICKSTATEMENTS_3 = re.compile(r"toollabs:(qs[\w-]*)/batch/(\d+)", re.I)
_EDITGROUP = re.compile(r"toollabs:editgroups/b/([\w-]+)/([\w-]+)")
_OTHER_TOOL = re.compile(r"\[\[:?toollabs:([\w-]+)")

# "wbsetlabel-set:1|en" and "wbeditentity-update-languages-short:0||en, nl"
_LANGUAGES = re.compile(
    r"^/\* (?:wbset(?:label|description|aliases)[a-z-]*:\d+\|"
    r"|wbeditentity-update-languages[a-z-]*:\d+\|\|)([a-z][a-z0-9, -]*)")
_LANGUAGE = re.compile(r"[a-z]{2,}(?:-[a-z0-9]+)*")

NEW_USER_EDITS = 50


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(tzinfo=None)


def find_tool(comment):
    """Return (tool, batch id) named in an edit summary."""
    if m := _EDITGROUP.search(comment):
        return m[1][:32], m[2][:64]
    if m := _QUICKSTATEMENTS.search(comment):
        return "quickstatements", next(g for g in m.groups() if g)[:64]
    if m := _QUICKSTATEMENTS_3.search(comment):
        return m[1][:32], m[2]
    if m := _OTHER_TOOL.search(comment):
        return m[1][:32], None
    return None, None


def find_languages(comment):
    """Language codes whose label, description or aliases changed."""
    m = _LANGUAGES.match(comment)
    codes = [c for c in _LANGUAGE.findall(m[1]) if len(c) <= 24] if m else []
    # As many as fit in the column. Longer lists are translation runs by tools.
    while len(" ".join(codes)) > 250:
        codes.pop()
    return codes


def find_action(comment):
    if _ROLLBACK.match(comment):
        return "rollback"
    m = _ACTION.match(comment)
    return m[1][:64] if m else "other"


def find_revert(comment):
    """Return what an edit reverts: ("undo"|"restore", rev id), ("rollback", user) or None."""
    if m := _UNDO.match(comment):
        return "undo", int(m[1])
    if m := _RESTORE.match(comment):
        return "restore", int(m[1])
    if m := _ROLLBACK.match(comment):
        return "rollback", m[1].replace("_", " ")
    return None


def find_reverted_user(comment):
    """Who was undone or rolled back. A restore names whose version was kept instead."""
    m = re.match(r"^/\* undo:\d+\|[^|]*\|\d+\|([^|*]+?) ?\*/", comment) or _ROLLBACK.match(comment)
    return m[1].replace("_", " ") if m else None


def user_kind(name, is_bot, edit_count):
    if is_bot:
        return "bot"
    if name.startswith("~2"):
        return "temp"
    if edit_count is not None and edit_count < NEW_USER_EDITS:
        return "new"
    return "registered"


def parse_event(event):
    """Return ("edit", row), ("patrol", rev id) or None for events we ignore."""
    # Canary events are test messages that Wikimedia asks clients to discard.
    if event.get("meta", {}).get("domain") == "canary":
        return None
    if event.get("wiki") != "wikidatawiki" or event.get("namespace") != 0:
        return None

    if event.get("type") == "log":
        params = event.get("log_params")
        if event.get("log_type") == "patrol" and isinstance(params, dict):
            return "patrol", int(params["curid"])
        return None

    if event.get("type") not in ("edit", "new"):
        return None

    comment = event.get("comment") or ""
    prop = _PROPERTY.search(comment)
    tool, batch = find_tool(comment)
    length = event.get("length") or {}
    return "edit", {
        "rev_id": event["revision"]["new"],
        "old_rev_id": event["revision"].get("old"),
        "item": event["title"],
        "ts": utc(event["timestamp"]),
        "user": event["user"],
        "user_kind": user_kind(event["user"], event["bot"], None),
        "user_edits": None,
        "user_since": None,
        "is_new_item": event["type"] == "new",
        # The field is missing only where patrolling does not apply.
        "patrolled": event.get("patrolled", True),
        "reverted": False,
        "comment": comment,
        "action": find_action(comment),
        "property": prop[1] if prop else None,
        "tool": tool,
        "batch": batch,
        "size_diff": (length.get("new") or 0) - (length.get("old") or 0),
        "label": None,
        "description": None,
        "lat": None,
        "lon": None,
        "risk": None,
        "complete": False,
        "countries": None,
        "languages": join(find_languages(comment)),
        "flags": None,
        "moved_km": None,
    }
