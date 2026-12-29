# Wikidata Recent Changes: rebuild plan

## Goal

A tool where a patroller can see Wikidata edits as they happen, find the ones that need checking, understand who made them, and act on them without leaving the page. The map stays central, and **no country boundaries are drawn anywhere**.

## What the numbers say

Sampled from the Wikimedia stream at 02:00, 08:00, 14:00 and 20:00 UTC on 26 December 2026, about 25 minutes of traffic in total. It is one holiday-season day, so treat the figures as estimates.

| Measure | Result | What it means |
|---|---|---|
| Item edits | about 690 a minute (584 to 984), roughly 1 million a day | Browsers cannot look up each edit; a server must do it once for everyone |
| Unpatrolled edits | about 4.5 a minute, roughly 6,500 a day | The real patrol queue is under 1% of traffic, so it can be scored and shown in full |
| Items with coordinates | 5 of 50 in a small check | The map needs a list beside it |

**Design consequence:** the default view is the unpatrolled queue, not the firehose. "All edits" is a second view.

## Architecture

```
Wikimedia recentchange stream
        |
   [ingester]  one continuous Toolforge job
        |      filter -> batch lookups -> score -> detect problems
     ToolsDB   recent edits, users, hourly totals
        |
     [web]     API, live updates, OAuth login, serves the frontend
        |
     Browser   list + map + detail panel
```

| Part | Choice | Why |
|---|---|---|
| Backend | Python, FastAPI | One language for both jobs; supported by Toolforge builds |
| Database | ToolsDB (MariaDB) | Provided by Toolforge; suggested ceiling is 25 GB |
| Live updates | Server-sent events; the web job reads new rows once every 2 seconds and shares them with all browsers | Avoids needing Redis |
| Frontend | Vue with Codex, built by Vite | Codex is Wikimedia's own design system, so it looks familiar and handles accessibility and right-to-left text |
| Map | Leaflet with the existing `openstreetmap.bzh` tiles | Keeps the boundary-free look |
| Risk score | `revertrisk-wikidata` on Lift Wing | ORES is deprecated. Cloud Services clients are listed at 200 requests a second |

### Data for each edit

1. **Stream:** item, user, comment, size change, bot flag, patrolled flag. Discard canary events, and save the last event ID so that restarts resume without gaps.
2. **Batched lookups, 50 at a time:** coordinates and labels for all items; edit count, registration date and groups for users, cached.
3. **Country:** read from the item's own statements (`P17`, else `P27`, else `P495`), for unpatrolled edits and items with coordinates. No border polygons are used, so the tool never takes a position on disputed areas.
4. **Risk score:** unpatrolled edits first, then edits to items with coordinates.
5. **Diff:** fetched only when someone opens an edit.

### Storage

| Data | Keep for |
|---|---|
| All edits, compact row | 7 days |
| Unpatrolled, high-risk or reverted edits | 90 days |
| Hourly totals by country, property and edit type | Permanently |

At an assumed 300 to 500 bytes a row, 7 days of all edits is about 2 to 4 GB. Measure this in phase 1.

## Screens

**Patrol (default).** Edit list on the left, map in the middle, detail panel on the right. Selecting an edit in one highlights it in the others. The panel shows the diff, risk score, editor details and links. Popups never open by themselves.

**User.** Edits over time, top properties, revert rate, areas edited, recent edits.

**Item.** Recent history, editors involved, and an old-to-new line if coordinates moved.

**Trends.** Edits a minute, active areas, most-edited items and properties, sudden spikes.

**Areas.** Saved views, beginning with **India**, then other countries, drawn areas, SPARQL queries and WikiProjects.

Filters work on every screen: risk, patrol status, user type, bot, edit type, property, country, language and batch tool. They are stored in the URL so views can be shared.

### Map rules
- Boundary-free tiles, and no border overlays of any kind.
- Colour shows risk, using a colour-blind-safe scale plus shape, with a legend.
- Markers cluster when zoomed out, with a heatmap as an option.
- If the tile server is down, markers still show on a plain background.

## Automatic flags

| Flag | Rule to begin with |
|---|---|
| Coordinates moved far | More than 50 km |
| Coordinates removed | `P625` deleted. The last known position is used, so the edit still appears on the map |
| Label or description blanked | Removed with nothing in its place |
| Sitelink removed | Any, unless part of a merge |
| Possible edit war | 3 or more reverts on an item in 24 hours |
| Burst from a new account | More than 20 edits in 10 minutes |

These thresholds are guesses. Tune them against edits that were really reverted.

