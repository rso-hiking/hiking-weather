"""Weather service entry point: the composition root.

The only place that knows which concrete adapters are used. It builds them,
injects them into the use case and creates the FastAPI app.
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

import httpx
from fastapi import FastAPI

from app.adapters.db.cache import PostgresForecastCache
from app.adapters.db.session import create_db_engine, create_session_factory
from app.adapters.memory import InMemoryForecastCache
from app.adapters.open_meteo import OpenMeteoClient
from app.config import Settings
from app.domain.entities import ForecastWindow
from app.domain.ports import ForecastCache, WeatherProvider
from app.usecases.get_forecast import GetForecast, utc_now
from app.web import health, routes
from app.web.errors import register_error_handlers

logger = logging.getLogger(__name__)

# Shown at the top of /docs (Markdown).
DESCRIPTION = """
Daily weather forecasts for points in Slovenia, from [Open-Meteo](https://open-meteo.com),
cached in this service's own database.

- JSON field names are **camelCase**; coordinates are WGS 84 degrees; days are Slovenian time.
- Days outside the forecast window are not an error: the answer has `"available": false`.
- Every error has the same shape, `{"code": "...", "message": "..."}`. Codes:
  `VALIDATION_ERROR` (422), `WEATHER_UNAVAILABLE` (503).

Weather data by Open-Meteo.com (CC BY 4.0).
"""

# Descriptions of the groups ("tags") the endpoints are listed under in /docs.
TAGS = [
    {"name": "forecast", "description": "Weather forecasts for a point and a day."},
    {"name": "health", "description": "Probes for Kubernetes (liveness, readiness)."},
]


def configure_logging(level: str) -> None:
    """Plain text logs to stdout (structured JSON logs come in Phase 5).

    All our loggers are named app.<module> (logging.getLogger(__name__)), so one level on the
    "app" logger controls all of them. uvicorn's own logs are not affected.
    """
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("app").setLevel(level)


def build_cache(settings: Settings) -> ForecastCache:
    """PostgreSQL when DATABASE_URL is set, otherwise in memory (lost on restart)."""
    if settings.database_url:
        # Never log the URL itself: it contains the database password.
        logger.info("Cache: PostgreSQL")
        engine = create_db_engine(settings.database_url)
        return PostgresForecastCache(create_session_factory(engine))
    logger.info("Cache: in memory (DATABASE_URL is not set)")
    return InMemoryForecastCache()


def build_provider(settings: Settings) -> WeatherProvider:
    """Open-Meteo over HTTP. The timeout applies to connecting and to each read, so a hanging
    Open-Meteo makes our request fail after a few seconds instead of hanging too."""
    http = httpx.Client(timeout=settings.open_meteo_timeout_seconds)
    return OpenMeteoClient(settings.open_meteo_url, http)


def create_app(
    cache: ForecastCache | None = None,
    provider: WeatherProvider | None = None,
    settings: Settings | None = None,
    clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    """Build the app. Tests can pass their own cache, provider, settings and clock."""
    if settings is None:
        settings = Settings()
    configure_logging(settings.log_level)
    logger.info(
        "Config: log level %s, Open-Meteo timeout %ss, cache TTL %s min, "
        "forecast window %s days",
        settings.log_level,
        settings.open_meteo_timeout_seconds,
        settings.cache_ttl_minutes,
        settings.forecast_max_days,
    )
    if cache is None:
        cache = build_cache(settings)
    if provider is None:
        provider = build_provider(settings)

    app = FastAPI(
        title="Weather service",
        description=DESCRIPTION,
        version="0.1.0",
        openapi_tags=TAGS,
    )
    app.state.cache = cache  # for the readiness probe (web/health.py)
    app.state.get_forecast = GetForecast(
        provider=provider,
        cache=cache,
        window=ForecastWindow(max_days=settings.forecast_max_days),
        cache_ttl=timedelta(minutes=settings.cache_ttl_minutes),
        clock=clock,
    )

    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(routes.router)
    return app


app = create_app()
