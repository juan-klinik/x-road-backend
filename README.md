# X-Road Monitor — Backend API

Centralized monitoring API for the 6 X-Road Security Servers running on-premise
at Mendoza clinics. **Only technical/operational metrics — never patient data.**

## Stack

- Python 3.11 + FastAPI (async)
- PostgreSQL 16 + TimescaleDB hypertable for time-series metrics
- Redis (cache + pub/sub for WebSocket)
- SQLAlchemy 2.0 async + Alembic
- JWT auth with admin/viewer RBAC; bcrypt-hashed API keys for agents
- APScheduler (alert engine + cleanup)
- structlog JSON logging

## Quick start

```bash
cp .env.example .env

# Build + start db, redis, api
docker compose up -d --build

# Run the initial schema migration (creates the TimescaleDB hypertable)
docker compose exec api alembic upgrade head

# Seed: 6 clinics, admin user, alert rules, 24h of fake metrics, certificates
docker compose exec api python -m scripts.seed
# (this prints the cleartext agent API keys ONCE — copy them to your agents)

# Smoke check
curl http://localhost:8000/health

# Login as admin
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@klinik.dev","password":"admin"}'

# Use the access_token from the response
TOKEN=...
curl http://localhost:8000/api/v1/dashboard \
  -H "Authorization: Bearer $TOKEN"
```

OpenAPI docs: <http://localhost:8000/docs>

## Tests

```bash
docker compose exec api pytest -v
```

The test suite truncates the dev database between tests, so run it against a
disposable instance (or a separate `db_test` service if you want isolation).

## Endpoints summary

### Agent (header `X-Agent-Key`)
- `POST /api/agent/metrics` — bulk metric ingestion
- `POST /api/agent/certificates` — full snapshot of certs
- `POST /api/agent/heartbeat` — liveness ping

### Operator (Bearer JWT)
- `POST /api/v1/auth/login` / `refresh` / `me`
- `GET  /api/v1/dashboard` — consolidated state of all clinics (cached)
- `GET  /api/v1/clinics` / `GET /api/v1/clinics/{id}` / `…/metrics`
- `GET  /api/v1/alerts` (filter by status/severity/clinic) / `PATCH /api/v1/alerts/{id}`
- `GET  /api/v1/alerts/rules` / `POST /api/v1/alerts/rules` (admin only)
- `GET  /api/v1/certificates` (sorted by next expiry)
- `WS   /api/v1/ws/dashboard?token=…` — real-time alert events

## Architecture notes

- The `metrics` table is a TimescaleDB hypertable partitioned by `time`. The PK
  `(time, clinic_id, metric_type)` satisfies the TimescaleDB constraint that
  every unique key must include the partition column.
- Dashboard reads come from a Redis snapshot (`dashboard:snapshot`, TTL 30s)
  refreshed proactively every 15s by an APScheduler job, with a DB fallback if
  Redis is unreachable.
- The alert engine runs every 30s. It evaluates each active rule against the
  latest metric per clinic, creates a new `Alert` row when a condition starts
  firing, and auto-resolves when it stops. Notifications dispatch out-of-band
  so a slow webhook can't block evaluation.
- Bcrypt-hashed API keys mean agents present a long random token; the backend
  validates by scanning all active clinics (only 6 — fine for this fleet).

## What's NOT here (by design)

- Any patient data — the platform is forbidden by Argentine law (Ley 25.326,
  Ley de Derechos del Paciente) from touching clinical content.
- Real mTLS PKI generation — env vars for certificates are wired but the certs
  themselves must be issued out-of-band.
- Production deployment manifests (k8s, secrets manager, CI/CD).