As built in phase 2:
- An experienced editor's own reverts are not flagged for what they put back, and undoing your own edit does not count towards an edit war.
- A sitelink that goes because its article was deleted is not flagged.
- Of 1,000 unpatrolled edits from the night of 26 to 27 December 2026, 4 were flagged and 1 had been reverted, which is too few to tune with. Repeat this after a few weeks of data.

## Login and actions

OAuth 2, always acting as the logged-in person and within their own rights.

| Action | Who can use it on Wikidata today |
|---|---|
| Mark patrolled | Autoconfirmed users and above |
| Undo | Anyone who can edit the item |
| Rollback | Rollbackers, administrators, Wikidata staff |
| Warn user | Anyone who can edit the talk page |

Register one OAuth 2 app on [Meta-Wiki](https://meta.wikimedia.org/wiki/Special:OAuthConsumerRegistration/propose), not on Wikidata. Grants, checked against [Wikidata's list](https://www.wikidata.org/wiki/Special:ListGrants) on 27 December 2026:

| Grant | Needed for |
|---|---|
| Basic rights (`basic`) | Always included |
| Patrol changes to pages (`patrol`) | Mark patrolled |
| Rollback changes to pages (`rollback`) | Rollback |
| Edit existing pages (`editpage`) | Undo, and warnings on an existing talk page |
| Create, edit, and move pages (`createeditmovepage`) | Warnings to users who have no talk page yet |

The last grant is broad. Leave it out at first, and link to the talk page when it doesn't exist.

- Tokens are encrypted in the database and never sent to the browser.
- Every action needs CSRF protection, a fresh check that the edit is still the latest, and an edit summary naming the tool.
- Undo, rollback and warnings ask for confirmation. There are no bulk reverts in the first release.
- Others can only use the login after an OAuth administrator approves the app, so **apply at the start of phase 3**.

## Phases

Each phase can be released by itself.

### Phase 0: make the current page safe
Escape labels (the XSS hole) and remove the broken reconnect handler. The current page stays online until phase 1 replaces it.
**Done when:** a label containing HTML shows as plain text, and the page survives a disconnect.

### Phase 1: foundation
Repo restructure, ingester, database, API, and the Patrol screen with list, map, detail panel, working diffs, scores and basic filters.
**Done when:** it runs 72 hours without gaps, new edits appear within 10 seconds, and a normal session produces no rate-limit errors.

### Phase 2: patrol quality
Automatic flags, batch grouping, India view, all filters, shareable links, clustering, keyboard shortcuts.
**Done when:** 3 to 5 active patrollers have used it and their main problems are fixed.

### Phase 3: login and actions
OAuth, patrol, undo, rollback, warn, "being reviewed" and "already reverted" markers.
**Done when:** each action is tested on test.wikidata.org and a security review is complete.

### Phase 4: analysis
User, Item and Trends screens, replay, custom areas, CSV export, translations through translatewiki.net.
**Done when:** a user's last 7 days load in under 2 seconds.

## Repo layout

```
backend/ingester/   stream, lookups, scoring, flags
backend/web/        API, live updates, OAuth
backend/tests/      includes recorded stream samples
frontend/           Vue app
migrations/         database changes
package.json        at the root, so Toolforge also builds the frontend
requirements.txt
Procfile            web and ingester
```

Remove `html/v2` and `uwsgi.ini`. Replace the GitHub Pages workflow with one that runs the tests, because the new tool needs a server.

## To check early

| Question | Why it matters | When |
|---|---|---|
| Can `action=edit` with `undo` revert a Wikidata item edit? | If not, undo needs another method | Before phase 3 |
| Is there a reliable signal when an edit is patrolled or reverted elsewhere? | Needed for the "already handled" markers | Phase 1 |
| What are the exact Toolforge job limits? | I read 3 continuous jobs and 4 GB a job from a summary, not the original text. The plan uses 2 jobs | Phase 1 |

## Risks

- **Map tiles come from outside Wikimedia.** Toolforge advises against this because visitors' IP addresses reach another server. This is an accepted trade-off for a boundary-free map. Say so in a short privacy note, and ask the tile operator whether this use is fine. With their agreement, tiles could later pass through the tool's own server.
- **Location privacy.** Show where the *item* is, never where the editor is.
- **Wrongly accusing people.** Label scores "likely to be reverted", not "vandalism".
- **ToolsDB has no offline backups.** Export the hourly totals weekly.
- **Few maintainers.** Keep to two processes and one database, and document deployment.

## Decisions needed

1. Who has maintainer access to the `wdrecentchanges` tool and can deploy?
2. Is Python and Vue comfortable for you and Athul to maintain?
3. Should the India view include items without coordinates, such as people and films? That means looking up statements for far more items. The plan assumes **no** at first.
