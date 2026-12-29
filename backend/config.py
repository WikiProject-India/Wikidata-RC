"""Settings, all taken from environment variables."""

import os

from sqlalchemy.engine import URL

USER_AGENT = os.environ.get(
    "USER_AGENT",
    "WikidataRC/2.0 (https://wdrecentchanges.toolforge.org/; "
    "https://github.com/WikiProject-India/Wikidata-RC)",
)

# Full edit rows are kept this long; edits worth reviewing are kept longer.
KEEP_ALL_DAYS = int(os.environ.get("KEEP_ALL_DAYS", "7"))
KEEP_REVIEW_DAYS = int(os.environ.get("KEEP_REVIEW_DAYS", "90"))


def database_url():
    """DATABASE_URL if set, else ToolsDB on Toolforge, else a local SQLite file."""
    if url := os.environ.get("DATABASE_URL"):
        return url
    user = os.environ.get("TOOL_TOOLSDB_USER")
    if user:
        return URL.create(
            "mysql+pymysql",
            username=user,
            password=os.environ["TOOL_TOOLSDB_PASSWORD"],
            host="tools.db.svc.wikimedia.cloud",
            database=f"{user}__wdrc",
            query={"charset": "utf8mb4"},
        )
    return "sqlite:///wdrc.db"
