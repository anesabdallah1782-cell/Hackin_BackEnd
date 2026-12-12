# Algeria Green Campaigns API —

Backend for an environmental volunteering platform in Algeria: **tree-planting** and **cleanup**
campaigns with map discovery, capacity-safe registration, on-site attendance verification,
environmental contribution profiles, and national / wilaya leaderboards.

**Stack:** FastAPI · Pydantic v2 · async SQLAlchemy 2 · asyncpg · Alembic · PostgreSQL 16 · JWT (PyJWT) · Argon2id

## Quick start (Docker)

```bash
cp .env.example .env            # set JWT_SECRET_KEY for anything non-local
docker compose up -d --build    # runs migrations automatically
docker compose exec api python seed.py --reset
```

- Swagger UI: http://localhost:8000/docs (click **Authorize** and log in with an email and password)
- Health: http://localhost:8000/health
- Seeded accounts: `admin@example.com` / `Admin@2026` (platform_admin) and `yacine.benali@example.com` / `Citizen@2026` (citizen; every seeded citizen uses `Citizen@2026`)

Set `SEED_ON_STARTUP=true` in `.env` to seed automatically when the database is empty.

## Local development (uv)

Run every command from the **project root** (the folder that has `pyproject.toml`), not from `app/`.

```bash
uv sync                                  # creates .venv with all dependencies (incl. dev tools)
cp .env.example .env                     # if you don't have one yet
docker compose up -d db                  # PostgreSQL on localhost:5432
uv run alembic upgrade head              # create tables
uv run python seed.py --reset            # sample data
uv run fastapi dev                       # http://127.0.0.1:8000/docs  (auto-reload)
uv run pytest                            # tests (uses eco_platform_test, created by docker/postgres-init)
```

Without uv: `pip install -r requirements-dev.txt`, then the same commands without `uv run`
(or `uvicorn app.main:app --reload`).

Create an extra admin with `uv run python -m scripts.create_admin --email you@example.org --name "Your Name"`.
Public sign-up (`POST /auth/register`) always creates **citizens**.

## Project layout

```
app/
  core/        config, database session, JWT + Argon2 security, errors, time helpers, wilaya list
  models/      SQLAlchemy models + enums
  schemas/     Pydantic v2 request/response models
  services/    business logic and transactions (registration, attendance, leaderboard, …)
  api/deps.py  get_current_user, get_current_user_optional, require_admin, require_citizen
  api/v1/      routers: auth, users, events, leaderboard, points, meta/analytics
alembic/       migrations (0001 = full initial schema + ledger trigger, 0002 = cleanup suggestions)
scripts/       create_admin.py
seed.py        sample campaigns across Algiers, Oran, Constantine, Blida, and more
tests/         integration tests against real PostgreSQL (incl. concurrency)
```

## API overview (`/api/v1`)

| Method | Path | Access | Purpose |
|---|---|---|---|
| POST | `/auth/register` · `/auth/login` · `/auth/token` · `/auth/refresh` | public | Sign up, JSON login, OAuth2 form login (Swagger), refresh tokens |
| GET/PATCH | `/users/me` | auth | Profile |
| GET | `/users/me/contributions` | auth | Events attended (tree_planting vs cleanup), hours, points, national & wilaya rank, recent activity |
| GET | `/users/me/registrations` | auth | My registrations |
| GET | `/events` | public | Filters: `activity_type`, `wilaya`, `commune`, `status` (repeatable), `date_from`/`date_to`, `q`, `lat`+`lng`+`radius_km` (nearest first), map viewport `min_lat…max_lng`, `only_available`, `limit`/`offset` |
| GET | `/events/{id}` | public (+ `my_registration_status` with a token) | Details, capacity, spots remaining |
| POST · PATCH | `/events` · `/events/{id}` | admin | Create / update |
| POST | `/events/{id}/cancel` | admin | Cancel the event and its active registrations |
| POST | `/events/{id}/register` · `/cancel-registration` | citizen | Take or release a spot |
| GET | `/events/{id}/attendees` | admin | On-site check-in list with status counts |
| POST | `/events/{id}/verify-attendance` | admin | `{user_ids:[…], no_show_user_ids:[…]}` |
| GET | `/leaderboard` | public | `period=all_time\|monthly`, `wilaya`, `limit`, `offset` |
| GET | `/leaderboard/me` | citizen | `period`, `scope=national\|wilaya` → rank, points, gap to the next rank |
| GET | `/points/history` · `/points/history/{user_id}` | auth · admin | Paginated ledger |
| GET | `/analytics/overview` | admin | Participation analytics by activity type and top wilayas |
| GET | `/meta/wilayas` | public | 58 wilayas (code, name, Arabic name) |
| POST | `/suggestions` | citizen | Multipart `image` (JPG/PNG/WebP, ≤ 8 MB) + `location`. Accepted (201) only if Gemini answers that the place **needs cleaning**; otherwise 422 `image_not_dirty`. 503 `model_unavailable` if Gemini cannot be reached or gives no clear answer |
| GET | `/suggestions` | admin | Citizens' suggestions, newest first. Filters: `q` (location or citizen name), `status=pending\|addressed`, `limit`/`offset` |
| POST | `/suggestions/{id}/address` | admin | `{event_id}`: link the suggestion to the **cleanup** campaign organized for it (status becomes `addressed`) |

