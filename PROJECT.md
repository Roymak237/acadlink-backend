# AcadLink — Full Project Document

> Living document. Last updated: 2026-12-18.
> Use this as the single source of truth for the project; update it whenever a step in the [Roadmap](#12-roadmap--backlog) is completed.

---

## 1. Overview

AcadLink is a student companion app with a shared notes library, announcements, personal timetable, and a reporting/moderation system. Students self-register; admins are created via CLI or promoted by another admin. Student-submitted notes and announcements go through admin moderation before becoming visible to everyone.

The repository contains two applications:

| Part | Path | Stack |
|---|---|---|
| REST API | `backend/` | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, MySQL 8 (SQLite for tests), PyJWT, bcrypt |
| Client app | `frontend/` | Flutter 3.50.3 / Dart SDK ^3.11.4, Android + Web + Windows |

---

## 2. Current Status Snapshot

| Check | Status |
|---|---|
| Backend tests (`pytest`) | ✅ 39 passed |
| Frontend tests (`flutter test`) | ✅ 13 passed |
| `flutter analyze` | ✅ 0 errors/warnings, 13 info lints (`material.dart` SDK deprecation notice) |
| `flutter build web --release` | ✅ builds to `frontend/build/web` |
| Databases | MySQL schema via Alembic revision `6713e6d625cb` (initial schema) |
| Git repository | ✅ initialized in root (`main` branch), baseline commit `03f220b`, root `.gitignore` |

### Completed in this cycle (2026-12-18)

**Step 1 — Repository hygiene & secrets**
- Added root `.gitignore` (ignores `.vs/`, `.vscode/`, env files except `.env.example`, logs, `backend/uploads/`, `.venv`, caches, `frontend/android/build/`, and the unrelated root leftovers).
- Initialized git (`main`) and made the baseline import commit (`03f220b`, 109 tracked files). Confirmed `backend/.env`, `uploads/`, logs and unrelated leftovers are untracked/ignored.
- Secret audit: `JWT_SECRET` is a 64-char random hex value, the DB password is a 12-char alphanumeric value stored only in the ignored `backend/.env`, and neither value appears anywhere else in the workspace. `.env.example` remains the tracked template. **MySQL root password rotation is left to the owner** (if `.env` was ever shared); it wasn't changed here because other local apps may also use that root login.
- Stray files: `zentrade-faq.html`, `firebase-debug.log` and `backend/uvicorn.*.log` kept on disk and ignored via `.gitignore` (not deleted). The leftover `backend/uploads/a11b43a7….pdf` is **not** orphaned — it matches the single `notes` row in MySQL, and `uploads/` is ignored as runtime data.

**Earlier in this cycle — app fixes & features**
- Fixed stale login widget test; login screen copy/button assertions, frame pumping around the looping marquee.
- Fixed multiple login layout overflows (testimonial card, marquee strip, brand panel height, remember-me row, narrow widths).
- Wired the **Remember me** checkbox: unchecked = token kept in memory only, saved token cleared.
- Silenced decorative brand-image load failures (`onError`) so offline/test runs don't throw.
- Login cleanup: removed dead Passkey / Google / Apple / GitHub buttons and divider labels; relabeled "Email"; added password-help dialog; footer Terms / Privacy / Support open info dialogs.
- Added **My reports** tab on the Report screen with status, admin note, handled time (uses `GET /api/reports/mine`).
- Added **Pending / Approved / Rejected** filter chips to admin Notes and Announcements queues; hid redundant actions; show rejection reasons.
- Fixed a debug-mode bug: `setState(() => _future = ...)` in `AsyncList.reload()` and admin overview `_reload()` returned a `Future` from the `setState` callback (broke pull-to-refresh/retry in debug). Now uses block bodies.
- Guarded `int(payload["sub"])` in `GET /notes/{id}/file` to return 401 on malformed token payloads instead of 500.
- Backend: added `python -m app.cli set-password --email ...` admin password reset command + test + README docs.
- Web metadata: title and PWA manifest name set to "AcadLink".
- Added tests for forgot-password dialog, My Reports list, admin queue filtering, remember-me persistence, phone-sized login layout, CLI password reset.

---

## 3. Architecture

```
┌────────────────────────────┐        HTTPS / JSON + multipart        ┌─────────────────────────────┐
│  Flutter client            │  ───────────────────────────────────▶  │  FastAPI backend             │
│  (Android / Web / Windows) │  ◀───────────────────────────────────  │  /api/*                      │
│                            │        Bearer JWT access token         │                              │
│  provider (ApiClient,      │                                        │  routers/ auth timetable     │
│  AuthState) · go_router    │        short-lived signed download     │  notes announcements reports │
│  screens/ · widgets/       │        URL opened in browser           │  admin                       │
│  models.dart               │                                        │  SQLAlchemy 2 + Alembic      │
│  SharedPreferences token   │                                        │  uploads/ on disk            │
└────────────────────────────┘                                        └──────────────┬──────────────┘
                                                                                     │
                                                                           ┌─────────▼─────────┐
                                                                           │ MySQL 8           │
                                                                           │ acadlink_db       │
                                                                           └───────────────────┘
```

- **Auth:** stateless HS256 JWT bearer tokens (`type: access`). Login lasts `ACCESS_TOKEN_EXPIRE_MINUTES` (default 1440 = 24h). Download links use a separate short-lived token (`type: download`, `note_id` claim, default 5 min) so files can open in a browser without exposing the login token.
- **Moderation:** `pending → approved | rejected` with optional `rejection_reason`, `reviewed_by_id`, `reviewed_at`. Admin posts/uploads are auto-approved.
- **Times:** stored as naive UTC in DB; serialized with trailing `Z`; Flutter converts to local time.
- **File storage:** uploaded notes saved under `backend/uploads/` with a random 32-hex stored name + server-chosen extension; original filename kept sanitized for display/download only.

---

## 4. Repository Layout

```
Acadlink/
├─ .gitignore                      root ignore rules (secrets, logs, IDE, leftovers)
├─ PROJECT.md                      ← this document
├─ backend/
│  ├─ .env                         local secrets (ignored by git; DO NOT share)
│  ├─ .env.example                 template for configuration
│  ├─ alembic.ini, alembic/        migrations (env.py, versions/6713e6d625cb_initial_schema.py)
│  ├─ app/
│  │  ├─ main.py                   app factory, CORS, routers, /api/health
│  │  ├─ config.py                 pydantic-settings Settings, get_settings()
│  │  ├─ database.py               engine, SessionLocal, Base, get_db
│  │  ├─ models.py                 User, TimetableEvent, Note, Announcement, Report + enums
│  │  ├─ schemas.py                Pydantic request/response schemas + validators
│  │  ├─ security.py               bcrypt hash/verify, JWT encode/decode, dummy-hash timing defense
│  │  ├─ deps.py                   CurrentUser / AdminUser / DbSession dependencies
│  │  ├─ moderation.py             approve()/reject() helpers
│  │  ├─ cli.py                    create-admin, set-role, set-password
│  │  └─ routers/                  auth.py timetable.py notes.py announcements.py reports.py admin.py
│  ├─ scripts/smoke_test.py        end-to-end check against a running server
│  ├─ tests/                       conftest.py, test_auth.py, test_timetable.py, test_notes.py, test_moderation.py
│  ├─ uploads/                     stored note files (runtime data)
│  └─ requirements.txt, requirements-dev.txt, pytest.ini, README.md
├─ frontend/
│  ├─ lib/
│  │  ├─ main.dart                 app entry, theme (Material 3, seed #3B82F6, light/dark), providers
│  │  ├─ router.dart               go_router routes + auth/admin redirects
│  │  ├─ config.dart               API base URL (dart-define API_BASE_URL; Android emulator 10.0.2.2)
│  │  ├─ models.dart               API models + UTC parsing + timetable recurrence helpers
│  │  ├─ services/
│  │  │  ├─ api_client.dart        HTTP client, error parsing, multipart upload, endpoints
│  │  │  └─ auth_state.dart        login state, restore/signIn/register/signOut, token storage
│  │  ├─ screens/
│  │  │  ├─ login_screen.dart      sign-in/register, responsive brand panel + auth panel
│  │  │  ├─ home_shell.dart        AppBar/account menu, NavigationBar/NavigationRail
│  │  │  ├─ timetable_screen.dart  week view, add/edit/delete events, pull to refresh
│  │  │  ├─ event_dialog.dart      event form (date/time/colour/weekly repeat)
│  │  │  ├─ notes_screen.dart      Browse/My uploads, search, upload dialog, open/delete
│  │  │  ├─ announcements_screen.dart  All/My posts, create dialog, delete
│  │  │  ├─ report_screen.dart     Submit report form + My reports history
│  │  │  ├─ profile_screen.dart    edit name, change password, sign out
│  │  │  └─ admin_screen.dart      Overview, Notes queue, Announcements queue, Reports, Users
│  │  └─ widgets/common.dart       AsyncList, StatusChip, snack/confirm/askText helpers, formatting
│  ├─ test/widget_test.dart        model, ApiClient, auth, login, reports, admin tests
│  ├─ web/, android/, windows/     platform shells (web title/manifest = AcadLink)
│  ├─ assets/icon.png              launcher icon source
│  ├─ pubspec.yaml, analysis_options.yaml, README.md
├─ zentrade-faq.html               unrelated leftover file (not part of AcadLink)
├─ firebase-debug.log              empty leftover file
├─ .vscode/, .vs/                  IDE files
```

---

## 5. Backend Reference

### 5.1 Configuration (`backend/.env`)

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `mysql+pymysql://root:password@localhost:3306/acadlink_db` | MySQL 8 with `?charset=utf8mb4` recommended |
| `JWT_SECRET` | dev placeholder `dev-insecure-secret-change-me` | Server logs a warning when placeholder is used; **required in production** |
| `JWT_ALGORITHM` | `HS256` | |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Login lifetime |
| `DOWNLOAD_TOKEN_EXPIRE_MINUTES` | `5` | Signed file-link lifetime |
| `CORS_ORIGINS` | `[]` | Extra allowed origins (JSON list) |
| `CORS_ORIGIN_REGEX` | `https?://(localhost|127.0.0.1)(:\d+)?` | Any localhost port allowed by default |
| `UPLOAD_DIR` | `uploads` | Relative paths resolve inside `backend/` |
| `MAX_UPLOAD_MB` | `20` | Upload size limit |

### 5.2 Data Model

- **User**: `id`, `email` (unique, lowercased), `name`, `password_hash` (bcrypt), `role` (`student` | `admin`), `created_at`.
- **TimetableEvent**: `id`, `user_id` (FK CASCADE), `title`, `start_time`, `end_time`, `recurrence_rule` (`FREQ=WEEKLY;BYDAY=MO,WE` only; validated/normalized), `color` (`#RRGGBB`), `location`, `notes`, `created_at`, `updated_at`. Private to owner.
- **Note**: `id`, `uploader_id`, `title`, `course` (uppercased, max 50), `description`, `file_name`, `stored_name` (unique), `file_size`, `content_type`, `status` (`pending`/`approved`/`rejected`), `rejection_reason`, `reviewed_by_id`, `reviewed_at`, `created_at`.
- **Announcement**: `id`, `author_id`, `title`, `course` (default `All Courses`), `content`, `priority` (`low`/`medium`/`high`), `status`, `rejection_reason`, `reviewed_by_id`, `reviewed_at`, `created_at`.
- **Report**: `id`, `reporter_id`, `type`, `reported_user`, `content`, `priority`, `status` (`under_review`/`resolved`/`escalated`), `resolution_note`, `handled_by_id`, `handled_at`, `created_at`.

Enums are stored as `VARCHAR(20)` (`native_enum=False`) with validation. Old Prisma tables in `acadlink_db` are ignored by Alembic's `include_object` filter and should be dropped manually when no longer needed.

### 5.3 Security & Validation Rules

- Passwords: min 8 chars, max 72 UTF-8 bytes (bcrypt limit), hashed with bcrypt.
- Emails normalized to lowercase; registration always creates `student` (any `role` in body ignored).
- Failed login for unknown email runs a dummy bcrypt check (timing equalizer).
- Access routes require `Authorization: Bearer <token>`; `type` claim must be `access` (or `download` for file links).
- Visibility: approved notes/announcements visible to all signed-in users; pending/rejected only to owner/admin (others get 404). Timetable events are owner-only.
- Notes upload: extension whitelist `.pdf .doc .docx .ppt .pptx .xls .xlsx .txt .md .png .jpg .jpeg`; server assigns canonical MIME + extension; streamed to disk in 1 MB chunks, rejected > `MAX_UPLOAD_MB` or empty; display filename sanitized. PDF/PNG/JPEG/TXT served inline, everything else as attachment, with `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`.
- Reports: student can create and list own; only admins list all, resolve, escalate. Resolved reports can't change (409). Escalated can still be resolved.
- Admin: cannot demote self (409); user list limited to 200 rows; search matches name/email.

### 5.4 API Endpoints (base `/api`)

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/health` | public | `{"status":"ok"}` |
| POST | `/auth/register` | public | Create student, returns token + user (201) |
| POST | `/auth/login` | public | JSON email/password login → token + user |
| POST | `/auth/token` | public | OAuth2 form login for `/docs` Authorize |
| GET | `/auth/me` | user | Current profile |
| PATCH | `/auth/me` | user | Update name |
| POST | `/auth/change-password` | user | Verify current password, set new (204) |
| GET | `/timetable/events` | user | Own events ordered by start |
| POST | `/timetable/events` | user | Create event (201) |
| GET | `/timetable/events/{id}` | owner | Get event |
| PATCH | `/timetable/events/{id}` | owner | Partial update; validates end > start, non-null required fields |
| DELETE | `/timetable/events/{id}` | owner | Delete (204) |
| GET | `/notes` | user | Approved notes; optional `q` (max 100), `course` |
| GET | `/notes/mine` | user | Own uploads incl. pending/rejected |
| POST | `/notes` | user | Multipart upload (`file`, `title`, `course`, `description?`); admin auto-approved (201) |
| GET | `/notes/{id}` | visible | Note detail |
| DELETE | `/notes/{id}` | owner/admin | Delete row + file (204) |
| POST | `/notes/{id}/download-link` | visible | Short-lived signed URL |
| GET | `/notes/{id}/file?token=...` | download token | Stream file with safe headers |
| GET | `/notes/admin/queue?status=` | admin | Queue by moderation status (default `pending`) |
| POST | `/notes/{id}/approve` | admin | Approve note |
| POST | `/notes/{id}/reject` | admin | Reject with optional reason |
| GET | `/announcements` | user | Approved announcements; optional `priority`, `course` |
| GET | `/announcements/mine` | user | Own announcements |
| POST | `/announcements` | user | Create (admin auto-approved) (201) |
| GET | `/announcements/{id}` | visible | Detail |
| DELETE | `/announcements/{id}` | author/admin | Delete (204) |
| GET | `/announcements/admin/queue?status=` | admin | Queue by status |
| POST | `/announcements/{id}/approve` | admin | Approve |
| POST | `/announcements/{id}/reject` | admin | Reject with optional reason |
| POST | `/reports` | user | Create report (201) |
| GET | `/reports/mine` | user | Own reports newest first |
| GET | `/reports?status=` | admin | All reports, optional status filter |
| POST | `/reports/{id}/resolve` | admin | Resolve with optional note (409 if resolved) |
| POST | `/reports/{id}/escalate` | admin | Escalate with optional note |
| GET | `/admin/stats` | admin | Pending counts, totals, active reports, 10 recent activity items |
| GET | `/admin/users?q=` | admin | Search users (max 200) |
| PATCH | `/admin/users/{id}/role` | admin | Promote/demote; cannot demote self |

Interactive docs at `http://localhost:8000/docs` (use **Authorize** with email as username).

### 5.5 CLI (`python -m app.cli ...`)

| Command | Purpose |
|---|---|
| `create-admin --email X --name "Name" [--password P]` | Create admin or promote existing account (prompts for password unless given) |
| `set-role --email X --role admin\|student` | Change role |
| `set-password --email X [--password P]` | Reset a user's password (forgot-password path) |

### 5.6 Migrations

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe change"   # after editing models.py
```

---

## 6. Frontend Reference

### 6.1 Routes & navigation (`lib/router.dart`, `lib/screens/home_shell.dart`)

| Route | Screen | Access |
|---|---|---|
| `/splash` | spinner | while restoring session |
| `/login` | `LoginScreen` | signed-out only |
| `/timetable` | `TimetableScreen` | signed in (initial location) |
| `/notes` | `NotesScreen` | signed in |
| `/announcements` | `AnnouncementsScreen` | signed in |
| `/report` | `ReportScreen` | signed in |
| `/profile` | `ProfileScreen` | signed in |
| `/admin` | `AdminScreen` | admins only (redirected otherwise) |

Shell adapts at ≥800px: `NavigationRail` on wide screens, bottom `NavigationBar` on narrow. Account menu shows name/email/role, My profile, Sign out.

### 6.2 State & networking

- `ApiClient` (`lib/services/api_client.dart`): 30s timeout; parses FastAPI `detail` strings and validation arrays into readable messages; handles 401 by calling `onUnauthorized`; `MultipartRequest` uploads; exposes all API methods.
- `AuthState` (`lib/services/auth_state.dart`): `restore()` reads `acadlink.token` from `SharedPreferences` and calls `/auth/me`; a rejected token (401) logs out and removes storage, network errors log out for this run without deleting the saved token. `signIn(..., remember: bool)` persists token only when `remember` is true. `updateUser()` refreshes cached user after profile edits.
- API base URL (`lib/config.dart`): `--dart-define=API_BASE_URL=...` override, else `http://10.0.2.2:8000` on Android, `http://localhost:8000` otherwise (trailing slashes stripped).
- Models (`lib/models.dart`): UTC parsing to local, enum fallbacks, timetable `repeatDays` / `occursOn(day)` / `timesOn(day)` (weekly from start date, preserving duration).
- Shared widgets (`lib/widgets/common.dart`): `AsyncList<T>` (loading/error/empty/list + pull-to-refresh + reload; `reload()` uses block-body `setState`), `StatusChip` factories for moderation/priority/report statuses, `runGuarded`, `confirm`, `askText`, `showSnack`, date/byte formatting, `parseHexColor`.

### 6.3 Screen features

| Screen | Capabilities |
|---|---|
| Login (`login_screen.dart`) | Sign in / register toggle; responsive brand panel (desktop ≥740px split, mobile stacked) with looping testimonial marquee; email validation; show/hide password; Remember me; Forgot password help dialog; Terms/Privacy/Support dialogs; admin-check on admin login? (there's an `_asAdmin` flag not currently exposed in UI) |
| Timetable (`timetable_screen.dart`, `event_dialog.dart`) | Week navigation (Mon–Sun), Today, per-day add, event cards with colour bar/location/time/repeat marker, edit/delete with confirm, colour picker, weekly repeat day chips, validation end > start |
| Notes (`notes_screen.dart`) | Tabs Browse / My uploads; search title/course/description + course filter; upload dialog (file picker with extensions whitelist, title auto-fill from filename, course, description); moderation status + rejection reason on own uploads; open via signed URL; delete own (or any as admin) |
| Announcements (`announcements_screen.dart`) | Tabs All / My posts; create dialog (title, optional course default "All Courses", priority segmented, content); delete own/admin; priority + moderation chips; rejection reason |
| Report (`report_screen.dart`) | Tabs Submit / My reports; type dropdown, optional user involved, priority, content; history cards with status, admin note, updated time |
| Profile (`profile_screen.dart`) | Gradient profile card (initials, role, member since); edit name; change password (current + new, show/hide, 8+ chars); sign out |
| Admin (`admin_screen.dart`) | 5 tabs: Overview (dashboard header, stat cards tap-to-tab, recent activity, refresh); Notes queue (Pending/Approved/Rejected chips, open file, approve, reject with reason); Announcements queue (same filters/actions); Reports (All/Under review/Resolved/Escalated chips, escalate/resolve with note); Users (search, make/remove admin with confirm, self marked "You") |

### 6.4 App configuration notes

- Theme: Material 3, seed `#3B82F6`, light + dark, `OutlineInputBorder` inputs.
- Login brand image is a remote CloudFront URL (`_brandImage` constant) — decorative, errors ignored via `onError`. Works offline by showing dark background.
- Android manifest: `INTERNET` permission; `<queries>` allow `VIEW` of http/https for `url_launcher`. Debug builds allow plain http; release needs HTTPS.
- Launcher icon configured via `flutter_launcher_icons` using `assets/icon.png` (Android `launcher_icon`, iOS true).

---

## 7. Setup & Run

### Backend (Windows / PowerShell)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env          # then edit DATABASE_URL and JWT_SECRET
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"   # generate JWT secret
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin --email you@example.com --name "Your Name"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Health: `http://localhost:8000/api/health` · Docs: `http://localhost:8000/docs`

### Frontend

```powershell
cd frontend
flutter pub get
flutter run -d chrome       # web
flutter run -d windows      # Windows desktop
flutter run -d <android>    # Android emulator / device
# custom API host:
flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000
```

### Tests & checks

```powershell
# backend (SQLite in-memory, no MySQL needed)
cd backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts\smoke_test.py --email <admin> --password <pw>   # against running server

# frontend
cd frontend
flutter analyze
flutter test
flutter build web --release
```

---

## 8. Test Coverage Summary

### Backend — 39 tests
- `test_auth.py`: register/token/role, duplicate email case-insensitively, validation, login, OAuth2 form, protected routes, download-vs-access token type, deleted user token, profile update, change password, CLI password reset.
- `test_timetable.py`: create/list/get, privacy between users, validation (end after start, recurrence, colour), partial update, delete.
- `test_notes.py`: student upload pending, admin upload auto-approved, moderation flow, search/filter, download link scoping, link stops after rejection, attachment vs inline headers, bad file types/oversize/empty, filename path tricks, delete permissions.
- `test_moderation.py`: announcement moderation/auto-approve/filters/validate/delete, full reports flow (mine, admin filter, escalate, resolve, 409), admin stats, admin user management, health.

### Frontend — 13 tests (`test/widget_test.dart`)
- Models: weekly recurrence occurrence, one-off event, report status API names.
- ApiClient: FastAPI validation error formatting, bearer token + 401 callback.
- AuthState: remember false/true token persistence.
- App: login flow to timetable (student has no Admin tab), forgot-password dialog, My Reports rendering, admin notes queue status filtering, phone-sized login layout without overflow, admin sees Admin tab.

---

## 9. Runtime Data & Known Artifacts

- `backend/uploads/`: contains `a11b43a7…pdf` (~658 KB), which matches the single `notes` row currently in MySQL — it is live data, not an orphan. The directory is ignored by git as runtime data.
- `backend/uvicorn.out.log`, `backend/uvicorn.err.log`: old run logs, ignored via `*.log`.
- `backend/.env`: local secrets (MySQL root password + `JWT_SECRET`), ignored by both root and `backend/.gitignore`. The JWT secret is a 64-char random hex string; the DB password is 12-char alphanumeric and appears nowhere else in the workspace. **Never commit; rotate the DB password if this file has ever been shared.**
- Root `zentrade-faq.html`: unrelated ZENTRADE FAQ page with mojibake title; kept on disk, ignored via root `.gitignore`.
- Root `firebase-debug.log`: empty leftover; kept on disk, ignored via root `.gitignore` (also matches `*.log`).
- `.vs/`, `.vscode/`: IDE state/config, ignored (the machine-specific `.vscode/settings.json` is not tracked).

---

## 10. Environment Notes (dev machine)

- Python venv at `backend/.venv` (Python 3.12); pytest 39 passed in latest run.
- Flutter 3.50.3 stable; running `flutter analyze` may trigger implicit `pub get` and auto-exclude build/platform dirs in `analysis_options.yaml`.
- `.vscode/settings.json` sets `cmake.sourceDirectory` to `frontend/windows`.
- MySQL 8 service is expected on localhost:3306 with DB `acadlink_db`; not required for backend tests.

---

## 11. Changelog

| Date | Change |
|---|---|
| 2026-12-18 | **Step 1 done:** added root `.gitignore`, initialized git (`main`) with baseline commit `03f220b` (109 files), audited secrets (no leaks outside ignored `backend/.env`; DB password still owner-rotatable), kept unrelated leftovers on disk but ignored, confirmed uploaded PDF matches a real `notes` row. |
| 2026-12-18 | Initial full-project audit and fixes: login overflow/responsive fixes, remember-me wiring, test repairs (6+1 → 13 passing), backend download-token guard, My Reports tab, admin queue status filters, CLI `set-password`, login placeholder cleanup, AsyncList `setState` Future bug fix, web title/manifest branding, new tests. Created `PROJECT.md`. |

---

## 12. Roadmap / Backlog

Work through these step by step; tick items and update the changelog as each completes.

### Step 1 — Repository hygiene & secrets ✅ (2026-12-18)
- [x] Audit the secrets in `backend/.env`: `JWT_SECRET` is a strong 64-char random hex string and the DB password appears nowhere else in the workspace. **Owner action still open:** rotate the MySQL password out-of-band if `.env` was ever shared (not changed here because other local apps may also use the `root` login).
- [x] Decided stray files: root `zentrade-faq.html`, `firebase-debug.log`, and `backend/uvicorn.*.log` stay on disk but are ignored via `.gitignore`. Leftover `backend/uploads/a11b43a7….pdf` is referenced by the live `notes` row, so it is kept (and `uploads/` is ignored).
- [x] Added root `.gitignore` and initialized git (`main`, baseline commit `03f220b`); also ignored `frontend/android/build/` which slipped past the nested gitignore.
- [x] Confirmed `backend/.env` is untracked and `backend/.env.example` is the tracked, documented template.

### Step 2 — Login/brand polish
- [ ] Replace remote CloudFront brand image with a bundled `assets/` image (remove network dependency).
- [ ] Replace obviously placeholder social proof (testimonial names/companies "Northbridge, Lantern, Velum…") with real AcadLink feature highlights or remove.
- [ ] Remove or expose the hidden `_asAdmin` login flag; decide whether admin login needs special handling.
- [ ] Decide whether to keep footer info dialogs or link to real policy pages.

### Step 3 — Backend hardening
- [ ] Add login/register rate limiting (or document deployment-level throttling).
- [ ] Orphan upload cleanup: delete files when uploader is deleted, or add periodic sweep of `uploads/` against `notes.stored_name`.
- [ ] Consider content sniffing/magic-byte checks in addition to extension whitelist.
- [ ] Add pagination to note/announcement/admin user lists if data grows.
- [ ] Optional: allow users to edit their own pending notes/announcements.

### Step 4 — Feature completeness
- [ ] Admin: delete or suspend users; optionally reset password from admin UI (secure flow).
- [ ] Admin: moderation queues could link to reported/rejected details; batch actions.
- [ ] Student: note course autocomplete/suggestions; download count; bookmarking.
- [ ] Reports: allow reopening or adding follow-up comment; report detail view.
- [ ] Announcements: detail view? mark-read? filtering by course on client.
- [ ] Timetable: date-range edits for recurring events (this occurrence vs all).

### Step 5 — Frontend quality
- [ ] Migrate the 13 `package:flutter/material.dart` deprecation infos if/when project adopts `material_ui` package (or suppress intentionally).
- [ ] Expand widget tests: notes upload/search, timetable editor, profile, announcements.
- [ ] Verify/consider iOS and Windows target configs, app icon generation, splash screens.
- [ ] Accessibility pass (semantics labels, contrast, tap target sizes).

### Step 6 — Deployment & release
- [ ] Production `.env` with strong `JWT_SECRET`, real `DATABASE_URL`, explicit `CORS_ORIGINS`.
- [ ] Serve API over HTTPS behind reverse proxy; update `API_BASE_URL` at build time.
- [ ] Android release signing + HTTPS-only base URL; web build hosting.
- [ ] Run `scripts/smoke_test.py` against staging/production.
- [ ] Write final user/admin guide and deployment notes.

---

## 13. Working Agreement for Future Steps

1. Pick the next unchecked roadmap item (or user-directed step).
2. Implement backend + frontend + tests in the same step where applicable.
3. Run: backend `pytest`, frontend `flutter test`, `flutter analyze` (and `flutter build web --release` for web-affecting changes).
4. Update this file: tick roadmap checkboxes, add a changelog row, refresh the status snapshot and any affected reference sections.
