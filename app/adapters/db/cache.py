"""PostgreSQL implementation of the ForecastCache port."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.db.models import ForecastRow
from app.domain.entities import CachedForecast, DailyForecast, GeoPoint
from app.domain.ports import ForecastCache

# The forecast values: the same names in ForecastRow and in DailyForecast.
_FORECAST_FIELDS = (
    "weather_code",
    "temp_min_c",
    "temp_max_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "wind_max_kmh",
)


def _key(point: GeoPoint) -> tuple[Decimal, Decimal]:
    """The point as exact decimals with 2 digits (46.38), matching the NUMERIC(5, 2) columns.
    The use case already rounded it; formatting with :.2f just makes the type exact."""
    return Decimal(f"{point.lat:.2f}"), Decimal(f"{point.lon:.2f}")


class PostgresForecastCache(ForecastCache):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, point: GeoPoint, day: date) -> CachedForecast | None:
        lat, lon = _key(point)
        # A lookup by the full primary key: at most one row.
        stmt = select(ForecastRow).where(
            ForecastRow.lat == lat,
            ForecastRow.lon == lon,
            ForecastRow.forecast_date == day,
        )
        with self._session_factory() as session:
            row = session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        # Translate the row into domain objects (Decimal -> float for the point).
        return CachedForecast(
            point=GeoPoint(lat=float(row.lat), lon=float(row.lon)),
            day=row.forecast_date,
            forecast=DailyForecast(
                **{field: getattr(row, field) for field in _FORECAST_FIELDS}
            ),
            source=row.source,
            fetched_at=row.fetched_at,
        )

    def save(self, entry: CachedForecast) -> None:
        lat, lon = _key(entry.point)
        values = {
            **{field: getattr(entry.forecast, field) for field in _FORECAST_FIELDS},
            "source": entry.source,
            "fetched_at": entry.fetched_at,
        }
        # INSERT ... ON CONFLICT (lat, lon, forecast_date) DO UPDATE SET ...  = an upsert:
        # a new row the first time, afterwards the old forecast is overwritten with the new one.
        # Safe when two requests for the same point and day save at the same moment.
        stmt = (
            insert(ForecastRow)
            .values(lat=lat, lon=lon, forecast_date=entry.day, **values)
            .on_conflict_do_update(
                index_elements=["lat", "lon", "forecast_date"], set_=values
            )
        )
        # .begin(): open a session + transaction, COMMIT at the end (ROLLBACK on an error).
        with self._session_factory.begin() as session:
            session.execute(stmt)

    def is_available(self) -> bool:
        """Run the smallest possible query. Any database error (down, wrong password,
        network) means "not available"; the readiness probe turns that into a 503."""
        try:
            with self._session_factory() as session:
                session.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError:
            return False