Errors use a single format: `{"error": {"code": "event_full", "message": "...", "details": null}}`.

## Citizens' suggestions (photo check with Google Gemini)

- Photos are checked by Google's hosted `gemini-4-hydrogen` model through the Google GenAI SDK (Interactions API); nothing runs locally. The code is in `app/services/gemini_service.py`.
- Set `GEMINI_API_KEY` in `.env` (create a key at https://aistudio.google.com/apikey). `/health` reports `model: ready` when a key is set, `disabled` otherwise; it does not contact Google.
- Gemini must answer `Cleaning Required: YES` or `NO`. YES stores the suggestion; NO refuses it with 422 `image_not_dirty`.
- The free tier allowed 20 requests per day for this model in December 2026. Answers usually take 5 to 20 s.
- Invalid images never reach Gemini. Timeouts (60 s), connection errors, quota limits, an invalid key or an unclear answer return 503 `model_unavailable`, with the reason in `details.model_status` and in the server log. Only Google's 5xx errors are retried, once.
- `dirty_confidence` is always 1.0 for new suggestions, because Gemini gives no score.
- Requests are sent with `store=false`, so photos are not kept in Google's interaction history. Google's own data-use terms still apply.
- Only accepted photos are stored, under `MEDIA_DIR` (default `media/`, a Docker volume), with random file names, and served at `/media/...`.
- Tests fake the Gemini client, so `pytest` needs no key and never calls Google.

## Key business rules & guarantees

- **Capacity can never be exceeded.** Registration locks the event row (`SELECT … FOR UPDATE`), counts spot-holding registrations (`registered` + `attended_verified`), then inserts or reactivates the registration in the same transaction. A unique `(event_id, citizen_id)` constraint is the final safeguard. `tests/test_registration.py` fires 25 concurrent registrations at a 5-spot event; exactly 5 succeed.
- Registration is open only while the event is `upcoming` and has not started. A citizen cannot hold two registrations for events that overlap in time.
- **Points are awarded exactly once.** `verify-attendance` runs in one transaction: it locks the event, updates registrations, inserts ledger rows with `ON CONFLICT (event_id, user_id) DO NOTHING RETURNING user_id`, and increments `total_points` and `monthly_points` with SQL expressions, only for rows actually inserted. Repeated or concurrent calls are safe (tested).
- **Immutable ledger:** a database trigger rejects `UPDATE` and `DELETE` on `points_transactions`.
- After points are awarded, the event's `points_reward` cannot change and the event cannot be cancelled. A `no_show` can be corrected to attended; an attended verification cannot be reversed.
- Attendance can only be verified once the event has started.
- **Monthly points reset automatically.** `users.monthly_points_period` records which month (Africa/Algiers time) the monthly points belong to. Points from an earlier month count as 0, so no cron job is needed.
- Leaderboards rank active citizens with points > 0. Tied citizens share a rank (1, 2, 2, 4).
- A background task (`EVENT_STATUS_SYNC_SECONDS`) moves events from `upcoming` to `ongoing` to `completed` based on the clock. Admins can also move the status forward with PATCH.
- Wilaya inputs are normalised: `"16"`, `"alger"`, `"Algiers"` and `"الجزائر"` all become `Algiers`.
- Geo search applies a bounding-box pre-filter on the indexed `(latitude, longitude)` columns, then an exact Haversine distance, all in SQL (no PostGIS needed).
