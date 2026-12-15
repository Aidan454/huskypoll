# AGENTS.md

Guide for coding agents (and new teammates) working on HuskyPoll, a live
classroom polling site for UConn. Read this before changing code. Instructors
run polls in lecture, students answer with a code or QR image, and the
participation grades are exported as a CSV for HuskyCT.

## Stack

- **Backend:** Python 3.11+ (3.13 in Docker), FastAPI, SQLAlchemy 2, Alembic, SQLite. In `backend/`.
- **Frontend:** React 19, React Router, Vite, plain CSS. No TypeScript. In `frontend/`.
- **Deploy:** one Docker container serving the built pages and the API, at
  http://huskypoll.cse.uconn.edu.

## Layout

```
AGENTS.md               this guide
backend/
  app/
    main.py, app.py     entry point (uvicorn app.main:app) and app factory
    config.py           every setting, from HUSKYPOLL_* environment variables
    deps.py             DB session per request, current user, permission checks
    live.py             WebSocket hub for live updates (in-process)
    schemas.py          request/response models (shown at /api/docs)
    serializers.py      rows -> responses; hides answer keys from students
    site.py             path-prefix handling; serves frontend/dist on the server
    routers/            auth, users, courses, questions, polls
    database/
      models.py         the tables: single source of truth for the schema
      triggers.py       triggers and views (rules a CHECK can't express)
      services.py       business logic the routers call
      roster.py, export.py, seed.py
      __main__.py       CLI: python -m app.database <command>
  migrations/versions/  Alembic migrations
  schema.sql            generated from models; do not edit by hand
  tests/                test_database.py, test_api.py
  scripts/              demo_tour.py, simulate_lecture.py
frontend/src/
  App.jsx               all routes
  api.js, config.js, live.js   API client, base paths, WebSocket helper
  hooks.js, format.js   useApi/useAction/useAuth, role helpers, formatting
  components/           shared UI (ui.jsx, PollParts.jsx, QuestionEditor.jsx, ...)
  pages/                top-level pages; pages/course/ has the course tabs
compose.yml             local development (two containers, hot reload)
compose.demo.yml        overlay used by scripts/demo.sh
compose.server.yml      the server (one container, CAS login only)
Dockerfile.server       builds frontend + backend into one image
```

## Run it locally

From the repository root, with Docker running:

```bash
docker compose up -d --build        # frontend http://localhost:5173, API http://localhost:8000/api
docker compose logs -f backend      # logs
./scripts/demo.sh                   # same, with a seeded demo course in a separate DB
```

Local compose turns on the **developer login** (`HUSKYPOLL_DEV_LOGIN=1`), so the
login page lets you pick any NetID and role. Demo logins: `prf00001`
(instructor), `tas00001` (TA), `adm00001` (admin), `ccb23028` (student).
Backend and frontend code reload on save. The local database is
`backend/data/huskypoll.db` (not committed).

Without Docker: see `backend/README.md` ("Run it (with the frontend)").

## Test and lint

Run these before every push; CI runs the same checks on pushes and PRs to `main`
and `develop`.

```bash
cd backend && pip install -r requirements.txt ruff
python -m pytest -q                 # database + API tests
ruff check .

cd frontend && npm ci
npm run lint
npm run build
```

There are no frontend tests yet. Backend tests use a temporary SQLite file and
the dev login, so they need no services.

## The server

```bash
cp .env.server.example .env         # fill in HUSKYPOLL_SECRET_KEY
docker compose -f compose.server.yml up -d --build      # also how you deploy new code
docker compose -f compose.server.yml exec huskypoll python -m app.database set-role <netid> admin
docker compose -f compose.server.yml logs -f
```

- Login on the server is **UConn CAS only**. The dev login is off and must stay
  off (`HUSKYPOLL_DEV_LOGIN: "0"`): with it on, anyone can log in as anyone.
- The database and uploaded images live in the `huskypoll-data` Docker volume.
  Never run `docker compose -f compose.server.yml down -v`; `-v` deletes it.
- Migrations run automatically when the container starts.
- Run exactly **one** server process. Don't add uvicorn `--workers`: SQLite has
  one writer and live updates are delivered inside that one process.

## Making changes

### Database schema

1. Change `backend/app/database/models.py` (and `triggers.py` if needed).
2. Add a migration in `backend/migrations/versions/` (from `backend/`:
   `alembic revision --autogenerate -m "short description"`, then check the file
   by hand; `env.py` already uses batch mode, which SQLite needs for column changes).
