"""Database tables of the weather service (SQLAlchemy ORM models).

These classes describe the *database* shape. They are not the domain entities: the cache
adapter (cache.py) translates rows into domain `CachedForecast` objects, so the domain never
sees SQL. Alembic compares these models with the real database to generate migrations.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Parent class of all tables; `Base.metadata` is the list of tables Alembic knows about."""


class ForecastRow(Base):
    """One cached forecast: the weather of one day at one (rounded) point.

    The primary key is (lat, lon, forecast_date): at most one entry per point and day. A newer
    forecast for the same point and day replaces the old row (upsert in cache.py).
    """

    __tablename__ = "forecast_cache"

    # NUMERIC(5, 2) = an exact decimal with 2 digits after the point (46.38, 13.84). Exact,
    # unlike a float, so comparing keys with "=" is always safe.
    lat: Mapped[Decimal] = mapped_column(Numeric(5, 2), primary_key=True)
    lon: Mapped[Decimal] = mapped_column(Numeric(5, 2), primary_key=True)
    forecast_date: Mapped[date] = mapped_column(primary_key=True)
    # Mapped[X | None] -> nullable column: Open-Meteo may have no value for a day.
    weather_code: Mapped[int | None]
    temp_min_c: Mapped[float | None]
    temp_max_c: Mapped[float | None]
    precipitation_mm: Mapped[float | None]
    precipitation_probability_pct: Mapped[int | None]
    wind_max_kmh: Mapped[float | None]
    source: Mapped[str] = mapped_column(String(50))  # e.g. "open-meteo"
    # When the forecast was fetched from the source; decides if it is still fresh (TTL).
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
