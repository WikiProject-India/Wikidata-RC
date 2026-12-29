"""One set of filters, used both for database queries and for live updates."""

from dataclasses import dataclass
from typing import Literal, Optional

from fastapi import Query

from .db import edits

UserKind = Literal["temp", "new", "registered", "bot"]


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
        for name in ("user_kind", "user", "item", "property"):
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
            and all(
                getattr(self, name) is None or row[name] == getattr(self, name)
                for name in ("user_kind", "user", "item", "property")
            )
        )
