# HuskyPoll backend

The HuskyPoll backend has two parts:

- `app.database` is the SQLite database layer: the schema, the rules the
  database enforces, roster import, the participation grade export and demo data
  (SQLAlchemy 2).
- `app` is the web API the frontend talks to (FastAPI): UConn login,
  courses, rosters, question banks, images, live polls with QR codes and
  real-time updates, students' history and exports.
## Run it (without the frontend)
"run these commands from backend/"

python -m pip install -r requirements.txt
 $env:HUSKYPOLL_DEV_LOGIN="1"
python -m uvicorn app.main:app --reload

## Run it (with the frontend)

The repository has two folders side by side, `frontend/` (React + Vite) and
`backend/` (this backend). For development, run each in its own terminal:

```powershell
# Terminal 1, in backend/   (Mac/Linux: export VAR=value instead of $env:)
pip install -r requirements.txt
$env:HUSKYPOLL_DEV_LOGIN="1"; $env:HUSKYPOLL_SITE_URL="http://localhost:5173"
python -m uvicorn app.main:app --reload

# Terminal 2, in frontend/
npm install
npm run dev
```

Open **http://localhost:5173**. Vite forwards everything under `/api`,
including live updates, to the backend on port 8000. The browser therefore
sees one address, and login cookies work without any cross-site setup.
`HUSKYPOLL_SITE_URL` tells the backend which address people use, so the join
links, QR codes and login redirects it creates point at the frontend.

The API's interactive docs are at **http://localhost:5173/api/docs** (or
http://localhost:8000/api/docs). Every endpoint is listed there and can be
tried in the browser. Log in first with `POST /auth/dev-login`, for example
`{"email": "pat.prof@uconn.edu", "net_id": "prf00001", "role": "instructor"}`.
The database is created on first start.

`HUSKYPOLL_DEV_LOGIN=1` lets anyone log in as anyone, with any role. It's for
development and testing until UConn ITS registers the app for CAS/Entra login,
and must never be turned on for a real course.

## Database tools

```bash

python -m app.database seed-demo --roster samples/studentadmin-template.xlsx   # demo database
python -m app.database init                                                    # or an empty one
python -m pytest -q                                                            # 100 tests (database + API)
```

`huskypoll.db` is created in the current folder. Set `HUSKYPOLL_DB=/path/to/file.db`
or pass `--db` to use another file.

| Command | What it does |
| --- | --- |
| `python -m app.database init` | Create an empty database (and mark it as up to date for Alembic) |
| `python -m app.database seed-demo` | Demo course: CSE 2050, 40 students, 5 questions, 6 closed polls over 3 lectures |
| `python -m app.database import-roster COURSE_ID roster.xlsx [--drop-missing]` | Import a StudentAdmin class roster (.xlsx or .csv); lists students missing from the file |
| `python -m app.database export COURSE_ID out.csv` | Participation CSV: 100 for each lecture the student answered a poll, 0 otherwise |
| `python -m app.database archive-course COURSE_ID --as NETID [--undo]` | Hide a finished course but keep all its data (reversible) |
| `python -m app.database delete-course COURSE_ID --as NETID [--delete-logs]` | Permanently delete a course (owner or admin only; asks you to confirm) |
| `python -m app.database set-role NETID ROLE` | Make someone `admin`, `instructor`, `ta`, `student` or `guest` |
| `python -m app.database users [--role ROLE]` | List accounts and their roles |
| `python -m app.database schema` | Print every CREATE statement (same as `schema.sql`) |
| `python scripts/demo_tour.py` | Guided 14-step tour of every feature, pausing after each step (`--no-pause`, `--keep tour.db`) |
| `python scripts/simulate_lecture.py --students 500` | Load test: 500 students answering one poll |

## Layout

