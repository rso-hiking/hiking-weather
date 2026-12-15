"""Integration tests: PostgresForecastCache and the migration against a real PostgreSQL.

They need a separate, throwaway database (the tests empty the forecast_cache table!). Skipped
unless TEST_DATABASE_URL is set, so `uv run pytest` works without Docker. See README "Tests".
"""

import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text

from app.adapters.db.cache import PostgresForecastCache
from app.adapters.db.models import ForecastRow
from app.adapters.db.session import create_db_engine, create_session_factory
from app.adapters.memory import InMemoryForecastCache
from app.domain.entities import CachedForecast, DailyForecast, GeoPoint

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="set TEST_DATABASE_URL to run database tests"
)

POINT = GeoPoint(lat=46.38, lon=13.84)
DAY = date(2026, 12, 17)
FETCHED = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
SNOW = DailyForecast(
    weather_code=73,
    temp_min_c=-4.2,
    temp_max_c=-1.6,
    precipitation_mm=6.9,
    precipitation_probability_pct=None,  # nullable column
    wind_max_kmh=14.4,
)


def entry(forecast: DailyForecast = SNOW, fetched_at: datetime = FETCHED):
    return CachedForecast(
        point=POINT,
        day=DAY,
        forecast=forecast,
        source="open-meteo",
        fetched_at=fetched_at,
    )


@pytest.fixture(scope="module")
def session_factory():
    # Run the real migrations, the same way `alembic upgrade head` does.
    # migrations/env.py reads DATABASE_URL, so point it at the test database for this block.
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", TEST_DATABASE_URL)
        command.upgrade(Config(str(REPO_ROOT / "alembic.ini")), "head")

    engine = create_db_engine(TEST_DATABASE_URL)
    yield create_session_factory(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def empty_table(session_factory):
    """Every test starts with an empty cache table."""
    with session_factory.begin() as session:
        session.execute(text("TRUNCATE forecast_cache"))


@pytest.fixture
def cache(session_factory):
    return PostgresForecastCache(session_factory)


def test_unknown_point_and_day_is_none(cache):
    assert cache.get(POINT, DAY) is None


def test_saved_entry_comes_back_unchanged(cache):
    cache.save(entry())

    # Same values and types as saved: floats (not Decimal), None stays None, time in UTC.
    assert cache.get(POINT, DAY) == entry()


def test_saving_again_replaces_the_old_forecast(cache, session_factory):
    newer = DailyForecast(**{**SNOW.__dict__, "temp_max_c": 0.5})
    later = FETCHED + timedelta(hours=4)

    cache.save(entry())
    cache.save(entry(newer, later))

    assert cache.get(POINT, DAY) == entry(newer, later)
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ForecastRow)) == 1


def test_other_days_and_points_are_separate_entries(cache):
    cache.save(entry())

    assert cache.get(POINT, DAY + timedelta(days=1)) is None
    assert cache.get(GeoPoint(lat=46.39, lon=13.84), DAY) is None


def test_behaves_like_the_in_memory_cache(cache):
    """Both adapters implement the same port, so they must give the same answers."""
    memory = InMemoryForecastCache()
    for c in (cache, memory):
        c.save(entry())

    assert cache.get(POINT, DAY) == memory.get(POINT, DAY)


def test_is_available_with_a_running_database(cache):
    assert cache.is_available()


def test_is_not_available_when_the_database_cannot_be_reached():
    # Port 1 on localhost: nothing listens there, so connecting fails right away.
    engine = create_db_engine("postgresql+psycopg://weather:x@127.0.0.1:1/weather")
    broken = PostgresForecastCache(create_session_factory(engine))

    assert not broken.is_available()
