# AcadLink — Full Project Document

> Living document. Last updated: 2026-12-21.
> Use this as the single source of truth for the project; update it whenever a step in the [Roadmap](#12-roadmap--backlog) is completed.

---

## 1. Overview

AcadLink is a student companion app with a shared notes library, announcements, personal timetable, and a reporting/moderation system. Students self-register; entering the optional server-side admin signup code during registration creates an admin, and admins can also be created via CLI or promoted by another admin. Student-submitted notes and announcements go through admin moderation before becoming visible to everyone.

The repository contains two applications:

| Part | Path | Stack |
|---|---|---|
| REST API | `backend/` | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, MySQL 8 (SQLite for tests), PyJWT, bcrypt |
| Client app | `frontend/` | Flutter 3.50.3 / Dart SDK ^3.11.4, Android + Web + Windows |

---

## 2. Current Status Snapshot

| Check | Status |
|---|---|
| Backend tests (`pytest`) | ✅ 51 passed |
| Frontend tests (`flutter test`) | ✅ 25 passed |
| `flutter analyze` | ✅ 0 errors/warnings, 13 info lints (`material.dart` SDK deprecation notice) |
| `flutter build web --release` | ✅ builds to `frontend/build/web` |
| Android debug build (`flutter build apk --debug`) | ✅ built, installed, and launched on TECNO KM5 (Android 15 / API 35) |
| Databases | MySQL schema via Alembic revision `9f2c1a7b4d8e` (adds `users.is_active`; initial schema `6713e6d625cb`) |
| Git repositories | ✅ split into two public repos (`main`): `Roymak237/acadlink-backend` (`backend/`) and `Roymak237/acadlink-frontend` (`frontend/`); root folder is no longer a git repo |

### Completed in this cycle (2026-12-18 – 2026-12-21)

**Admin signup code (2026-12-21)**
- **Backend:** added optional `ADMIN_SIGNUP_CODE` setting (blank/unset disables admin signup) and optional `admin_code` field on `POST /api/auth/register` (trimmed, max 256 chars). A blank code registers a normal `student`; a non-blank code is compared server-side against `ADMIN_SIGNUP_CODE` with constant-time `hmac.compare_digest` — a match creates an `admin`, while a wrong code or disabled feature returns `403 Invalid admin access code`. Registration rate limiting still applies. No schema change/migration. `.env.example` documents the variable; a random code was generated into the local ignored `.env` for development.
- **Frontend:** registration mode now shows an optional **Admin access code** field (obscured with the password visibility toggle, blank = student). `ApiClient.register` / `AuthState.register` accept `adminCode` and send `admin_code` only when non-blank; backend errors surface in the form. Existing CLI/promotion admin paths remain.
- **Tests:** backend 50 → 51 passed (`test_admin_signup_code_creates_admin`: disabled/wrong code 403, valid code creates working admin, blank code still student); frontend 23 → 25 passed (API request-body test for trimmed/omitted `admin_code` + registration widget flow landing as admin). `flutter analyze` unchanged at 13 pre-existing infos.

**Admin user management: suspend & delete (2026-12-21)**
- **Backend:** added `users.is_active` (`Boolean`, default true) with Alembic revision `9f2c1a7b4d8e`; applied to local MySQL (`alembic upgrade head`). `UserOut` now includes `is_active`.
  - `PATCH /api/admin/users/{id}/status` suspends/reactivates an account; admins can't suspend themselves (`409`).
  - `DELETE /api/admin/users/{id}` removes the account and its owned notes (and stored files), announcements, reports and timetable events; review/handling references from other rows are cleared (`SET NULL`). Admins can't delete themselves (`409`).
  - Suspended accounts are immediately locked out: existing JWTs fail with `401` (all routes + signed download links) and login/OAuth2 returns `403` with a suspended message; wrong passwords still return the normal `401`. Reactivating restores access. Admin password reset remains the existing CLI `set-password` flow.
- **Frontend:** `User.isActive`; `ApiClient.setUserActive` / `deleteUser`. Admin **Users** rows show a red **Suspended** chip and a row menu with role toggle, Suspend/Reactivate, and Delete user, each behind a confirmation dialog; the list reloads after each action.
- **Tests:** backend 47 → 50 passed (`test_auth.py`, `test_moderation.py` cover auth lockout, admin permissions/self-guards/404s, reactivation, content/file cleanup and moderator reference clearing); frontend 21 → 23 passed (API calls + Users tab suspend/delete widget flow). `flutter analyze` unchanged at 13 pre-existing infos.

**Edit own pending notes/announcements (2026-12-21)**
- **Backend:** added `PATCH /api/notes/{id}` (owner only) and `PATCH /api/announcements/{id}` (author only) with partial-update schemas `NoteUpdate` / `AnnouncementUpdate`. Only items still `pending` can be edited (`409` after approval/rejection or for admin auto-approved posts); non-owners get `404` when the item is hidden or `403` if visible (e.g. an admin editing someone else's pending note). Notes accept `title`, `course` (normalized uppercase) and `description` (`null` clears it); announcements accept `title`, `course`, `content`, `priority`. Missing fields are kept, required fields can't be `null`/blank/invalid (`422`). File replacement is deliberately out of scope for notes — delete and re-upload instead. No schema change/migration.
- **Frontend:** `ApiClient.updateNote` / `updateAnnouncement`; **My uploads** and **My posts** show an **Edit** action only on `pending` items. Notes open a prefilled dialog (title, course, optional description; file name/size shown read-only), announcements reuse the create dialog in edit mode (title, course, priority, content). Saving refreshes the list and confirms the item stays pending. Added API and widget tests (notes/articles prefill + save, non-pending items have no edit action); smoke test covers both edits.
- **Tests:** backend 45 → 47 passed; frontend 18 → 21 passed. Added this feature after the monorepo split; `PROJECT.md` is mirrored in both repos.
- **Repositories split:** the original monorepo was replayed into two public GitHub repos preserving commit history, and both were pushed and synced (`backend` → `Roymak237/acadlink-backend`, `frontend` → `Roymak237/acadlink-frontend`); root `PROJECT.md` is kept as the local master copy and mirrored into both repos.

**Step 3 — Backend hardening (2026-12-21)**
- **Auth rate limiting:** added `app/ratelimit.py` with a thread-safe process-local sliding-window limiter stored on `app.state`. `POST /api/auth/login` and `/api/auth/token` share a per-IP login bucket (default 10 attempts / 60s); `/api/auth/register` has its own bucket (default 10 / 60s). Exceeded limits return `429` with a `Retry-After` header. Configurable via `AUTH_RATE_LIMIT_ENABLED`, `LOGIN_RATE_LIMIT_*`, `REGISTER_RATE_LIMIT_*`; tests reset the limiter per test. For multi-worker/host deployments the README documents adding reverse-proxy throttling and forwarded client IPs.
- **Magic-byte upload validation:** added `app/uploads.py::validate_upload_content`; after streaming to disk, notes are checked against real content: PDF `%PDF-`, legacy Office OLE2 signature (`.doc/.ppt/.xls`), OOXML ZIP with `[Content_Types].xml` + expected `word/`/`ppt/`/`xl/` folder (`.docx/.pptx/.xlsx`), PNG/JPEG signatures, and plain-text NUL-byte check (`.txt/.md`). Mismatches return `415` and delete the temporary file; valid sample types are covered by tests.
- **Orphan upload cleanup:** added `cleanup_orphan_uploads()` which deletes files in `UPLOAD_DIR` not referenced by `notes.stored_name`, skipping files newer than `UPLOAD_ORPHAN_GRACE_MINUTES` (default 60) to protect in-flight uploads. Runs on startup and periodically via the FastAPI lifespan (`UPLOAD_CLEANUP_INTERVAL_MINUTES`, default 60; `0` disables the background task), plus a manual CLI command `python -m app.cli cleanup-uploads [--grace-minutes N]`. Covered by a test that keeps referenced/fresh files and removes an old orphan.
- **Pagination:** added `app/pagination.py` + generic `PageOut[T]` schema (`items`, `total`, `page`, `page_size`, `pages`). List endpoints accept `page` (>=1) and `page_size` (1–100, default 20): notes browse/mine/admin queue, announcements browse/mine/admin queue, and admin users. Default page size is 20, max 100; invalid params return `422`. Response shape changes from a bare array to the page envelope (tests and frontend updated).
- **Frontend pagination:** `ApiClient` now returns `PageResult<T>` for paginated endpoints (with tolerance for legacy list responses), and `AsyncList` lazily loads pages with a **Load more** button, loading/retry state, and pull-to-refresh. Notes, announcements, admin queues and admin users all use it; reports keep the simple list mode. Added API page-parsing and Load-more widget tests (16 → 18 tests). `flutter analyze` remains at the 13 pre-existing `material.dart` deprecation infos.
- No database schema change/migration was required. Backend suite 39 → 45 tests.

**Login glass redesign & health alias (2026-12-21)**
- Backend: added `GET /health` as an alias of `GET /api/health` (both return `{"status": "ok"}`) and extended `test_health`; verified the running local server now answers both routes with 200.
- Login screen (`frontend/lib/screens/login_screen.dart`): changed from an opaque two-column/mobile-block layout to a full-bleed `assets/login_brand.webp` background with a dark readability gradient, a frosted translucent glass auth card (`BackdropFilter` + 82%-opaque white fill), and high-contrast colored typography/inputs (deep navy headings, slate body text, blue accents/icons/focus rings, blue primary button, red error text). Mobile now scrolls over the same background with the glass card, marquee, and feature marks.
- Widget test now also asserts the translucent `BackdropFilter` glass panel is present.
- Physical-phone API reachability: Android requests now try `http://127.0.0.1:8000` first (works after `adb reverse tcp:8000 tcp:8000`, verified set on the TECNO phone) and fall back to the emulator host alias `http://10.0.2.2:8000` when localhost is refused; `API_BASE_URL` overrides still win. `ApiClient` now retries across those candidate hosts on transport errors (`TimeoutException` / `ClientException`), including note uploads. Added a unit test covering the fallback (15 → 16 tests).

**Android build compatibility (2026-12-21)**
- Migrated the Android Gradle setup for AGP 9: AGP `9.1.1 → 9.3.1`, Kotlin Gradle Plugin `2.2.20 → 2.4.20`, Gradle wrapper `8.13 → 9.5.0`. Set `android.builtInKotlin=false` and `android.newDsl=false` in `android/gradle.properties` for plugin compatibility, and moved the app's Kotlin JVM target to the `kotlin { compilerOptions { jvmTarget = JVM_17 } }` DSL (removed obsolete `kotlinOptions`).
- Ran `flutter pub upgrade` to resolve AGP 9-compatible plugins: `shared_preferences_android 2.4.23 → 2.5.5`, `url_launcher_android 6.3.30 → 6.3.35`, `shared_preferences_foundation 2.5.7 → 2.6.2`, `http 1.6.0 → 1.7.0`, `provider 6.1.5+1 → 6.1.6`, etc.
- Upgraded `file_picker 8.3.7 → 13.6.3` (federated `android_file_picker` plugin) because the old release still compiled against android-34 and applied the legacy `kotlin-android` plugin. Updated the notes upload picker to the 13.x API (`FilePicker.pickFile(...)` + `PlatformFile.readAsBytes()`). Removed `flutter_plugin_android_lifecycle` as a direct transitive plugin dependency.
- Verified `flutter build apk --debug` succeeds, installed the APK on the TECNO KM5 (`144131559A012460`), and confirmed `MainActivity` launches with no Flutter errors. Re-ran `flutter analyze` (13 pre-existing info lints), `flutter test` (15 passed), and `flutter build web --release`.
- Preserved the concurrent `flutter_launcher_icons` config change in `frontend/pubspec.yaml` (`ios: false`, web/windows icon generation enabled).

**Step 2 — Login/brand polish**
- Bundled the brand photo locally as `frontend/assets/login_brand.webp` (51.5 KB, downloaded from the former CloudFront URL) and declared it in `pubspec.yaml`; `login_screen.dart` now uses `AssetImage('assets/login_brand.webp')` for the desktop panel and both mobile header/footer bands. No network request, no `onError` fallback needed; verified the asset is emitted in `build/web`.
- Replaced the fake testimonial marquee (`Maya Chen / Northbridge`, etc.) and fake "Trusted across campus" companies with real AcadLink feature highlights: three marquee cards (**Timetable**, **Notes library**, **Announcements**) and a row of feature marks (**Timetable**, **Course notes**, **Announcements**, **Reports**) under "Everything in one place". Internals renamed `_FeatureMarquee`, `_FeatureCard`, `_FeatureMarks`.
- Made the feature-marks heading `Flexible` with ellipsis so it can't overflow on narrow viewports/test fonts (this fixed an 8.8px overflow caught by the phone test).
- Removed the dead hidden `_asAdmin` flag and admin-login check from `LoginScreen`; admins now sign in through the normal form and reach the Admin tab via the existing role-based router/tab. Added a widget test for admin login through the form.
- Kept the Terms / Privacy / Support info dialogs (no external policy pages exist yet); they contain real descriptions of how AcadLink handles content and data.
- Added a widget test asserting the bundled brand asset loads and that placeholder names are gone.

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
│  ├─ alembic.ini, alembic/        migrations (env.py, versions/6713e6d625cb_initial_schema.py, 9f2c1a7b4d8e_add_user_is_active.py)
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
│  ├─ assets/login_brand.webp      bundled login brand photo (keyhole light)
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
| `UPLOAD_ORPHAN_GRACE_MINUTES` | `60` | Unreferenced files younger than this are skipped by orphan cleanup |
| `UPLOAD_CLEANUP_INTERVAL_MINUTES` | `60` | Startup + periodic orphan sweep interval; `0` disables the in-process sweep |
| `AUTH_RATE_LIMIT_ENABLED` | `true` | Enable login/register throttling |
| `LOGIN_RATE_LIMIT_ATTEMPTS` | `10` | Login attempts per client IP per window (login + token endpoints share this) |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `60` | Login window |
| `REGISTER_RATE_LIMIT_ATTEMPTS` | `10` | Registrations per client IP per window |
| `REGISTER_RATE_LIMIT_WINDOW_SECONDS` | `60` | Registration window |
| `ADMIN_SIGNUP_CODE` | unset/blank | Optional secret; entering it as `admin_code` on registration creates an admin (constant-time compare, never logged). Leave unset to force student signups. |

### 5.2 Data Model

- **User**: `id`, `email` (unique, lowercased), `name`, `password_hash` (bcrypt), `role` (`student` | `admin`), `is_active` (default true; suspended accounts keep data but can't sign in), `created_at`.
- **TimetableEvent**: `id`, `user_id` (FK CASCADE), `title`, `start_time`, `end_time`, `recurrence_rule` (`FREQ=WEEKLY;BYDAY=MO,WE` only; validated/normalized), `color` (`#RRGGBB`), `location`, `notes`, `created_at`, `updated_at`. Private to owner.
- **Note**: `id`, `uploader_id`, `title`, `course` (uppercased, max 50), `description`, `file_name`, `stored_name` (unique), `file_size`, `content_type`, `status` (`pending`/`approved`/`rejected`), `rejection_reason`, `reviewed_by_id`, `reviewed_at`, `created_at`.
- **Announcement**: `id`, `author_id`, `title`, `course` (default `All Courses`), `content`, `priority` (`low`/`medium`/`high`), `status`, `rejection_reason`, `reviewed_by_id`, `reviewed_at`, `created_at`.
- **Report**: `id`, `reporter_id`, `type`, `reported_user`, `content`, `priority`, `status` (`under_review`/`resolved`/`escalated`), `resolution_note`, `handled_by_id`, `handled_at`, `created_at`.

Enums are stored as `VARCHAR(20)` (`native_enum=False`) with validation. Old Prisma tables in `acadlink_db` are ignored by Alembic's `include_object` filter and should be dropped manually when no longer needed.

### 5.3 Security & Validation Rules

- Passwords: min 8 chars, max 72 UTF-8 bytes (bcrypt limit), hashed with bcrypt.
- Emails normalized to lowercase; client-supplied `role` on registration is ignored. Accounts are `student` unless a non-blank `admin_code` matches the configured `ADMIN_SIGNUP_CODE` (constant-time comparison; wrong code or unset setting → `403 Invalid admin access code`).
- Failed login for unknown email runs a dummy bcrypt check (timing equalizer).
- Access routes require `Authorization: Bearer <token>`; `type` claim must be `access` (or `download` for file links).
- Visibility: approved notes/announcements visible to all signed-in users; pending/rejected only to owner/admin (others get 404). Timetable events are owner-only.
- Editing: `PATCH /notes/{id}` (uploader) and `PATCH /announcements/{id}` (author) only work while the item is `pending`; after approval/rejection (or admin auto-approval) they return `409`. Other users get `404` for hidden pending items and `403` for visible non-owned items (e.g. an admin touching someone else's pending item). Required fields reject `null`/blank values with `422`; notes can't replace their file in place.
- Notes upload: extension whitelist `.pdf .doc .docx .ppt .pptx .xls .xlsx .txt .md .png .jpg .jpeg`; server assigns canonical MIME + extension; streamed to disk in 1 MB chunks, rejected > `MAX_UPLOAD_MB` or empty; display filename sanitized; magic-byte/structure validation (PDF, OLE2 Office, OOXML ZIP folder + content types, PNG, JPEG, text NUL check) rejects mismatches with `415` and deletes the temp file. PDF/PNG/JPEG/TXT served inline, everything else as attachment, with `X-Content-Type-Options: nosniff` and `Cache-Control: private, no-store`.
- Rate limits: `/auth/login` and `/auth/token` share a per-IP sliding window (default 10/60s); `/auth/register` has its own (10/60s); exceeded requests get `429` + `Retry-After`. Process-local; use reverse-proxy throttling for multi-worker deployments and enable trusted forwarded headers behind a proxy.
- Upload hygiene: files unreferenced by `notes.stored_name` are swept at startup + every `UPLOAD_CLEANUP_INTERVAL_MINUTES` (or via CLI); files younger than `UPLOAD_ORPHAN_GRACE_MINUTES` are kept to avoid racing in-flight uploads.
- Reports: student can create and list own; only admins list all, resolve, escalate. Resolved reports can't change (409). Escalated can still be resolved.
- Admin: cannot demote self (409); user list is paginated (default 20, max 100); search matches name/email.
- Admin user lifecycle: `PATCH /admin/users/{id}/status` suspends/reactivates (self-suspend 409); `DELETE /admin/users/{id}` removes the user, owned notes/announcements/reports/timetable events and stored note files, and clears moderation/report references to that user (self-delete 409, missing 404). Suspended users get `401` on existing tokens/download links and `403` on login with the right password (wrong password still `401`); reactivating restores access.
- Pagination: notes browse/mine/admin queue, announcements browse/mine/admin queue and admin users accept `page` (>=1) and `page_size` (1–100, default 20) and return `{"items": [...], "total": n, "page": p, "page_size": s, "pages": k}`; invalid params return `422`.

### 5.4 API Endpoints (base `/api`)

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/health` | public | `{"status":"ok"}` |
| POST | `/auth/register` | public, rate-limited | Create student, or admin when `admin_code` matches `ADMIN_SIGNUP_CODE` (403 invalid code); returns token + user (201) |
| POST | `/auth/login` | public, rate-limited | JSON email/password login → token + user |
| POST | `/auth/token` | public, rate-limited | OAuth2 form login for `/docs` Authorize |
| GET | `/auth/me` | user | Current profile |
| PATCH | `/auth/me` | user | Update name |
| POST | `/auth/change-password` | user | Verify current password, set new (204) |
| GET | `/timetable/events` | user | Own events ordered by start |
| POST | `/timetable/events` | user | Create event (201) |
| GET | `/timetable/events/{id}` | owner | Get event |
| PATCH | `/timetable/events/{id}` | owner | Partial update; validates end > start, non-null required fields |
| DELETE | `/timetable/events/{id}` | owner | Delete (204) |
| GET | `/notes` | user | Approved notes (paginated); optional `q` (max 100), `course` |
| GET | `/notes/mine` | user | Own uploads incl. pending/rejected (paginated) |
| POST | `/notes` | user | Multipart upload (`file`, `title`, `course`, `description?`); admin auto-approved (201) |
| GET | `/notes/{id}` | visible | Note detail |
| PATCH | `/notes/{id}` | owner | Edit metadata (`title`, `course`, `description?`) while pending; `409` if moderated, `403` non-owner |
| DELETE | `/notes/{id}` | owner/admin | Delete row + file (204) |
| POST | `/notes/{id}/download-link` | visible | Short-lived signed URL |
| GET | `/notes/{id}/file?token=...` | download token | Stream file with safe headers |
| GET | `/notes/admin/queue?status=` | admin | Queue by moderation status (default `pending`, paginated) |
| POST | `/notes/{id}/approve` | admin | Approve note |
| POST | `/notes/{id}/reject` | admin | Reject with optional reason |
| GET | `/announcements` | user | Approved announcements (paginated); optional `priority`, `course` |
| GET | `/announcements/mine` | user | Own announcements (paginated) |
| POST | `/announcements` | user | Create (admin auto-approved) (201) |
| GET | `/announcements/{id}` | visible | Detail |
| PATCH | `/announcements/{id}` | author | Edit (`title`, `course`, `content`, `priority`) while pending; `409` if moderated, `403` non-author |
| DELETE | `/announcements/{id}` | author/admin | Delete (204) |
| GET | `/announcements/admin/queue?status=` | admin | Queue by status (paginated) |
| POST | `/announcements/{id}/approve` | admin | Approve |
| POST | `/announcements/{id}/reject` | admin | Reject with optional reason |
| POST | `/reports` | user | Create report (201) |
| GET | `/reports/mine` | user | Own reports newest first |
| GET | `/reports?status=` | admin | All reports, optional status filter |
| POST | `/reports/{id}/resolve` | admin | Resolve with optional note (409 if resolved) |
| POST | `/reports/{id}/escalate` | admin | Escalate with optional note |
| GET | `/admin/stats` | admin | Pending counts, totals, active reports, 10 recent activity items |
| GET | `/admin/users?q=` | admin | Search users (paginated, default 20 / max 100) |
| PATCH | `/admin/users/{id}/role` | admin | Promote/demote; cannot demote self |
| PATCH | `/admin/users/{id}/status` | admin | Suspend/reactivate (`{"is_active": bool}`); cannot suspend self (409) |
| DELETE | `/admin/users/{id}` | admin | Delete user + owned notes/files/announcements/reports/timetable; cannot delete self (409) |

Interactive docs at `http://localhost:8000/docs` (use **Authorize** with email as username).

### 5.5 CLI (`python -m app.cli ...`)

| Command | Purpose |
|---|---|
| `create-admin --email X --name "Name" [--password P]` | Create admin or promote existing account (prompts for password unless given) |
| `set-role --email X --role admin\|student` | Change role |
| `set-password --email X [--password P]` | Reset a user's password (forgot-password path) |
| `cleanup-uploads [--grace-minutes N]` | Delete upload files not referenced by any note (default grace from `UPLOAD_ORPHAN_GRACE_MINUTES`) |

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
| Login (`login_screen.dart`) | Sign in / register toggle; registration shows optional **Admin access code** field (blank = student, matching server code = admin); responsive full-bleed brand photo background with dark gradient and frosted translucent glass auth card; looping feature-highlight marquee (Timetable, Notes library, Announcements) + feature marks; high-contrast navy/slate/blue text and focus colors; email validation; show/hide password; Remember me; Forgot password help dialog; Terms/Privacy/Support info dialogs; admins sign in via the normal form and get the Admin tab from the router/tab logic |
| Timetable (`timetable_screen.dart`, `event_dialog.dart`) | Week navigation (Mon–Sun), Today, per-day add, event cards with colour bar/location/time/repeat marker, edit/delete with confirm, colour picker, weekly repeat day chips, validation end > start |
| Notes (`notes_screen.dart`) | Tabs Browse / My uploads; search title/course/description + course filter; upload dialog (file picker with extensions whitelist, title auto-fill from filename, course, description); moderation status + rejection reason on own uploads; edit own pending uploads (prefilled title/course/description dialog, file unchanged); open via signed URL; delete own (or any as admin) |
| Announcements (`announcements_screen.dart`) | Tabs All / My posts; create dialog (title, optional course default "All Courses", priority segmented, content); edit own pending posts in the same prefilled dialog; delete own/admin; priority + moderation chips; rejection reason |
| Report (`report_screen.dart`) | Tabs Submit / My reports; type dropdown, optional user involved, priority, content; history cards with status, admin note, updated time |
| Profile (`profile_screen.dart`) | Gradient profile card (initials, role, member since); edit name; change password (current + new, show/hide, 8+ chars); sign out |
| Admin (`admin_screen.dart`) | 5 tabs: Overview (dashboard header, stat cards tap-to-tab, recent activity, refresh); Notes queue (Pending/Approved/Rejected chips, open file, approve, reject with reason); Announcements queue (same filters/actions); Reports (All/Under review/Resolved/Escalated chips, escalate/resolve with note); Users (search, row menu with make/remove admin with confirm, suspend/reactivate with confirm, delete user with confirm, red Suspended chip, self marked "You") |

### 6.4 App configuration notes

- Theme: Material 3, seed `#3B82F6`, light + dark, `OutlineInputBorder` inputs.
- Login brand image is bundled at `assets/login_brand.webp` and referenced through `const _brandImage = AssetImage('assets/login_brand.webp')`; declared in `pubspec.yaml` `flutter.assets`. Works offline with no network dependency.
- Android manifest: `INTERNET` permission; `<queries>` allow `VIEW` of http/https for `url_launcher`. Debug builds allow plain http; release needs HTTPS.
- Android Gradle: AGP `9.3.1`, Kotlin plugin `2.4.20`, Gradle `9.5.0`, Java/Kotlin target 17, `android.builtInKotlin=false` and `android.newDsl=false` in `android/gradle.properties`. Flutter's Gradle plugin auto-applies the Kotlin Android plugin where a module omits it.
- Physical Android device API URL: Android defaults to trying `http://127.0.0.1:8000` first (works on USB phone/emulator after `adb reverse tcp:8000 tcp:8000`), then falls back to `http://10.0.2.2:8000` (emulator). For Wi-Fi LAN use, bind the backend with `--host 0.0.0.0` (plus firewall rule) and pass `--dart-define=API_BASE_URL=http://192.168.1.153:8000`.
- Launcher icon configured via `flutter_launcher_icons` using `assets/icon.png` (Android `launcher_icon`; web/windows icon generation enabled; iOS disabled).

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

Health: `http://localhost:8000/api/health` (also available at `/health`) · Docs: `http://localhost:8000/docs`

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

### Backend — 51 tests
- `test_auth.py`: register/token/role, admin signup code (disabled/wrong code 403, valid code creates working admin, blank code still student), duplicate email case-insensitively, validation, login, OAuth2 form, protected routes, download-vs-access token type, deleted user token, suspended account lockout (old token 401, login/OAuth 403, wrong password 401, reactivation restores access), profile update, change password, CLI password reset, login/token shared rate limit (429 + Retry-After), registration rate limit.
- `test_timetable.py`: create/list/get, privacy between users, validation (end after start, recurrence, colour), partial update, delete.
- `test_notes.py`: student upload pending, admin upload auto-approved, moderation flow, search/filter, download link scoping, link stops after rejection, attachment vs inline headers, valid magic-byte uploads, bad/mismatched content (415) and cleanup of rejected temp files, oversize/empty, filename path tricks, owner edit pending note (partial/full, null description clears, course uppercasing, 403/404/409/422 rules), delete permissions, pagination envelope + boundary validation (422), orphan upload cleanup with grace period.
- `test_moderation.py`: announcement moderation/auto-approve/filters/validate/delete, author edit pending announcement (partial/full, validation, 403/404/409 rules), announcement pagination, full reports flow (mine, admin filter, escalate, resolve, 409), admin stats, admin user management (role changes), admin suspend/delete lifecycle (403 non-admin, 409 self, 404 missing, suspension 401 on routes + download links, reactivation, deletion of notes/files/announcements/reports/events, moderator reference `SET NULL`), user pagination, health.

### Frontend — 25 tests (`test/widget_test.dart`)
- Models: weekly recurrence occurrence, one-off event, report status API names.
- ApiClient: FastAPI validation error formatting, registration sends trimmed `admin_code` only when provided, bearer token + 401 callback, Android localhost→emulator host fallback, paginated response + next-page info, PATCH updates for notes and announcements, admin user status PATCH + user DELETE.
- AuthState: remember false/true token persistence.
- Widgets: `AsyncList` loads the next page on demand with **Load more**; pending-note edit dialog from My uploads and pending-announcement edit dialog from My posts (prefill, save, non-pending items have no Edit action); admin Users tab suspend + delete flows with confirmation and reload.
- App: login flow to timetable (student has no Admin tab), forgot-password dialog, My Reports rendering, admin notes queue status filtering, bundled brand asset + real feature highlights (no placeholder names), registration with admin access code lands as admin, admin sign-in from the login form, phone-sized login layout without overflow, admin sees Admin tab.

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

- Python venv at `backend/.venv` (Python 3.12); pytest 51 passed in latest run. Local ignored `backend/.env` now includes a randomly generated `ADMIN_SIGNUP_CODE` for development — never commit or share it.
- Flutter 3.50.3 stable; running `flutter analyze` may trigger implicit `pub get` and auto-exclude build/platform dirs in `analysis_options.yaml`.
- `.vscode/settings.json` sets `cmake.sourceDirectory` to `frontend/windows`.
- MySQL 8 service is expected on localhost:3306 with DB `acadlink_db`; not required for backend tests.

---

## 11. Changelog

| Date | Change |
|---|---|
| 2026-12-21 | **Admin signup code:** optional `ADMIN_SIGNUP_CODE` env secret checked on `POST /api/auth/register` (`admin_code`, constant-time compare; wrong/disabled 403, blank remains student), documented in `.env.example` and generated into local `.env`; Flutter registration shows optional Admin access code field with `ApiClient.register`/`AuthState.register` passing it only when non-blank. Backend 50 → 51 tests, frontend 23 → 25 tests. CLI `create-admin` and in-app promotion remain. |
| 2026-12-21 | **Admin suspend/delete users:** added `users.is_active` (migration `9f2c1a7b4d8e`, applied locally), `PATCH /api/admin/users/{id}/status` + `DELETE /api/admin/users/{id}` (self-guards 409, missing 404); suspended users lose existing tokens/download links (401) and get 403 on login/OAuth; deletion removes notes/files, announcements, reports, timetable events and clears moderation references. Flutter Users tab gets Suspended chip + row menu (role, suspend/reactivate, delete) with confirmations. Backend 47 → 50 tests, frontend 21 → 23 tests. Admin password reset remains CLI `set-password`. |
| 2026-12-21 | **Edit own pending notes/announcements:** `PATCH /api/notes/{id}` (uploader) and `PATCH /api/announcements/{id}` (author) for `pending` items only (403 non-owner, 404 hidden, 409 moderated, 422 validation); Flutter edit actions + prefilled dialogs in My uploads / My posts; smoke coverage; backend 45 → 47 tests, frontend 18 → 21 tests. Repos now live as `Roymak237/acadlink-backend` and `Roymak237/acadlink-frontend`. |
| 2026-12-21 | **Step 3 done (backend hardening):** auth login/register sliding-window rate limiting (429 + Retry-After), upload magic-byte/OOXML content validation (415 + temp cleanup), orphan-upload sweep (startup/periodic lifespan + `cli cleanup-uploads`, grace period), and page/page_size pagination envelopes across notes/announcements/admin users with frontend `PageResult` + **Load more**; backend 39 → 45 tests, frontend 16 → 18 tests. |
| 2026-12-21 | **Phone account creation fix:** Android API base now tries `127.0.0.1:8000` (`adb reverse tcp:8000 tcp:8000`) and falls back to `10.0.2.2:8000`; `ApiClient` retries transport failures across candidates (including multipart uploads); added fallback test (16 passing). |
| 2026-12-21 | **Login glass redesign & health alias:** added `/health` alias (tested both `/api/health` and `/health`); rebuilt login over full-bleed brand background with translucent frosted glass card and high-contrast navy/slate/blue palette, widget test asserts glass panel. |
| 2026-12-21 | **Android build fixed:** migrated Gradle to AGP 9.3.1 / Gradle 9.5.0 / Kotlin 2.4.20 with `builtInKotlin`/`newDsl` disabled for plugin compatibility, upgraded plugins (`shared_preferences_android 2.5.5`, `url_launcher_android 6.3.35`, `file_picker 13.6.3`), migrated notes upload to `FilePicker.pickFile()` + `readAsBytes()`, verified debug APK build/install/launch on TECNO KM5 and web build; docs tests unchanged (15 passed). |
| 2026-12-18 | **Step 2 done:** bundled brand photo as `assets/login_brand.webp` (no remote CloudFront dependency), replaced fake testimonials/trust marks with real AcadLink feature highlights, removed hidden `_asAdmin` login flag, kept footer info dialogs, added feature/asset + admin-login widget tests (13 → 15 passing). |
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

### Step 2 — Login/brand polish ✅ (2026-12-18)
- [x] Replaced the remote CloudFront brand image with bundled `assets/login_brand.webp` (`AssetImage`, declared in `pubspec.yaml`, verified in the web build).
- [x] Replaced the fake testimonials ("Maya Chen / Northbridge", etc.) and fake "Trusted across campus" marks with real AcadLink feature cards/marks (Timetable, Notes library / Course notes, Announcements, Reports).
- [x] Removed the hidden `_asAdmin` login flag and admin-access check; admin login uses the normal form and role-based routing/tab visibility (covered by a new widget test).
- [x] Kept the Terms / Privacy / Support info dialogs (real in-app explanations; no external policy pages exist yet).

### Step 3 — Backend hardening ✅ (2026-12-21)
- [x] Add login/register rate limiting (or document deployment-level throttling).
- [x] Orphan upload cleanup: delete files when uploader is deleted, or add periodic sweep of `uploads/` against `notes.stored_name`.
- [x] Consider content sniffing/magic-byte checks in addition to extension whitelist.
- [x] Add pagination to note/announcement/admin user lists if data grows.
- [x] Optional: allow users to edit their own pending notes/announcements. (2026-12-21)

### Step 4 — Feature completeness
- [x] Admin: delete or suspend users; optionally reset password from admin UI (secure flow). (2026-12-21: suspend/reactivate/delete shipped; admin password reset remains CLI `set-password`)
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
