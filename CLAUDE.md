# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

A small, locally-hosted habit tracker that runs on a home server. Flask backend, SQLite storage, a single vanilla-JS page with hand-written CSS. No build step, no linter, no frontend dependencies.

## Running

On the home server it runs in Docker:

```bash
docker compose up -d --build   # rebuild and restart after code changes
docker compose logs -f
```

For local development:

```bash
./setup.sh              # creates venv/ and installs requirements.txt
source venv/bin/activate
python app.py
```

Serves on port 5000 on all interfaces either way.

- In Docker the app runs under gunicorn (one worker, four threads) as uid 1000, with `restart: unless-stopped`.
- The Docker database is `./data/data.db` on the host (bind-mounted to `/data`). Local development uses `data.db` in the working directory instead. Both are gitignored.
- `.env` settings for compose: `HABIT_BIND` (address to publish the port on, default `0.0.0.0`), `HABIT_UID` / `HABIT_GID` (default 1000; must own `./data`).
- App env vars: `DB_PATH`, `BACKUP_DIR` (default `backups/` next to the database), `BACKUP_KEEP` (daily backups to keep, default 14, 0 disables).

## Tests

```bash
pip install pytest
pytest
```

`tests/test_app.py` covers the API, the schema migrations, and backups.

```bash
tests/e2e/run.sh             # browser checks, all five scripts
tests/e2e/run.sh layout.py   # just one
```

The browser checks run Playwright in Docker against a throwaway instance on `127.0.0.1:5001`, so they need Docker but nothing installed on the host, and never touch the live container or its data. The first run downloads a browser image of about 2 GB. `core.py` covers the ledger and the statistics (seeded history with hand-worked expected numbers); `day.py` covers ratings, notes, task undo, editing lists in place (reorder, rename, delete, add), areas, people, the Full record and pressing a past day; `try.py` covers To try; `layout.py` covers colour, the theme toggle and phone widths; `fit.py` covers the one-screen layout (no page scroll, lists scrolling in their boxes, a crowded tracker), panels and the empty page. The clock is faked to 22:30 on 11 Oct 2026 in Toronto, a time when the UTC date is already the next day.

## Layout

- `app.py` — the whole backend: schema, migration, backups, and all routes.
- `templates/index.html` — the single page: the sheet (everything on one screen, no tabs) and the `<dialog>` panels that open beside it.
- `static/script.js` — all frontend logic: date helpers, statistics, rendering, and fitting the sheet to the window.
- `static/style.css` — all styling. Colours and fonts are CSS variables at the top. The dark values are listed twice on purpose: once for a device that asks for dark, once for `data-theme="dark"` set by the toggle. Change both together.
- `static/fonts/` — Fraunces, IBM Plex Sans 500 and IBM Plex Mono 500, served locally so the page works without internet. (The italic Fraunces file is no longer used.)

## The page

There are no tabs. The sheet holds everything, top to bottom:

- **The day**: date, count, previous / next day. Every tick, rating and note applies to the day on screen.
- **The ledger** (`renderLedger`): one row per habit with its days across, its rate, change, streak and best, and a tick. Under it, all habits together and the day ratings in the same columns. The period buttons (7D to All) set the columns: days when they fit, otherwise weeks, otherwise months (`ledgerColumns`). Pressing a square only shows that day; it never changes anything. The column headings sort, and a third press returns to the owner's order.
- **The day, People, Days since, To try**: the things to fill in.
- **Record**: one line under the day (completion for the period); figures, weekdays, areas and recent notes are in the Full record panel.

Editing and the longer records are in panels (`PANELS`, `openPanel`): habits, people, tasks, try, notes, record. Reordering, renaming, deleting and areas exist only in the panels. `#error` and `#tip` are moved into an open panel because a modal dialog covers the rest of the page. Old `#/record` and `#/try` bookmarks open the matching panel.

