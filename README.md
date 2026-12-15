# HuskyPoll
- [Trello](https://trello.com/b/h5MTrDfq/huskypoll)
- [Figma](https://www.figma.com/design/K36XQd4ALpeLzsJDkizw6b/HuskyPoll?node-id=0-1&t=qNfZeEnPTAygMSzT-1)

## Tech Stack
- Frontend: [React](https://react.dev/)
- Backend:  [FastAPI](https://fastapi.tiangolo.com/)
- Database: [SQLite](https://www.sqlite.org/docs.html)

## Docker
To run docker containers, use `docker compose up -d --build` from root
To stop the containers, use `docker compose down`

## Linting
Backend   `ruff check --output-format=github` from /backend
Frontend  `npm run lint` from /frontend

| What | Address |
| --- | --- |
| Frontend (Vite) | http://localhost:5173 |
| Backend API | http://localhost:8000/api |
| API docs (try every endpoint) | http://localhost:8000/api/docs |

- The frontend talks to the backend through the API at `http://localhost:8000/api`
  (available to frontend code as `import.meta.env.VITE_API_BASE`). Send cookies with
  every request: `fetch(url, { credentials: "include" })`.
- Development login: `POST /api/auth/dev-login` with
  `{"email": "pat.prof@uconn.edu", "net_id": "prf00001", "role": "instructor"}`.
- The database and uploaded images are kept in `backend/data/` (not committed).
  Plain `docker compose up -d --build` uses `backend/data/huskypoll.db` and does
  not seed it.
- Demo mode: `./scripts/demo.sh` builds the images, resets and seeds a separate
  `backend/data/huskypoll-demo.db`, and starts the app with a demo course
  (`CSE 2050-001`, 40 students, 6 polls). Demo logins: `prf00001` (instructor),
  `tas00001` (TA), `adm00001` (admin), `ccb23028` (student). The normal database
  is left alone; `docker compose up -d` switches back to it.
- To start the normal database over: `docker compose down`, then
  `docker compose run --rm backend sh -c 'rm -f /data/huskypoll.db*'`, then
  `docker compose up -d --build`. (The container owns `backend/data/`, so delete
  the files through a container rather than with the host user.)
- Backend code changes reload automatically. After pulling new backend code with a new
  database migration, just restart: `docker compose restart backend` (migrations run on start).
- Logs: `docker compose logs -f backend` (or `frontend`).

## Server (huskypoll.cse.uconn.edu)
`compose.yml` is for local development only (developer login on, fixed secret).
On the server, use `compose.server.yml`: one container serves the pages and the API,
login is UConn CAS only, and the database lives in the `huskypoll-data` Docker volume.

```bash
git clone https://github.com/Aidan454/huskypoll.git && cd huskypoll   # then check out the branch to test
cp .env.server.example .env      # fill in HUSKYPOLL_SECRET_KEY (and the site address)
docker compose -f compose.server.yml up -d --build
docker compose -f compose.server.yml exec huskypoll python -m app.database set-role <your-netid> admin
```

Then open http://huskypoll.cse.uconn.edu and log in with your NetID. Make instructors on the
Users page or with `set-role <netid> instructor`. After pulling new code, run the `up -d --build`
line again (migrations run on start). Logs: `docker compose -f compose.server.yml logs -f`.

## Lecture Q&A

Lecture Q&A is a hidden feature for now: there are no Q&A links in the course UI, and students have no Lectures tab (visiting the lectures URL redirects them back to the course). The Q&A page remains available at `/courses/:courseId/lectures/:sessionId/qa`. Discussions update live and archived courses are read-only. Existing unscoped posts and replies are retained in a labeled **Earlier course Q&A** lecture. Apply `alembic upgrade head` before using this feature.

### Roster file preview

In Roster → Add students → StudentAdmin file, choose or drag in one CSV/XLSX (up to 5 MB). Review row statuses and missing students before confirming. Invalid and duplicate rows are skipped and reported; valid students can still be imported. Preview (`POST /courses/{id}/roster/import?preview=true`, multipart `file`) does not create users, enrollments, or activity events. Confirmation revalidates the same file against the current roster. Missing students remain enrolled; the existing separate post-import drop review is retained.

Roster name columns: CSV and XLSX accept either combined `Name` (`Last, First`) or separate `First Name` and `Last Name` columns. `FirstName`/`LastName` and `first_name`/`last_name` also work. Explicit nonblank name columns take precedence; blank components fall back to combined Name. Preview uses the same names as import.

## Question bank workspace

Open **Question banks** for a single searchable list of reusable questions. Existing collections and course sharing remain under **Manage existing collections**; no banks are merged or deleted. Create a question directly, or use **Save to bank** on a row in the course's **All polls** list to save an editable copy while preserving the poll and its responses. The button is hidden once the question is in a question bank.

Use comma-separated tags such as `Lect 2.3, Recursion`. Click existing tags to reuse them in the editor, or filter the question list by tags. Multiple selected tags mean all must match. Keyword search matches question text, choices, answer/explanation text and tags; type filters narrow the results. The poll's question-bank picker supports the same text/tag search and retains selected question order when filters change.

**Export ZIP** downloads a versioned `manifest.json` plus referenced images. **Import ZIP** validates and previews the question/image counts before confirmation, adds unlocked questions, skips exact duplicates, and never overwrites existing questions. Images and answer keys travel with the archive. Limits: 1000 questions, 50 MB ZIP, 100 MB expanded, 10 MB per image. Only PNG, JPEG, GIF and WebP are supported, matching existing image uploads. Exported archives contain answer keys and are for instructors.

Existing databases need `alembic upgrade head` from `backend/` (then restart the backend). The additive tags migration preserves all existing content. No new runtime dependencies are needed.

### Consistent poll presentation

Quick polls, single bank questions, and multi-question sets share the same instructor presentation and left-hand QR/control rail (stacked above the question on small screens). Sets include Previous/Next arrows and a question selector. Navigation only changes the instructor view; use **Open poll** to start/reopen the selected question. Opening it closes any other live question in the set first, keeps recorded answers, and reuses the existing code behavior. A live-question hint links back to the question students are currently answering. Selected questions survive refresh, completed sets remain reviewable, and queued questions can still be removed. The individual-answer section has a separate 28px gap below results.

Countdowns retain the elapsed time from their server response when browsing away and back; a fresh response after extending or reopening a poll updates the countdown.

Navigation and countdown regression checks: `node --test frontend/src/components/polls/pollSetNavigation.test.js frontend/src/components/polls/countdownTime.test.js`. No database migration or new dependencies are needed.

### Instructor interface modes

Instructors and TAs can select **Lecture Mode** or **Editing Mode** in the top bar or live poll sidebar. Editing Mode is the initial default and keeps existing preparation/management functionality. Lecture Mode retains course selection, Quick Polls, the searchable bank question picker, lecture selection, live results, individual responses and timer/open/close controls. It hides course creation, roster/grade/settings/activity navigation, bank management, save-to-bank, lecture edits/deletion and answer-key editing. Lecture selection defaults to Today, which creates a lecture through the existing polling workflow when needed. There is no separate attendance-taking screen; participation continues through existing polls.

The preference is per account and per browser tab (sessionStorage, with an in-memory fallback), survives refresh, and never changes the current URL, course, poll or server permissions. Management URLs show a switch-to-editing prompt in Lecture Mode; an already-mounted management form stays mounted and hidden so switching back restores unfinished inputs. As before, navigating away or refreshing can discard unsaved form input. Close/save/cancel an open modal before switching. Administrator and student interfaces are unchanged. No backend, authentication, role or database changes are required.

Mode policy and existing polling regression checks: `node --test frontend/src/components/instructor/modePolicy.test.js frontend/src/components/polls/*.test.js`.