```
app/
  main.py       entry point: uvicorn app.main:app
  app.py        builds the app: settings, middleware, error handling, routers
  site.py       path-prefix handling; serves the built frontend at SITE_URL/
  config.py     settings from environment variables (see below)
  deps.py       database session per request, current user, permission checks
  live.py       WebSocket hub for live updates
  schemas.py    request/response shapes (shown at /docs)
  serializers.py  turns rows into responses; hides answer keys from students
  routers/      auth, courses (+ roster, sessions, exports), questions (+ banks, images), polls
app/database/
  database.py   engine + PRAGMAs (WAL, foreign keys, busy timeout)
  models.py     the 13 tables - the single source of truth for the schema
  triggers.py   triggers and views (rules a CHECK constraint can't express)
  services.py   operations the API calls: login, courses, questions, polls, responses, grading
  roster.py     StudentAdmin .xlsx/.csv import (reports who is missing), pasted NetID/email/ID lists
  export.py     participation grade CSV
  seed.py       demo data
migrations/     Alembic (schema changes after the first release)
schema.sql      generated, read-only view of the schema
tests/          pytest suite (test_database.py, test_api.py)
samples/        StudentAdmin roster template
docs/           huskypoll-schema.drawio (open at app.diagrams.net)
Dockerfile      one-container deployment
```

## API settings

All settings are environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `HUSKYPOLL_SITE_URL` | `http://localhost:8000` | Full address of the site, **including any path prefix**. Pages at `SITE_URL/`, API at `SITE_URL/api` |
| `HUSKYPOLL_FRONTEND_DIST` | none | The built frontend (`frontend/dist`). When set, the backend serves the pages too |
| `HUSKYPOLL_PUBLIC_URL` | `SITE_URL/api` | Full address of the API, only if it isn't `SITE_URL/api` |
| `HUSKYPOLL_FRONTEND_URL` | `SITE_URL` | Full address of the pages, only if they're served somewhere else |
| `HUSKYPOLL_SECRET_KEY` | random at each start | Signs login cookies. Set it in production, or logins reset on restart |
| `HUSKYPOLL_DB` | `huskypoll.db` | Database file |
| `HUSKYPOLL_MEDIA_DIR` | `media` | Folder for uploaded images |
| `HUSKYPOLL_CAS_URL` | `https://login.uconn.edu/cas` | UConn CAS server (confirm with ITS) |
| `HUSKYPOLL_DEV_LOGIN` | `0` | `1` enables `/auth/dev-login`. Never on a real course |
| `HUSKYPOLL_CORS_ORIGINS` | none | Frontend dev server origins if they differ, e.g. `http://localhost:5173` |
| `HUSKYPOLL_ADMIN_NETIDS` | none | NetIDs made admins when they log in |
| `HUSKYPOLL_INSTRUCTOR_NETIDS` | none | NetIDs made (at least) instructors when they log in |
| `HUSKYPOLL_SECURE_COOKIES` | `0` | `1` sends cookies over HTTPS only (set in production) |

## Running under a path, not just a domain

The app never assumes it's at the root of a domain. Put the site's full
address, path included, in `HUSKYPOLL_SITE_URL`:

```
HUSKYPOLL_SITE_URL=https://huskypoll.cse.uconn.edu                  # domain root
HUSKYPOLL_SITE_URL=https://huskypoll.cse.uconn.edu/cse1010          # one course
HUSKYPOLL_SITE_URL=https://huskypoll.cse.uconn.edu/test-version1    # a test copy
```

That gives you:

- **Pages** at `.../cse1010/`.
- **The API** at `.../cse1010/api`, with its docs at `.../cse1010/api/docs`.
- **Everything the server creates uses the prefix:** the login cookie (scoped
  to `/cse1010/api`), the UConn login return address, image links, QR codes and
  join links (`.../cse1010/join/ABCDE`).
- **Either proxy style works.** The reverse proxy may pass the prefix through
  or strip it.
- **Copies are independent.** Several copies can share one domain under
  different paths, each with its own database and logins.

**One frontend build works under every prefix.** Vite builds it with relative
paths. When the backend serves `index.html`, it adds `<base href="/cse1010/">`
and `window.__HUSKYPOLL__ = {basePath, apiBase}`, so nothing is rebuilt per
course. Deep links like `.../cse1010/courses/3` load correctly.

**For the frontend team.** Never hard-code `/` or a domain. The `frontend/src`
helpers already handle this:

