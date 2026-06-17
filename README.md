# URL Shortener

A FastAPI URL shortener with a cache-backed redirect path, JWT auth, click
analytics, custom aliases, expiry, bulk creation, rate limiting, and a domain
blocklist. Built around a clean read/write split so redirects stay fast under load.

## Highlights

- **Separated read/write paths** — the write service ([app/services/write.py](app/services/write.py)) validates and allocates codes; the read service ([app/services/read.py](app/services/read.py)) is a tight cache→DB lookup tuned for fast redirects.
- **NoSQL data layer** — MongoDB via `motor`, with the `short_code` used as the document `_id` for O(1) lookups, plus a TTL index that auto-deletes expired links.
- **Cache** — Redis in front of every redirect, with negative caching for misses/expired codes. If Redis is unavailable the app **fails open** and runs without a cache ([app/db.py](app/db.py)).
- **ID generation** — atomic Mongo counter + base62 encode + a multiplicative scramble, so codes are collision-free across replicas yet non-sequential ([app/id_generator.py](app/id_generator.py)).
- **Custom aliases**, optional **expiry**, **bulk API** (up to 100/call), and **analytics** (total clicks, recent clicks, by-day rollup).
- **Auth** (JWT) for managing your links; anonymous shortening is also allowed, with stricter rate limits.
- **Rate limiting** — Redis sliding-window, per user / per IP ([app/rate_limit.py](app/rate_limit.py)).
- **Blocklist** — rejects known-bad domains (and any subdomain) plus URLs pointing back at the service ([app/blocklist.py](app/blocklist.py)).

## Requirements

- Python 3.10+
- MongoDB and Redis (Redis optional but recommended — see fail-open note above)
- Docker (optional, for the bundled `docker-compose.yml`)

## Run it

```bash
# 1. start MongoDB + Redis
docker-compose up -d

# 2. python deps
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. config
cp .env.example .env        # then edit JWT_SECRET before any real use

# 4. run
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the Swagger UI, or hit
http://localhost:8000/health for a liveness check.

## Configuration

All settings load from `.env` (see [.env.example](.env.example)). Key ones:

| Variable | Default | Purpose |
|---|---|---|
| `APP_BASE_URL` | `http://localhost:8000` | Used to build returned `short_url`s and to self-block. |
| `JWT_SECRET` | `change-me…` | **Change before production.** Signs JWTs. |
| `JWT_EXPIRES_MINUTES` | `1440` | Token lifetime. |
| `MONGO_URL` / `MONGO_DB` | localhost / `url_shortener` | MongoDB connection. |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection. |
| `RATE_LIMIT_ANON_PER_MIN` | `20` | Anonymous create limit. |
| `RATE_LIMIT_USER_PER_MIN` | `120` | Authenticated create limit. |
| `RATE_LIMIT_REDIRECT_PER_MIN` | `600` | Per-client redirect limit. |
| `SHORT_CODE_MIN_LEN` | `6` | Minimum generated code length. |

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | — | Create an account; returns a JWT (201). |
| POST | `/auth/login` | — | Authenticate; returns a JWT. |
| GET | `/auth/me` | required | Current user profile. |
| POST | `/api/shorten` | optional | Create one short link (201). |
| POST | `/api/shorten/bulk` | optional | Up to 100 links; per-item success/error. |
| GET | `/api/links` | required | List your links (newest first; `limit`/`skip`). |
| GET | `/api/links/{code}` | required | Link metadata. |
| GET | `/api/links/{code}/stats` | required | Analytics. |
| DELETE | `/api/links/{code}` | required | Delete a link (204). |
| GET/HEAD | `/{code}` | — | 302 redirect to destination (404/410 if missing/expired). |
| GET | `/health` | — | Liveness. |

### Request notes

- **Auth bodies are JSON**: `{"email": "...", "password": "..."}`. Password is 8–128 chars.
- **`custom_alias`** (optional): 3–32 chars, letters/digits/`-`/`_` only. `409` if taken.
- **`expires_at`** (optional): ISO 8601, must be in the future.
- Authenticate requests with `Authorization: Bearer <token>`.

## Quick demo

```bash
# anonymous shorten
curl -s -X POST http://localhost:8000/api/shorten \
  -H 'Content-Type: application/json' \
  -d '{"long_url": "https://example.com/some/very/long/path"}' | jq

# follow the redirect (use the short_code from the response above)
curl -i http://localhost:8000/<short_code>

# register (returns a token directly) + authenticated shorten with a custom alias
TOKEN=$(curl -s -X POST http://localhost:8000/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"hunter2hunter2"}' | jq -r .access_token)

curl -s -X POST http://localhost:8000/api/shorten \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"long_url":"https://wikipedia.org","custom_alias":"wiki"}' | jq

# analytics for a link you own
curl -s http://localhost:8000/api/links/wiki/stats \
  -H "Authorization: Bearer $TOKEN" | jq
```

## How it works

**Creating a link** ([app/services/write.py](app/services/write.py)): the URL is
checked against the blocklist and self-host rules, an expiry-in-the-past is
rejected, then either the custom alias is reserved or a new code is allocated
from the atomic Mongo counter. The doc is stored with the code as `_id` and the
destination is warmed into Redis.

**Redirecting** ([app/services/read.py](app/services/read.py) +
[app/routers/redirect.py](app/routers/redirect.py)): Redis is checked first
(including negative markers for missing/expired), falling back to MongoDB and
back-filling the cache. A `302` (not `301`) is returned so browser caching
doesn't poison analytics. The click is recorded via a FastAPI `BackgroundTask`,
off the redirect path.

**Codes** ([app/id_generator.py](app/id_generator.py)): `counter_start` is set to
`62**6` so every counter-based code is at least 6 chars; the counter value is
multiplied by a constant coprime with the base (bijective) so sequential
allocations don't produce guessable, sequential codes.

## Project layout

```
app/
  main.py            # app setup, lifespan (DB connect + blocklist seed), /health
  config.py          # pydantic-settings, loaded from .env
  db.py              # Mongo + Redis clients, index setup, fail-open Redis
  auth.py            # JWT create/decode, bcrypt hashing, optional/required deps
  id_generator.py    # atomic counter → base62 → scramble
  blocklist.py       # seeded bad-domain list + self-target guard
  rate_limit.py      # Redis sliding-window limiter
  models.py          # pydantic request/response schemas
  routers/           # auth, shorten, links, redirect
  services/          # write, read, analytics
```

## Architecture mapping

| Component | Where it lives |
|---|---|
| Rate limiting | [app/rate_limit.py](app/rate_limit.py) |
| Write service | [app/services/write.py](app/services/write.py) + [app/routers/shorten.py](app/routers/shorten.py) |
| Read service | [app/services/read.py](app/services/read.py) + [app/routers/redirect.py](app/routers/redirect.py) |
| Analytics | [app/services/analytics.py](app/services/analytics.py) — fire-and-forget via BackgroundTasks |
| ID generation | [app/id_generator.py](app/id_generator.py) |
| Cache | [app/db.py](app/db.py) Redis client; used in the read/write services |
| Blocklist | [app/blocklist.py](app/blocklist.py) |

## Not implemented (infra, not code)

- Multi-region deployment / geo-routing
- CDN in front of redirects
- A real malware feed (e.g. Google Safe Browsing) — only a local seeded blocklist
- Geo-IP enrichment of click events
- A durable analytics queue (Kafka/SQS) — uses in-process BackgroundTasks instead
