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

## How it works

- **Roles:** self-registration always creates a `student`. Admins are made with the CLI, or by another admin in the app.
- **Moderation:** notes and announcements from students start as `pending` and are only visible to everyone once an admin approves them. Posts by admins are approved straight away.
- **Downloads:** the app asks for a short-lived (5 min) signed link, so files can open in a browser without exposing the login token.
- **Times:** stored as UTC and returned with a trailing `Z`.
- **Old Prisma tables:** the `User`, `TimetableEvent`, ... tables from the old Next.js app are still in `acadlink_db`. Alembic ignores them; drop them by hand once you no longer need that data.

## Useful commands

```powershell
.\.venv\Scripts\python.exe -m app.cli set-role --email someone@uni.edu --role admin
.\.venv\Scripts\python.exe -m app.cli set-password --email someone@uni.edu   # forgot password: prompts for a new one
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe change"   # after editing models.py
```
