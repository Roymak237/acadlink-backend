# AcadLink backend (FastAPI + MySQL)

Python API for AcadLink: accounts, timetable, shared notes, announcements, reports, and admin moderation.

## Stack

- FastAPI, SQLAlchemy 2, Alembic, PyMySQL
- JWT bearer tokens (PyJWT, HS256) and bcrypt password hashing
- MySQL 8 (`acadlink_db`) in development and production. The tests use in-memory SQLite.

## Setup (Windows / PowerShell)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env   # then edit DATABASE_URL and JWT_SECRET
```

Generate a secret for `JWT_SECRET`:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Create the tables, then create the first admin (it prompts for a password):

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin --email you@example.com --name "Your Name"
```

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

- Health check: http://localhost:8000/api/health
- Interactive docs: http://localhost:8000/docs. Use **Authorize** with your email as the username.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest                       # unit/API tests (SQLite, no MySQL needed)
.\.venv\Scripts\python.exe scripts\smoke_test.py --email <admin> --password <pw>   # end-to-end against a running server
```

## Configuration (`.env`)

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | — | `mysql+pymysql://user:pass@localhost:3306/acadlink_db?charset=utf8mb4` |
| `JWT_SECRET` | dev placeholder | **Required in production.** The server logs a warning while the placeholder is in use. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 1440 | How long a login lasts |
| `CORS_ORIGINS` | — | Comma-separated extra origins. Any `localhost` port is always allowed. |
| `UPLOAD_DIR` | `uploads` | Where note files are stored |
| `MAX_UPLOAD_MB` | 20 | Largest allowed upload |
| `UPLOAD_ORPHAN_GRACE_MINUTES` | 60 | Skip unreferenced files younger than this during cleanup (protects in-flight uploads) |
| `UPLOAD_CLEANUP_INTERVAL_MINUTES` | 60 | Background orphan sweep interval; set `0` to disable the in-process sweep (CLI still works) |
| `AUTH_RATE_LIMIT_ENABLED` | `true` | Toggle login/register throttling |
| `LOGIN_RATE_LIMIT_ATTEMPTS` | 10 | Login attempts allowed per client IP per window (`/auth/login` + `/auth/token`) |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | 60 | Login rate-limit window |
| `REGISTER_RATE_LIMIT_ATTEMPTS` | 10 | Registrations allowed per client IP per window |
| `REGISTER_RATE_LIMIT_WINDOW_SECONDS` | 60 | Registration rate-limit window |
| `ADMIN_SIGNUP_CODE` | unset/blank | Optional secret: entering it as `admin_code` during registration creates an admin. Leave blank to allow student signups only. Compare is constant-time; never commit or log it. |

## Pagination

List endpoints accept `page` (default 1, minimum 1) and `page_size` (default 20, range 1–100) and return:

```json
{"items": [], "total": 0, "page": 1, "page_size": 20, "pages": 0}
```

Paginated endpoints: `GET /api/notes`, `/api/notes/mine`, `/api/notes/admin/queue`, `/api/announcements`, `/api/announcements/mine`, `/api/announcements/admin/queue`, and `/api/admin/users`.

## How it works

- **Roles:** self-registration creates a `student` by default. If `ADMIN_SIGNUP_CODE` is set in `.env`, entering it in the optional **Admin access code** field (JSON `admin_code`) creates an `admin` account; a wrong code returns `403 Invalid admin access code`, and when the setting is blank any supplied code is rejected. The server compares with `hmac.compare_digest`, and existing registration rate limiting applies. Admins can also be made with the CLI or promoted by another admin in the app. Generate a code with `python -c "import secrets; print(secrets.token_urlsafe(24))"`.
- **Moderation:** notes and announcements from students start as `pending` and are only visible to everyone once an admin approves them. Posts by admins are approved straight away.
- **Editing pending items:** the uploader can edit a pending note (`PATCH /api/notes/{id}`: `title`, `course`, optional `description`) and the author can edit a pending announcement (`PATCH /api/announcements/{id}`: `title`, `course`, `content`, `priority`). Both are partial updates and return `409` once the item has been moderated; non-owners get `403`/`404`. Note files can't be replaced in place.
- **Downloads:** the app asks for a short-lived (5 min) signed link, so files can open in a browser without exposing the login token.
- **User management:** admins can promote/demote other users, suspend/reactivate accounts (`PATCH /api/admin/users/{id}/status` with `{"is_active": false}`), or delete them (`DELETE /api/admin/users/{id}`). Suspended users keep their data but existing tokens/download links return `401` and login returns `403`; deleting removes the user's notes (and stored files), announcements, reports and timetable events and clears moderation references. Admins can't suspend or delete themselves (`409`). Password resets stay on the CLI (`python -m app.cli set-password`).
- **Uploads:** extension whitelist plus content sniffing (PDF `%PDF-`, OLE `.doc/.ppt/.xls`, ZIP-based OOXML checked for `[Content_Types].xml` + `word/`/`ppt/`/`xl/`, PNG/JPEG signatures, text checked for NUL bytes). Mismatched content is rejected with 415 and the temporary file is deleted.
- **Orphan uploads:** a background sweep (at startup, then every `UPLOAD_CLEANUP_INTERVAL_MINUTES`) removes files in `UPLOAD_DIR` that no `notes.stored_name` references, skipping files younger than `UPLOAD_ORPHAN_GRACE_MINUTES`. Manual sweep: `python -m app.cli cleanup-uploads --grace-minutes 0`.
- **Rate limiting:** login (`/api/auth/login`, `/api/auth/token`) and registration are throttled per client IP with a process-local sliding window and return `429` + `Retry-After` when exceeded. State is in-memory, so for multiple Uvicorn workers/hosts also add throttling at the reverse proxy (e.g. nginx `limit_req`) and, when behind a trusted proxy, run Uvicorn with forwarded headers enabled so `request.client.host` is the real client IP.
- **Times:** stored as UTC and returned with a trailing `Z`.
- **Old Prisma tables:** the `User`, `TimetableEvent`, ... tables from the old Next.js app are still in `acadlink_db`. Alembic ignores them; drop them by hand once you no longer need that data.

## Useful commands

```powershell
.\.venv\Scripts\python.exe -m app.cli set-role --email someone@uni.edu --role admin
.\.venv\Scripts\python.exe -m app.cli set-password --email someone@uni.edu   # forgot password: prompts for a new one
.\.venv\Scripts\python.exe -m app.cli cleanup-uploads                        # remove unreferenced files in UPLOAD_DIR
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe change"   # after editing models.py
```
