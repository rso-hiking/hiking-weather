# hiking-weather

Weather service of the hiking planner: **"what will the weather be at this point on this day?"**
It asks [Open-Meteo](https://open-meteo.com) (free, no API key) and keeps each answer in its own
PostgreSQL database for a few hours (a cache), so repeated questions don't go to Open-Meteo again.
The `plans` service calls it for the forecast of every stage of a trip.

Python 3.12, FastAPI, clean architecture (same layout as `hiking-catalog`):

```
app/domain/     GeoPoint, DailyForecast, ForecastWindow (which days), ports WeatherProvider + ForecastCache
app/usecases/   GetForecast: window check → cache (if fresh) → else Open-Meteo → save in cache
app/adapters/   open_meteo.py (httpx), db/ (PostgreSQL cache), memory.py (in-memory cache)
app/web/        GET /forecast, health probes, error model
app/main.py     composition root: picks the adapters, builds the app
```

## Shortcuts (Makefile)

`make help` lists all targets; `make -n <target>` prints the commands without running them.

```bash
make check            # lint + unit tests + helm lint (the same checks as CI)
make db-start         # local PostgreSQL container weather-db on port 5434
make migrate          # create/update the tables
make run              # http://localhost:8005/docs
make test-db          # all tests including the database tests
```

## Run locally

```bash
uv sync
cp .env.example .env          # then edit if needed (git-ignored)
uv run uvicorn app.main:app --reload --port 8005
# http://localhost:8005/docs
curl "http://localhost:8005/forecast?lat=46.3783&lon=13.8367&date=$(date -d '+2 days' +%F)"
```

Without `DATABASE_URL` the cache is kept in memory (lost on restart); everything else works the same.

## Configuration

All settings are in `app/config.py`. A value comes from the first of these that has it:
environment variable > `.env` file > `/config/app.yaml` (in Kubernetes, from the chart's ConfigMap)
> default. Settings are read once at startup. Full reference for all services:
`hiking-platform/docs/config-reference.md`.

| Variable | YAML key / chart value | Default | Meaning |
|---|---|---|---|
| `DATABASE_URL` | none (secret) | unset (in-memory cache) | SQLAlchemy URL of the weather DB, e.g. `postgresql+psycopg://weather:weather@localhost:5434/weather` |
| `LOG_LEVEL` | `log_level` / `config.logLevel` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. `DEBUG` also logs every cache hit |
| `OPEN_METEO_URL` | `open_meteo_url` / `config.openMeteo.url` | `https://api.open-meteo.com/v1/forecast` | Open-Meteo's forecast endpoint |
| `OPEN_METEO_TIMEOUT_SECONDS` | `open_meteo_timeout_seconds` / `config.openMeteo.timeoutSeconds` | `5` | how long to wait for Open-Meteo; slower = `503 WEATHER_UNAVAILABLE` |
| `CACHE_TTL_MINUTES` | `cache_ttl_minutes` / `config.cacheTtlMinutes` | `180` | how long a fetched forecast is reused; `0` = always ask Open-Meteo |
| `FORECAST_MAX_DAYS` | `forecast_max_days` / `config.forecastMaxDays` | `14` | forecasts for today .. today + N days (0-15); other days answer `"available": false` |
| `CONFIG_FILE` | | `/config/app.yaml` | path of the YAML config file |

## Database

The service owns one table, `forecast_cache`: one row per (rounded point, day), primary key
`(lat, lon, forecast_date)`. A newer forecast for the same point and day replaces the old row (upsert).
There is no seed data: the cache starts empty and fills itself.

```bash
# 1. PostgreSQL 16 in Docker on port 5434 (once; afterwards: docker start weather-db)
make db-start
# 2. Config
cp .env.example .env
# 3. Create/update the tables (runs migrations/versions/*)
uv run alembic upgrade head
# Look inside
make psql        # then: select * from forecast_cache;
```

Changing the schema: edit `app/adapters/db/models.py`, then `make migration MSG="..."`, **read the
generated file**, `make migrate`, and `make migrate-check` ("No new upgrade operations detected").

## Run with Docker

```bash
docker build -t hiking-weather:dev .
# Uses the weather-db container from "Database" above. Inside a container "localhost" is the
# container itself, so we reach the laptop's port 5434 via host.docker.internal.
docker run --rm -p 8005:8000 \
  -e DATABASE_URL=postgresql+psycopg://weather:weather@host.docker.internal:5434/weather \
  --add-host=host.docker.internal:host-gateway hiking-weather:dev
# Migrations from the same image: ... hiking-weather:dev alembic upgrade head
```

In Docker Compose (`hiking-platform/local`) the job `weather-migrate` runs the migrations, then the
service starts on `localhost:8005`.

## Deploy to Kubernetes (Helm)

The chart in `helm/` is a copy of the catalog chart. Differences: plain `postgres:16` (no PostGIS),
only one initContainer after `wait-for-db` (`migrate`; no seed), and the weather settings in the
ConfigMap.

```bash
# kind (from this folder; the password must be the same on every upgrade)
docker build -t hiking-weather:dev . && kind load docker-image hiking-weather:dev --name rso
helm upgrade --install weather helm -f helm/values-dev.yaml \
  --set postgresql.auth.password=<password> -n dev --create-namespace --kube-context kind-rso
kubectl --context kind-rso -n dev port-forward svc/weather 8005:8000      # http://localhost:8005/docs
```

Or from `hiking-platform`: `make kind-build kind-deploy SVC=weather`.

| Value | dev (kind) | prod (AKS) |
|---|---|---|
| `replicaCount` | 1 | 2 |
| `image` | `hiking-weather:dev`, `pullPolicy: Never` (`kind load`) | `rsohikingacr.azurecr.io/hiking-weather:<commit SHA>` (set by CI), `IfNotPresent` |
| `config.logLevel` | `DEBUG` | `INFO` |
| `postgresql.enabled` | `true` (password from `--set`) | `true`, TEMPORARY until Phase 3 (password from the GitHub secret) |
| `resources` | none | requests 50m CPU / 128Mi, limit 256Mi |

Probes: startup and liveness on `/health/live`, readiness on `/health/ready` (checks the database
only, **not** Open-Meteo: it's outside the cluster, and without it we can still answer from the cache).

## CI/CD

GitHub Actions workflow: `.github/workflows/ci-cd.yml` (same as the catalog's).

| Event | Jobs |
|---|---|
| pull request, push to `dev` | `test`: `ruff check`, `ruff format --check`, `pytest` (unit tests), OpenAPI export (artifact `openapi`), `helm lint` with dev and prod values |
| push to `main` (a merged PR `dev` → `main`), or "Run workflow" on `main` | `test`, then `deploy-prod`: build the image, push it to ACR as `hiking-weather:<commit SHA>`, `helm upgrade --install weather` into namespace `prod` with `values-prod.yaml` |

Azure login uses **OIDC** (no stored password): the managed identity `hiking-ci` has a federated
credential for this repo + the GitHub environment `prod`.

| Name | Where | Type | Value |
|---|---|---|---|
| `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | org | secrets | the identity `hiking-ci`, tenant, subscription |
| `ACR_NAME`, `AKS_RESOURCE_GROUP`, `AKS_CLUSTER_NAME` | org | variables | `rsohikingacr`, `rso-rg`, `rso-cluster` |
| `WEATHER_DB_PASSWORD` | environment `prod` of this repo | secret | password of the temporary in-cluster prod database (random; until Phase 3) |

The environment `prod` may only be used from the `main` branch. The AKS cluster must be running,
otherwise the deploy job fails. Rollback: `helm --kube-context rso-cluster -n prod rollback weather <revision>`.

## Tests

```bash
uv run pytest                    # unit tests: fake Open-Meteo, in-memory cache, fake clock (DB tests skipped)
make db-start && make test-db    # + database tests against weather_test (they empty the table!)
```

- `tests/unit/test_get_forecast.py`: the use case (cache hit, expired entry, TTL 0, window edges,
  "today" in Slovenian time, provider down).
- `tests/unit/test_open_meteo_client.py`: the Open-Meteo adapter with `httpx.MockTransport` (a fake
  network): request parameters, null values, error status, timeout, unexpected answers.
- `tests/unit/test_forecast_api.py`, `test_openapi.py`, `test_config.py`: HTTP layer, docs, settings.
- `tests/integration/test_postgres_cache.py`: the migration + the PostgreSQL cache (only with
  `TEST_DATABASE_URL`).

## API

Docs: `/docs` (Swagger UI), `/openapi.json`, or `make openapi`. The contract the `plans` service
relies on: `hiking-platform/docs/api/weather.md`.

| Endpoint | Answer |
|---|---|
| `GET /forecast?lat=46.38&lon=13.84&date=2026-12-20` | `200` forecast (see below); `422 VALIDATION_ERROR`; `503 WEATHER_UNAVAILABLE` |
| `GET /health/live` | `200 {"status": "ok"}` |
| `GET /health/ready` | `200` / `503` with `{"checks": {"database": "ok" \| "down"}}` |

```json
{
  "lat": 46.38, "lon": 13.84, "date": "2026-12-20",
  "available": true,
  "forecast": {
    "weatherCode": 73, "tempMinC": -4.2, "tempMaxC": -1.6,
    "precipitationMm": 6.9, "precipitationProbabilityPct": 100, "windMaxKmh": 14.4
  },
  "source": "open-meteo",
  "fetchedAt": "2026-12-15T10:02:00Z"
}
```

For a day in the past or more than `FORECAST_MAX_DAYS` ahead: still `200`, with `"available": false`,
`"forecast": null`, `"fetchedAt": null`.

Weather data by [Open-Meteo.com](https://open-meteo.com) (CC BY 4.0).
