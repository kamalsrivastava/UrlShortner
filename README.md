# URL Shortener

A FastAPI-based URL shortener implementing the HLD discussed:

- **Separated read/write paths** — write service validates + allocates codes; read service is a tight cache→DB lookup tuned for sub-100ms redirects.
- **NoSQL data layer** — MongoDB (`motor`) keyed by `short_code` for O(1) lookups, with TTL-based auto-expiry.
- **Cache** — Redis with LRU-friendly TTLs in front of every redirect, plus negative caching for misses.
- **ID generation** — atomic Mongo counter + base62 encode + multiplicative scramble (collision-free across replicas, non-sequential output).
- **Custom aliases**, optional **expiry**, **bulk API**, **analytics** (click count, recent clicks, by-day rollup).
- **Auth** (JWT) for managing your links; anonymous shortening also supported with stricter limits.
- **Rate limiting** (Redis sliding window) per user / per IP.
- **Blocklist** for known phishing / self-targeting URLs.

## Run it

```bash
# 1. start MongoDB + Redis
docker-compose up -d

# 2. python deps
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. config
cp .env.example .env

# 4. run
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the Swagger UI.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/register` | — | Create an account |
| POST | `/auth/login` | — | Get JWT |
| GET | `/auth/me` | required | Current user |
| POST | `/api/shorten` | optional | Create one short link |
| POST | `/api/shorten/bulk` | optional | Up to 100 in one call |
| GET | `/api/links` | required | List your links |
| GET | `/api/links/{code}` | required | Link metadata |
| GET | `/api/links/{code}/stats` | required | Analytics |
| DELETE | `/api/links/{code}` | required | Delete |
| GET | `/{code}` | — | Redirect to destination |
| GET | `/health` | — | Liveness |

## Quick demo

```bash
# anonymous shorten
curl -s -X POST http://localhost:8000/api/shorten \
  -H 'Content-Type: application/json' \
  -d '{"long_url": "https://example.com/some/very/long/path"}' | jq

# follow the redirect
curl -i http://localhost:8000/<short_code>

# register + authenticated shorten with a custom alias
TOKEN=$(curl -s -X POST http://localhost:8000/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"hunter2hunter2"}' | jq -r .access_token)

curl -s -X POST http://localhost:8000/api/shorten \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"long_url":"https://wikipedia.org","custom_alias":"wiki"}' | jq

curl -s http://localhost:8000/api/links/wiki/stats \
  -H "Authorization: Bearer $TOKEN" | jq
```

## Mapping back to the HLD

| HLD component | Where it lives |
|---|---|
| API gateway / rate limiting | [app/rate_limit.py](app/rate_limit.py), middleware in routers |
| Write Service | [app/services/write.py](app/services/write.py) + [app/routers/shorten.py](app/routers/shorten.py) |
| Read Service | [app/services/read.py](app/services/read.py) + [app/routers/redirect.py](app/routers/redirect.py) |
| Analytics Service | [app/services/analytics.py](app/services/analytics.py) — fire-and-forget via FastAPI BackgroundTasks |
| ID Generation Service | [app/id_generator.py](app/id_generator.py) — atomic Mongo counter, base62, scrambled |
| Cache | [app/db.py](app/db.py) Redis client; used in services/read.py and write.py |
| Blocklist | [app/blocklist.py](app/blocklist.py) |

## Things explicitly *not* implemented (need infra, not code)

- Multi-region deployment / geo-routing
- CDN in front of redirects
- Real malware feed (Google Safe Browsing) — only a local seeded blocklist
- Geo-IP enrichment of click events
- Durable analytics queue (Kafka/SQS) — using in-process BackgroundTasks instead
