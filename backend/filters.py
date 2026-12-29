"""One set of filters, used both for database queries and for live updates."""

from dataclasses import dataclass
from typing import Literal, Optional

from fastapi import Query
from sqlalchemy import or_

from .db import edits

UserKind = Literal["temp", "new", "registered", "bot"]
Flag = Literal["any", "moved", "coordinates-removed", "blanked", "sitelink-removed", "edit-war", "burst"]
EditType = Literal["statements", "terms", "sitelinks", "items", "reverts"]

# Edit types, by how their action names begin.
ACTIONS = {
    "statements": ("wbcreateclaim", "wbsetclaim", "wbremoveclaims", "wbsetreference",
                   "wbremovereferences", "wbsetqualifier", "wbremovequalifiers",
                   "wbeditentity-statements"),
    "terms": ("wbsetlabel", "wbsetdescription", "wbsetaliases", "wbeditentity-update-languages"),
    "sitelinks": ("wbsetsitelink", "clientsitelink", "wblinktitles-connect"),
    "items": ("wbeditentity-create", "wbmergeitems", "wbcreateredirect", "wblinktitles-create"),
    "reverts": ("undo", "restore", "rollback"),
}
# Filters that must equal the column of the same name.
SAME = ("user_kind", "user", "item", "property", "tool", "batch")


@dataclass
class Filters:
    patrolled: Optional[bool] = None
    bots: bool = False
    located: bool = False
    hide_reverted: bool = False
    hide_tools: bool = False
    min_risk: Optional[float] = Query(None, ge=0, le=1)
    user_kind: Optional[UserKind] = None
    user: Optional[str] = Query(None, max_length=255)
    item: Optional[str] = Query(None, pattern=r"^Q\d+$")
    property: Optional[str] = Query(None, pattern=r"^P\d+$")
    tool: Optional[str] = Query(None, max_length=32)
    batch: Optional[str] = Query(None, max_length=64)
    type: Optional[EditType] = None
    flag: Optional[Flag] = None
    country: Optional[str] = Query(None, pattern=r"^Q\d{1,12}$")
    language: Optional[str] = Query(None, pattern=r"^[a-z]{2,}(-[a-z0-9]+)*$", max_length=24)

    def _lists(self):
        """(column, value) pairs to find in columns that hold lists."""
        pairs = (("countries", self.country), ("languages", self.language),
                 ("flags", None if self.flag == "any" else self.flag))
        return [(column, value) for column, value in pairs if value]

    def tag(self):
        """The best tag to start a search from, if any. It only makes sql() faster."""
        if self.country:
            return self.country
        if self.flag:
            return f"flag:{self.flag}"
        # The queue is short, so searching it directly beats a list of every edit in English.
        return f"lang:{self.language}" if self.language and self.patrolled is not False else None

    def sql(self):
        c = edits.c
        where = []
        if self.patrolled is not None:
            where.append(c.patrolled.is_(self.patrolled))
        if not self.bots and self.user_kind != "bot":
            where.append(c.user_kind != "bot")
        if self.located:
            where.append(c.lat.is_not(None))
        if self.hide_reverted:
            where.append(c.reverted.is_(False))
        if self.hide_tools:
            where.append(c.tool.is_(None))
        if self.min_risk is not None:
            where.append(c.risk >= self.min_risk)
        if self.type:
            where.append(or_(*(c.action.startswith(a) for a in ACTIONS[self.type])))
        if self.flag == "any":
            where.append(c.flags.is_not(None))
        for name, value in self._lists():
            where.append(c[name].like(f"% {value} %"))
        for name in SAME:
            if (value := getattr(self, name)) is not None:
                where.append(c[name] == value)
        return where

    def matches(self, row):
        """The same rules as sql(), for one row already in memory."""
        return (
            (self.patrolled is None or row["patrolled"] == self.patrolled)
            and (self.bots or self.user_kind == "bot" or row["user_kind"] != "bot")
            and (not self.located or row["lat"] is not None)
            and (not self.hide_reverted or not row["reverted"])
            and (not self.hide_tools or row["tool"] is None)
            and (self.min_risk is None
                 or (row["risk"] is not None and row["risk"] >= self.min_risk))
            and (not self.type or row["action"].startswith(ACTIONS[self.type]))
            and (self.flag != "any" or row["flags"] is not None)
            and all(f" {value} " in (row[name] or "") for name, value in self._lists())
            and all(
                getattr(self, name) is None or row[name] == getattr(self, name)
                for name in SAME
            )
        )