| File | Use it for |
| --- | --- |
| `src/config.js` | `API_BASE`, `BASE_PATH` (the router's `basename`), `pagePath('/courses/3')` |
| `src/api.js` | `api.get/post/patch/delete/upload`, `api.me()`, `api.loginUrl(next)`, `api.qrUrl(pollId)`, `api.participationUrl(courseId)`; throws `ApiError` with `.status` and a readable message |
| `src/live.js` | `connectCourse(courseId, onMessage)` for live updates, with automatic reconnect |

- **Use the URLs the API returns as they are.** That means `join_url` (a
  frontend page: build a `/join/:code` route) and image `url`s.
- **Pass `next` relative to the site.** For login, send people to
  `api.loginUrl('/courses/3')`. The `next` path is relative to the site
  (`/courses/3`, not `/cse1010/courses/3`).
- **If you add React Router,** use `<BrowserRouter basename={BASE_PATH}>`.

## API overview

All paths below are relative to the API address (`SITE_URL/api`): `GET /me`
means `https://huskypoll.cse.uconn.edu/cse1010/api/me`. Full details and a
try-it-out page are at `SITE_URL/api/docs`.

| Area | Endpoints |
| --- | --- |
| Login | `GET /auth/login` (UConn CAS), `POST /auth/dev-login`, `POST /auth/logout`, `GET /me` |
| Roles (admins) | `GET /users?q=&role=`, `PATCH /users/{id}/role` |
| Courses | `GET/POST /courses`, `GET/PATCH/DELETE /courses/{id}` (POST and PATCH take `text_size`: 100, 125, 150 or 200 percent), `POST /courses/{id}/archive`, `/unarchive` |
| Instructors | `GET/POST /courses/{id}/instructors`, `DELETE /courses/{id}/instructors/{user_id}` |
| Roster | `GET/POST /courses/{id}/roster`, `POST .../roster/paste`, `POST .../roster/import` (.xlsx or .csv; the reply lists `added` and `missing` students), `POST .../roster/drop` (drop several, e.g. the `missing` list), `DELETE .../roster/{user_id}` |
| Lectures | `GET/POST /courses/{id}/sessions`, `PATCH/DELETE /sessions/{id}` |
| Questions | `GET/POST /banks`, `GET/PATCH/DELETE /banks/{id}`, `POST /banks/{id}/copy`, `POST /questions`, `GET/PATCH/DELETE /questions/{id}`, `POST /questions/{id}/copy` |
| Images | `POST /media` (upload or paste), `GET /media/{sha256}` |
| Polls | `POST /courses/{id}/polls`, `POST /courses/{id}/polls/quick`, `POST /courses/{id}/polls/set` (several questions asked one at a time), `POST /polls/{id}/open` (next question, same code), `DELETE /polls/{id}` (unopened only), `GET /courses/{id}/polls`, `GET /polls/by-code/{code}`, `GET/PATCH /polls/{id}`, `POST /polls/{id}/close`, `POST /polls/{id}/reopen` (closed poll; earlier answers kept), `POST /polls/{id}/extend` (add time; reopens a closed poll), `POST /polls/{id}/regrade`, `GET /polls/{id}/results`, `GET /polls/{id}/responses`, `GET /polls/{id}/qr.svg` / `qr.png` |
| Students | `POST /polls/{id}/responses` (answer; the reply is the confirmation), `GET /courses/{id}/history`, `GET /courses/{id}/my-participation` |
| Grades and logs | `GET /courses/{id}/export/participation.csv` (optional repeatable `?dates=YYYY-MM-DD` and `?section=011Lab`), `GET /courses/{id}/participation/sessions` (each date's `exported_at` for the `?section`, from the export log), `GET /courses/{id}/participation/sections` (distinct sections on the active roster), `GET /courses/{id}/participation`, `GET /courses/{id}/events` |
| Live updates | WebSocket `/ws/courses/{id}`: `poll_opened`, `poll_closed` (with `reason`: `manual` or `timeout`), `poll_extended`, `results` (results go to students only when shown) |

Students never see the answer key, the explanation, or whether they were
right until a poll closes.

## Deployment

One container serves the pages and the API. Build it from the **repository
root**, the folder that holds `frontend/` and `backend/`:

```bash
docker build -f Dockerfile.server -t huskypoll .
docker run -d -p 127.0.0.1:8001:8000 -v huskypoll-cse1010:/data \
  -e HUSKYPOLL_SITE_URL=https://huskypoll.cse.uconn.edu/cse1010 \
  -e HUSKYPOLL_SECRET_KEY=... -e HUSKYPOLL_SECURE_COOKIES=1 huskypoll
```

The same image runs any copy: only `HUSKYPOLL_SITE_URL` and the volume differ.
`compose.server.yml` at the repository root builds and runs this image on the
server (see the root README). For the API alone, there's a `Dockerfile` in this folder.

The container applies migrations (`alembic upgrade head`) and starts **one**
server process. Don't add `--workers`: SQLite has one writer, and live updates
are delivered inside that one process. The database and images live on the
`/data` volume, which is what to back up.

## Who can log in

`services.record_login(email=..., net_id=...)` is called after UConn login. It
accepts anyone whose email is one of:

| Email shape | Example | NetID comes from |
| --- | --- | --- |
| `firstname.lastname@uconn.edu` | `jonathan.smith@uconn.edu` | UConn login |
| `firstname.middleinitial.lastname@uconn.edu` | `jonathan.q.smith@uconn.edu` | UConn login |
| `netid@uconn.edu` | `abc12345@uconn.edu` | The email itself (or UConn login; they must match) |

Case doesn't matter, and name parts may contain hyphens (`mary-kate.smith-jones`).
Anything else is refused with a friendly message: other domains (including
subdomains like `health.uconn.edu`), a full middle name, digits in a name, and
so on. Every logged-in user ends up with a NetID; if none can be determined the
login is refused. Roster rows may have no NetID until the student's first login,
when the NetID is filled in. An email that already belongs to one NetID can't be
used to log in with a different one.

## Roles

Every account has one **role**, its account type, in `users.role`:

| Role | What it allows | How someone gets it |
| --- | --- | --- |
| `admin` | Everything, in every course; changing roles | `set-role` command, `HUSKYPOLL_ADMIN_NETIDS`, or another admin |
| `instructor` | Create courses (and run the ones they're in) | An admin, `HUSKYPOLL_INSTRUCTOR_NETIDS`, or being added as a course's instructor |
| `ta` | Write questions and upload images; run polls in courses they're added to | Being added as a course's TA, or an admin |
| `student` | Answer polls and see history in their courses | Being on a roster |
| `guest` | Log in; nothing else until added to a course | The default for a new login |

Roles only go **up** automatically. Being added to a roster makes a guest a
student, and being added as a TA makes a student a TA. Nothing lowers a role
except an admin, and the last admin can't be removed.

The account role is separate from a person's role **in a particular course**
(owner, instructor or TA in `course_instructors`, or student on the roster).
A graduate student can be a TA in one course and a student in another, so what
someone may do inside a course is still decided by their role in that course.

**First setup on a new server:** `python -m app.database set-role abc12345 admin`
(or set `HUSKYPOLL_ADMIN_NETIDS`). The admin then makes professors instructors
on the website (`PATCH /users/{id}/role`), or with `set-role NETID instructor`.

## Rules the database enforces

These rules are enforced by the database itself, so a bug in the API cannot
break them:

- **Valid values only.** Roles, statuses and question types are checked. A user
  must have a NetID, email or student ID. A NetID must be 3 letters followed by
  5 numbers (e.g. `abc12345`); `services` raises a friendly error for anything
  else, and roster imports list bad NetIDs as skipped rows. Anyone who has logged
  in must have a NetID. NetIDs and emails are stored in lowercase, and matching
  ignores case, so a StudentAdmin `ABC12345` and a CAS login `abc12345` are the
  same person. The pages and the grade CSV show NetIDs in UPPERCASE.
- **One answer per student per poll.** Resubmitting while the poll is open
  updates the same row.
- **Answers only while the poll is open.** This is enforced by a trigger.
- **Valid choices only.** A choice must belong to the poll's question, and a
  single-answer question accepts only one choice.
- **Polled questions are locked.** When a poll opens, its question's wording,
  type, picture and choices are frozen. To change them, use
  `services.copy_question()`. The answer key and explanation stay editable, so
  an instructor can add the answer after class and then call
  `services.regrade_poll()`.
- **Access codes are unique among open polls only,** so short codes can be
  reused.
- **The event log can't be edited.** Rows can be deleted when the retention
  period ends, but never changed. The one exception is automatic: when a user,
  course or poll is deleted, log rows keep their details but lose the link to
  the deleted record.
- **Times are stored in UTC.** Every timestamp comes back timezone-aware.

Two views do common queries:
- `v_poll_scores`: one row per student per closed poll, with points. The grades
  table and participation CSV are built from it.
- `v_poll_option_counts`: live vote counts for the results bar chart.

The `correct` count returned by the participation totals (shown as "Correct
answers" in a student's History tab) comes from `is_correct` in `v_poll_scores`.
It is informational: points and the participation CSV depend on answering,
never on correctness. The "Daily participation" stat uses the CSV's rule: a
lecture date counts once when a closed poll happened that day, and the student
earns that day by answering any poll on it.

## End of semester: archive or delete a course

| | Archive | Delete |
| --- | --- | --- |
| Function | `services.archive_course()` / `unarchive_course()` | `services.delete_course()` |
| Who | Any instructor of the course | Course owner or an admin |
| Course, roster, sessions, polls, answers | Kept, course hidden (`archived_at` set) | Permanently removed |
| Question banks and questions | Kept | Kept (unlinked from the course) for reuse next term |
| User accounts | Kept | Kept |
| Event log | Kept | Kept, unless `delete_logs=True` |
| Undo | `unarchive_course()` | Not possible, except from a backup |

Export the participation CSV before deleting, because the answers are gone afterwards.

## Changing the schema

1. Edit `app/database/models.py` (or `triggers.py` for triggers and views).
2. Run `alembic revision --autogenerate -m "add poll time limit"`, then read the
   generated file in `migrations/versions/`.
3. Run `alembic upgrade head` to apply it to an existing database without
   losing data.
4. Regenerate the readable copy: `python -m app.database schema > schema.sql`.

Alembic does not detect changes to triggers, views or CHECK constraints. Add
those to the migration yourself (`op.execute(...)`, `batch_op.create_check_constraint(...)`).

Migrations run with foreign keys switched off (see `migrations/env.py`). SQLite
changes a table by rebuilding it, and with foreign keys on, dropping the old
`users` table would delete every enrollment and answer. After each migration,
`env.py` runs a foreign-key check and rolls back if anything is broken.

## Performance (from `scripts/simulate_lecture.py`, 500 students)

| Scenario | Result |
| --- | --- |
| Answers arrive over 20 s (realistic) | 500/500 stored; median 5 ms, slowest 1% under 20 ms |
| All 500 at the same instant (worst case) | 500/500 stored, no errors, all done in about 3 s |

For deployment: run one backend container, keep `huskypoll.db` on a local
Docker volume (not a network drive), and back it up with `sqlite3 huskypoll.db
".backup backup.db"` or Litestream. Copying the file while the app is running
can produce a corrupt backup.

## Demo accounts

`seed-demo` creates `adm00001` (admin), `prf00001` (instructor, owns the demo
course) and `tas00001` (TA), so for example: `python -m app.database delete-course 1 --as prf00001`.

## Open items

- **Login email shapes.** Confirm with UConn ITS that these three cover everyone,
  e.g. whether duplicate names get addresses with numbers (`john.smith2@`), which
  are currently refused. The rule is `LOGIN_EMAIL_RE` in `services.py`.

- **Roster rows with only a student ID.** These can't be matched to a login
  unless CAS/Entra sends the student ID. Rows with a NetID or email match
  automatically.
- **Assigning instructors automatically.** If UConn's login service reports
  whether someone is faculty or staff, new faculty could become instructors
  automatically (in `routers/auth.py`). Until then an admin assigns them.
- **UConn login details.** Confirm the CAS server URL and attribute names (email,
  first and last name) with ITS, or switch to Entra ID when ITS registers the app.
  Only `routers/auth.py` changes.
- **Docker image.** Each step of `Dockerfile.fullstack` was tested on its own
  (`npm ci`, `npm run build`, migrating, serving the built app at a sub-path in
  a real browser), but the image itself hasn't been built yet. Build it once on
  a machine with Docker.

### Lecture Q&A

All endpoints require login and current course membership (or course staff/admin access).
Posts are named, plain text, 1–2,000 characters after trimming; archived courses are read-only.
Questions and replies belong to individual lectures, independent of polls, and are retained in SQLite. Lectures with Q&A cannot be deleted through the API; deleting an entire course removes its discussions.
`qa_changed` (including `session_id`) is broadcast after a successful commit so clients can reload discussions.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/sessions/{session_id}/qa?before_id=…` | Latest 30 questions with reply counts; cursor for older posts |
| POST | `/sessions/{session_id}/qa` | Ask a question (`body`) |
| GET | `/sessions/{session_id}/qa/{question_id}/replies` | Read a question’s replies in posting order |
| POST | `/sessions/{session_id}/qa/{question_id}/replies` | Answer or comment (`body`) |

`GET /sessions/{session_id}` returns member-only lecture metadata including `qa_count`. The former course-wide Q&A endpoints are removed. Existing course posts and replies are preserved in a clearly labeled **Earlier course Q&A** lecture because their original lecture cannot be inferred. Run `alembic upgrade head` to apply the migration.

### Roster file preview

In Roster → Add students → StudentAdmin file, choose or drag in one CSV/XLSX (up to 5 MB). Review row statuses and missing students before confirming. Invalid and duplicate rows are skipped and reported; valid students can still be imported. Preview (`POST /courses/{id}/roster/import?preview=true`, multipart `file`) does not create users, enrollments, or activity events. Confirmation revalidates the same file against the current roster. Missing students remain enrolled; the existing separate post-import drop review is retained.

Roster name columns: CSV and XLSX accept either combined `Name` (`Last, First`) or separate `First Name` and `Last Name` columns. `FirstName`/`LastName` and `first_name`/`last_name` also work. Explicit nonblank name columns take precedence; blank components fall back to combined Name. Preview uses the same names as import.

## Question library and archive API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/library` | Staff-only list of questions in owned/course-shared banks and reusable tags. |
| POST | `/library/questions` | Create directly in the personal bank (or accessible `bank_id`). |
| POST | `/polls/{id}/save-to-bank` | Instructor-only editable copy; accepts `tags` and optional `bank_id`. Original poll unchanged; repeat saves return 409. |
| GET | `/library/export` | ZIP of accessible bank questions and images. |
| GET | `/banks/{id}/export` | ZIP of one authorized bank. |
| POST | `/library/import?preview=true` | Multipart `file`: validate entire ZIP and return question/image counts and tags without writes. |
| POST | `/library/import` | Confirm import into personal bank or optional `bank_id`; return imported/skipped counts. |

Question create/update/output include `tags` (up to 20, each 1–80 characters; trimmed and deduplicated ignoring case). Tags remain editable on polled questions, without altering locked wording or grades. Student poll serialization hides tags while answers are hidden. Text and tag filtering happens in the instructor client over authorized questions only.

ZIP format v1: `{ "format": "huskypoll-question-bank", "version": 1, "questions": [...] }` in `manifest.json`. Question fields: type, body_md, explanation_md, text_answer, numeric_answer, numeric_tolerance, tags, body_image, explanation_image and options (`text_md`, `is_correct`, `image`). Image references point to `images/` entries, never filesystem paths. No users, responses, course IDs or media database IDs are exported. All content is validated before persistence; uploads are never extracted. Default library import skips exact content duplicates across accessible bank questions; targeted bank import checks that destination only. Import never replaces by tag or alters historical polls.

Run migration `a2b3c4d5e6f7` (`alembic upgrade head`), then restart. Tests: `python -m pytest -q`; frontend search tests: `node --test frontend/src/components/questionSearch.test.js` from repository root.