- **Layout** (`fitSheet`): from 760px wide the page fills the window and never scrolls; the habits and each list scroll inside their own box (`markOverflow` adds the bottom fade). `fitLists` shares the right column so short lists keep every row and the longest scroll. Below 760px it is one scrolling column.
- **Editing in place** (`EDIT_SECTIONS`, `renderEditList`, `startAdding`): the pencil beside a heading turns that list into boxes; ✓ or Escape finishes; More opens the list's panel.
- **Light / dark**: with `SUN_LATITUDE` / `SUN_LONGITUDE` in `.env` (git-ignored; never commit the owner's location) it is light from sunrise to sunset and dark otherwise, and the toggle overrides that until the next sunrise or sunset. Without them it follows the device and the toggle pins a choice. The sun maths and `pickTheme()` are in the inline script in `<head>` so the theme is set before first paint; `script.js` re-applies it every minute and on waking.
- **To try** deliberately does not recommend things; the owner fills it in. Text containing a web link is split into a title and a link.

## Design

**Read `DESIGN.md` before changing anything the user sees.** It holds the colour roles, type scale, reusable components, behaviour rules and phone requirements. In short: a printed-ledger look (paper, ink, hairline rules, slightly rounded corners, no italics, Fraunces for content plus IBM Plex Sans labels); Prussian blue for what is done, chosen or current; vermilion kept rare; red / yellow / green only for the day rating; no cards, shadows, gradients, emoji, new colours or anything loaded from the internet.

After a UI change, run `tests/e2e/run.sh` and look at the screenshots it saves in `tests/e2e/shots/`.

## API

| Route | Methods | Notes |
| --- | --- | --- |
| `/` | GET | Renders the page |
| `/habits` | GET, POST | GET returns `[{id, name, created, done: ["YYYY-MM-DD", ...]}]`; POST takes `name` and the browser's local date as `created` |
| `/habits/<id>` | PATCH, DELETE | PATCH takes `name` and/or `area` (`body`, `mind`, `people`, `learning` or null) |
| `/habits/order` | PUT | Body `{ids: [...]}` with every habit id once, in display order |
| `/habits/<id>/history/<date>` | PUT | Body `{done: true\|false}`; idempotent |
| `/tasks` | GET, POST | "Days since" items of both kinds: `{id, name, last_done, kind, log: [dates]}`. `kind` is `task` (default) or `person`; the page splits them into two lists |
| `/tasks/<id>` | PATCH, DELETE | PATCH takes `name` and/or `last_done` (date or null); a date is also added to the log |
| `/tasks/<id>/log/<date>` | DELETE | Undo: removes that day from the log; `last_done` falls back to the previous entry |
| `/tries` | GET, POST | Things to try: `{id, title, kind, link, created, done, rating, note}`. POST takes `title` (a link inside it is pulled out), optional `kind` and `created` |
| `/tries/<id>` | PATCH, DELETE | PATCH takes any of `title`, `kind`, `link`, `done` (date or null), `rating`, `note` |
| `/days` | GET | `[{date, rating, note}]` for every day that has either |
| `/days/<date>` | PUT | Body may carry `rating` (1 bad, 2 okay, 3 good, null clears) and/or `note`; the field left out is kept |

Errors come back as `{error: "..."}` with 400 / 404 / 409, and the page shows that message.

## Data model

- `habits(id, name UNIQUE, created, position, area)` — `created` is the first day the habit counts from; `position` is the display order; `area` is one of `AREAS` in `app.py` or NULL
- `habit_history(habit_id -> habits.id ON DELETE CASCADE, date, PRIMARY KEY(habit_id, date))` — a row means "done that day"; unchecking deletes the row.
- `tasks(id, name, last_done, kind, UNIQUE(kind, name))` — tasks and people share this table and all its routes; only the wording differs (`KINDS` in `app.py`, `SINCE_LISTS` in `script.js`)
- `task_log(task_id -> tasks.id ON DELETE CASCADE, date, PRIMARY KEY(task_id, date))` — every day a task was done
- `tries(id, title, kind, link, created, done, rating, note)` — `done` is NULL until it has been tried; `kind` is one of `TRY_KINDS` or NULL; only http(s) links are stored
- `days(date PRIMARY KEY, rating, note)` — a row exists only while the day has a rating or a note
- `PRAGMA user_version` holds the schema version (currently 5). The app refuses to start on a database newer than its code, so deploying an older commit after a migration needs a restore from `backups/` first. Older databases are migrated step by step on startup, each step after saving a copy to `backups/data-pre-migration-v<N>.db`. Add new schema changes as a new `migrate_vN` step rather than editing the existing ones.

## Things to know before changing code

- Always go through the `db()` context manager: it turns on `PRAGMA foreign_keys`, which SQLite needs per connection for the cascade delete to work.
- `init_db()` and the backup thread start at import time, so set `DB_PATH` before importing `app` (see `load_app` in the tests).
- All dates are the browser's local calendar date, built with `localDateString()`. Do not use `toISOString()` for dates: it gives the UTC date.
- All statistics (streaks, rates, the chart series) are computed in the browser from the full `done` lists, because only the browser knows the viewer's "today". A habit's rate only counts days since it started (`habitStart`), so new habits aren't penalised for days before they existed.
- Ticking a habit updates its row, the summary rows and the record in place and then saves; it only re-fetches if the save fails. A full re-render there would kill the tick animation.
- The day's note saves 700 ms after typing stops, and immediately on leaving the box, changing day, or closing the page. `renderDayEntry` never overwrites the box while it has focus or an unsaved edit.
- Build DOM with `createElement` / `textContent`, never `innerHTML` with user-entered names.
- Backups are same-disk copies in `data/backups/`: they protect against a bad migration or accidental deletion, not against losing the disk.
- There is no auth.
