"""HTTP layer tests: the real app with a fake provider, the in-memory cache and a fake clock.

FastAPI's TestClient calls the app in-process (no real port, no network).
"""

from fastapi.testclient import TestClient

from app.adapters.memory import InMemoryForecastCache
from app.config import Settings
from app.main import create_app
from tests.fakes import FakeClock, FakeProvider


def make_client(
    provider: FakeProvider | None = None,
    cache: InMemoryForecastCache | None = None,
) -> TestClient:
    app = create_app(
        cache=cache or InMemoryForecastCache(),
        provider=provider or FakeProvider(),
        # Fixed settings, so a .env file or environment variables can't change the tests.
        settings=Settings(
            _env_file=None,
            log_level="INFO",
            cache_ttl_minutes=180,
            forecast_max_days=14,
        ),
        clock=FakeClock(),  # "now" = 15 Dec 2026, 10:00 in Ljubljana
    )
    return TestClient(app)


def test_forecast_json_shape():
    response = make_client().get(
        "/forecast", params={"lat": 46.3783, "lon": 13.8367, "date": "2026-12-20"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "lat": 46.38,
        "lon": 13.84,
        "date": "2026-12-20",
        "available": True,
        "forecast": {
            "weatherCode": 0,
            "tempMinC": -3.5,
            "tempMaxC": 4.0,
            "precipitationMm": 0.0,
            "precipitationProbabilityPct": 5,
            "windMaxKmh": 12.0,
        },
        "source": "fake",
        "fetchedAt": "2026-12-15T09:00:00Z",
    }


def test_day_too_far_ahead_is_200_with_available_false():
    response = make_client().get(
        "/forecast", params={"lat": 46.38, "lon": 13.84, "date": "2027-02-01"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "lat": 46.38,
        "lon": 13.84,
        "date": "2027-02-01",
        "available": False,
        "forecast": None,
        "source": "fake",
        "fetchedAt": None,
    }


def test_second_request_is_answered_from_the_cache():
    provider = FakeProvider()
    client = make_client(provider)
    params = {"lat": 46.38, "lon": 13.84, "date": "2026-12-20"}

    client.get("/forecast", params=params)
    client.get("/forecast", params=params)

    assert len(provider.calls) == 1


def test_provider_down_is_503_weather_unavailable():
    response = make_client(FakeProvider(fail=True)).get(
        "/forecast", params={"lat": 46.38, "lon": 13.84, "date": "2026-12-20"}
    )

    assert response.status_code == 503
    assert response.json() == {
        "code": "WEATHER_UNAVAILABLE",
        "message": "The fake provider is down.",
    }


def test_missing_parameter_is_422_validation_error():
    response = make_client().get("/forecast", params={"lat": 46.38, "lon": 13.84})

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert "query.date" in response.json()["message"]


def test_latitude_out_of_range_is_422():
    response = make_client().get(
        "/forecast", params={"lat": 91, "lon": 13.84, "date": "2026-12-20"}
    )

    assert response.status_code == 422
    assert "query.lat" in response.json()["message"]


def test_badly_written_date_is_422():
    response = make_client().get(
        "/forecast", params={"lat": 46.38, "lon": 13.84, "date": "20.12.2026"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_health_live():
    assert make_client().get("/health/live").json() == {"status": "ok"}


def test_health_ready_when_the_cache_is_available():
    assert make_client().get("/health/ready").json() == {
        "status": "ok",
        "checks": {"database": "ok"},
    }


class BrokenCache(InMemoryForecastCache):
    """Behaves like a cache whose database is down."""

    def is_available(self) -> bool:
        return False


def test_health_ready_is_503_when_the_database_is_down():
    response = make_client(cache=BrokenCache()).get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "checks": {"database": "down"}}


def test_health_ready_does_not_depend_on_open_meteo():
    """Open-Meteo down must not take our pods out of service (see web/health.py)."""
    response = make_client(FakeProvider(fail=True)).get("/health/ready")

    assert response.status_code == 200
