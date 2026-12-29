# Wikidata Recent Changes

See Wikidata edits as they happen, find the ones that need checking, and open their diffs.

**[Open the tool](https://wdrecentchanges.toolforge.org/)**

## What it does

- **Unpatrolled queue:** lists edits nobody has checked yet, and removes them once someone does.
- **Map:** shows edits to items that have coordinates. The map deliberately has no country boundaries.
- **Risk score:** the chance that an edit will be reverted, from Wikimedia's `revertrisk-wikidata` model. It is a hint, not proof of vandalism.
- **Flags:** coordinates moved more than 50 km or removed, labels or descriptions removed, sitelinks removed, repeated reverts, and many quick edits by a new account. A flag says what happened, not that it was wrong.
- **Groups:** edits of one batch, or by one user on one item, are shown together.
- **Details:** the diff, the editor's edit count and join date, and links to Wikidata.
- **Filters:** country, flags, risk, type of user, type of edit, language, user name, item, property, tool, batch, location, bots and reverted edits. Filters are kept in the page address, so you can share a view.
- **Keyboard shortcuts:** press `?` to see them.

Countries come only from the item's own statements: country, else citizenship, else country of origin. They are looked up for unpatrolled edits and for items on the map.

The [plan](docs/plan.md) lists what comes next.

## How it works

| Part | Job |
|---|---|
| `backend/ingester.py` | Reads the Wikimedia stream, looks up details in batches and saves edits |
| `backend/flags.py` | Compares item versions to find flags and countries |
| `backend/web.py` | Serves the site, the API (`/docs`) and live updates |
| `frontend/` | The Vue site, using Wikimedia's Codex design system |

Run **only one ingester** at a time. All edits are kept for 7 days. Unpatrolled, reverted and high-risk edits are kept for 90 days, and hourly totals permanently.

## Run it on your computer

You need Python 3.13 and Node 22 or newer. A local SQLite file is used unless you set `DATABASE_URL`.

```
python -m venv .venv
.venv\Scripts\activate            # Linux and macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
npm install
npm run build
```

Then run these in two terminals and open http://localhost:8000:

```
python -m backend.ingester
```
```
uvicorn backend.web:app
```

While changing the frontend, also run `npm run dev` and use the address it prints.

Tests: `pytest` and `npm test`.

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | ToolsDB on Toolforge, `wdrc.db` elsewhere | Database address |
| `USER_AGENT` | This tool's name and addresses | Wikimedia refuses clients that give no contact, so change this if you run your own copy |
| `KEEP_ALL_DAYS` | 7 | How long to keep every edit |
| `KEEP_REVIEW_DAYS` | 90 | How long to keep edits worth reviewing |

## Put it on Toolforge

1. Log in and switch to the tool:
   ```
   become wdrecentchanges
   ```
2. Once only, create the database. Use the `user` value from `~/replica.my.cnf` in place of `CREDENTIALUSER`, with two underscores after it:
   ```
   mariadb --defaults-file=$HOME/replica.my.cnf -h tools.db.svc.wikimedia.cloud -e "CREATE DATABASE CREDENTIALUSER__wdrc CHARACTER SET utf8mb4"
   ```
3. Build, adding `--ref BRANCH` for a branch other than `main`:
   ```
   toolforge build start https://github.com/WikiProject-India/Wikidata-RC
   ```
4. Start the ingester:
   ```
   toolforge jobs run ingester --command ingester --image tool-wdrecentchanges/tool-wdrecentchanges:latest --continuous
   ```
5. Stop the old site and start the new one:
   ```
   toolforge webservice stop
   toolforge webservice buildservice start --mount=none
   ```

To update later, repeat step 3, then run `toolforge jobs restart ingester` and `toolforge webservice buildservice restart`. The ingester upgrades the database by itself and keeps the data.

If the site says edits are delayed, look at `toolforge jobs logs ingester`.

## Privacy

Map images come from [OpenStreetMap.bzh](https://www.openstreetmap.bzh/), which is outside Wikimedia, so that server can see visitors' IP addresses. The map shows where items are, never where editors are.

## Contributors

- [Jinoy Tom Jacob](https://github.com/gnoeee)
- [Athul R T](https://github.com/athulvis)