3. Regenerate `schema.sql`: `python -m app.database schema > schema.sql`.
4. Add tests in `tests/test_database.py`.

### API

- Put logic in `app/database/services.py`; keep routers thin. Raise
  `HuskyPollError` for user-facing errors.
- Check permissions with the helpers in `app/deps.py`. What someone may do in a
  course depends on their role **in that course**, not only their account role.
- Never send answer keys, explanations or correctness to students before a poll
  closes; go through `serializers.py`.
- Store times in UTC and return timezone-aware datetimes.
- Add API tests in `tests/test_api.py`.

### Frontend

- Call the API only through `src/api.js` (it sends cookies and throws
  `ApiError`). Use `src/live.js` for WebSockets.
- Never hard-code `/` or a domain. The site can run under a path prefix (e.g.
  `/cse1010`); use `BASE_PATH`/`pagePath()` from `src/config.js` and the URLs the
  API returns (`join_url`, image `url`).
- Add new pages as routes in `src/App.jsx`. Use the shared pieces in
  `components/ui.jsx` and the hooks in `hooks.js`.
- Style with the CSS variables in `index.css` so the light/dark theme works.

### Conventions

- Match the style of the file you're in. Python: ruff config in
  `backend/ruff.toml`. JS: ESLint config in `frontend/eslint.config.js`.
- Keep docs in step with the code: the root `README.md`, `backend/README.md`
  (its API table lists every endpoint), and this file.
- UI follows the UConn brand (brand.uconn.edu): navy `#000E2F`, grey `#7C878E`,
  white, and Royal Blue `#013ECD` as an accent only. Text must meet 4.5:1
  contrast. The colors are CSS variables in `index.css`; don't add new hex values.
- Branch from `main` and open a pull request; CI must pass.

## How the main features work

- **NetIDs** are stored lowercase (a CHECK constraint enforces it) and every
  lookup ignores case, so a StudentAdmin `ABC12345` and a CAS login `abc12345`
  are the same user. Pages and the grade CSV show NetIDs in UPPERCASE. Emails
  are stored lowercase. Normalize through `services.normalize_net_id`, never by hand.
- **Roster import** (`database/roster.py`) takes the StudentAdmin roster as .xlsx
  or .csv (`NetID, Email`, or `ID, Name, ...`). New students are added. Students
  on the roster but missing from the file come back as `missing`; nobody is
  dropped until the instructor picks them (`POST /courses/{id}/roster/drop`).
  Dropping keeps past answers, and re-adding restores the student.
- **Polls** go draft -> open -> closed. A closed poll can be reopened
  (`services.reopen_poll`): earlier answers stay, students can change them, and
  the answer key is hidden again until it closes. Only closed polls count toward
  grades. Every poll belongs to a lecture (`lecture_sessions`); the Lectures tab
  can open a poll in a chosen lecture, otherwise today's lecture is used.
- **Timed polls** default to one minute (`duration_seconds=60`; the UI asks for
  minutes and pre-fills 1). Pass `duration_seconds=null` for no timer;
  `closes_at` is then the deadline. `app/timers.py` closes expired polls once a
  second and broadcasts `poll_closed` with `reason: "timeout"`; students' answers
  after that are refused, and instructor views close the poll without a modal.
  Adding time (`services.extend_poll`, `POST /polls/{id}/extend`) reopens a poll
  that already closed and counts the added time from now; instructor views show a
  "+30 sec" button next to the countdown. `seconds_remaining` is computed on the
  server and sent with the poll so browsers never compare clocks.
- **Participation export** (`database/export.py`) has one column per lecture date
  with a closed poll (`W1-01-20-PART`), 100 if the student answered any poll that
  day, else 0. Pass `section` (from the active `enrollments.section`) to limit
  the CSV to one section; matching ignores case. Each download is logged in
  `event_log` with its dates and section, and
  `GET /courses/{id}/participation/sessions` returns each date's `exported_at`
  (for the requested section), so the export dialog leaves already-exported
  dates unticked. `GET /courses/{id}/participation/sections` lists the section
  choices. The student History "Correct answers" stat counts correct answers
  from `v_poll_scores`; it is informational and does not affect points or the
  CSV. The student History "Daily participation" stat counts lecture dates with
  at least one closed poll and how many of those dates the student answered at
  least one poll, matching the CSV.
- **Course text size** (`courses.text_size`, percent: 100 (default), 125, 150
  or 200) is set under Settings. It zooms the course pages and poll pages
  for instructors and TAs only (`src/textSize.js` adds `data-text-size`;
  `index.css` sets `zoom` and `--ui-scale`); students always see 100%. Sizes in
  `vw`/`vh` inside course pages divide by `var(--ui-scale, 1)` so modals still
  fit the window. Phones cap it at 125%.
- **Event log** (`event_log`) records logins, poll open/close/reopen, answers,
  imports, drops and exports. Instructors see it on the Activity tab.

## Gotchas

- **Folder names are lowercase:** `backend/`, `frontend/`, `app/database/`.
  The repo used to have `Backend/` and `Database/`. Windows and macOS ignore case,
  so an old checkout can keep a capital `Backend` folder or git can show
  confusing renames. Always use the lowercase paths; if you see `Backend/`, fix
  it with `git mv` in two steps (`Backend` -> `tmp` -> `backend`).
  `backend/DOCKER.md` is an older doc and may still mention old paths.
- **Secrets:** the server's settings are in `.env` at the repo root, which is
  git-ignored. Never commit it or put a real `HUSKYPOLL_SECRET_KEY` in any
  compose file. `compose.yml` uses a fixed dev-only key on purpose.
- **Dev login is local only.** If a feature only works through
  `/api/auth/dev-login`, it doesn't work on the server.
- **Local data files belong to the container.** To reset the local database,
  delete it through a container:
  `docker compose run --rm backend sh -c 'rm -f /data/huskypoll.db*'`.
- **After pulling a new migration locally:** `docker compose restart backend`.
- **Unused files.** `pages/Polls.jsx`, `pages/InstructorHome.jsx`,
  `pages/StudentHome.jsx`, `components/Header/`, `components/LoginCard/`,
  `components/PollCard/`, `components/ToggleButton/`, `components/Courses/` and
  `components/BackendStatus.jsx` are early prototypes not used by any route.
  Some import CSS files that aren't in the repo, so importing them breaks the
  build. Don't build on them; the live pages are the ones in `App.jsx`.
- **Microsoft sign-in doesn't exist yet.** Only CAS is coded.
- **Line endings.** The Windows checkout uses CRLF (`core.autocrlf`). Tools
  running outside Windows git should pass `-c core.autocrlf=true`, or `git status`
  shows every file as changed.
- **Known lint:** ruff flags `DTZ011` (`date.today()`) in `services.py` and
  `scripts/demo_tour.py` on `main`. It isn't from new code; leave it unless you're
  fixing it on purpose.

## Lecture Q&A

Questions require a lecture session and current course membership. Both students and instructors may post/reply. Use `/sessions/{session_id}/qa` and include `session_id` in `qa_changed` events. Archived courses are read-only; block lecture deletion if Q&A exists. Preserve legacy posts/replies during migrations. Lecture Q&A is a hidden feature for now: keep it out of the course UI, keep students on a course view with only Polls and History (no Lectures tab), and redirect students who visit the lectures URL.

Roster uploads support `preview=true` on the import endpoint. Preview must remain read-only. Confirmation revalidates all rows and skips duplicates; malformed/conflicting identifiers are skipped and reported. Never drop missing students as part of the preview UI.

## Question library

`/library` aggregates accessible bank questions; retain existing collections and course sharing. Tags live on questions and are hidden from student poll payloads while answers are hidden. Save-to-bank (the **Save to bank** button in a course's All polls list, hidden once the question is in a bank or copied into your personal one) must copy, never move or edit a poll question. Archive v1 uses ZIP + JSON and images; validate bounded entries before writes, never extract uploaded paths, and never overwrite questions by tag. The additive tags migration is `a2b3c4d5e6f7`.

## Instructor interface modes

`components/instructor/` owns the per-account, per-tab Lecture/Editing UI preference. Default to Editing. Only instructor/TA accounts use it; admins and students retain the existing UI. This is not authorization: keep backend membership and role checks unchanged. Switch without navigation or poll mutations, preserve mounted forms, and hide all management entry points (including direct bank/course management URLs) in Lecture Mode. Reuse QuickPoll/OpenFromBank and the shared poll display. Lecture selection stays accessible; lecture CRUD and answer-key edits belong to Editing Mode.
