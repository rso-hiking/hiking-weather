"""Unit tests for the GetForecast use case: a fake provider, the in-memory cache, a fake clock.
No network, no database."""

from datetime import UTC, datetime, timedelta

import pytest

from app.adapters.memory import InMemoryForecastCache
from app.domain.entities import ForecastWindow, GeoPoint
from app.domain.errors import WeatherUnavailable
from app.usecases.get_forecast import GetForecast
from tests.fakes import NOW, SUNNY, TODAY, FakeClock, FakeProvider

TRIGLAV = GeoPoint(lat=46.3783, lon=13.8367)


def make_use_case(
    provider: FakeProvider,
    clock: FakeClock | None = None,
    cache: InMemoryForecastCache | None = None,
    ttl_minutes: int = 180,
    max_days: int = 14,
) -> GetForecast:
    return GetForecast(
        provider=provider,
        cache=cache or InMemoryForecastCache(),
        window=ForecastWindow(max_days=max_days),
        cache_ttl=timedelta(minutes=ttl_minutes),
        clock=clock or FakeClock(),
    )


def test_first_request_asks_the_provider():
    provider = FakeProvider()

    result = make_use_case(provider).execute(TRIGLAV, TODAY)

    assert result.available
    assert result.forecast == SUNNY
    assert result.source == "fake"
    assert result.fetched_at == NOW
    assert len(provider.calls) == 1


def test_the_point_is_rounded_to_two_decimals():
    provider = FakeProvider()

    result = make_use_case(provider).execute(TRIGLAV, TODAY)

    assert result.point == GeoPoint(lat=46.38, lon=13.84)
    # The provider is asked for the rounded point too, so the cache key and the forecast match.
    assert provider.calls == [(GeoPoint(lat=46.38, lon=13.84), TODAY)]


def test_second_request_within_the_ttl_comes_from_the_cache():
    provider = FakeProvider()
    clock = FakeClock()
    use_case = make_use_case(provider, clock, ttl_minutes=180)

    use_case.execute(TRIGLAV, TODAY)
    clock.advance(minutes=179)
    result = use_case.execute(TRIGLAV, TODAY)

    assert len(provider.calls) == 1
    # The answer says when the forecast was really fetched, not when it was served.
    assert result.fetched_at == NOW


def test_nearby_points_share_one_cache_entry():
    provider = FakeProvider()
    use_case = make_use_case(provider)

    use_case.execute(GeoPoint(lat=46.3812, lon=13.8391), TODAY)
    use_case.execute(GeoPoint(lat=46.3788, lon=13.8402), TODAY)  # ~300 m away

    assert len(provider.calls) == 1


def test_an_entry_older_than_the_ttl_is_fetched_again():
    provider = FakeProvider()
    clock = FakeClock()
    use_case = make_use_case(provider, clock, ttl_minutes=180)

    use_case.execute(TRIGLAV, TODAY)
    clock.advance(minutes=180)
    result = use_case.execute(TRIGLAV, TODAY)

    assert len(provider.calls) == 2
    assert result.fetched_at == NOW + timedelta(minutes=180)


def test_ttl_zero_means_always_ask_the_provider():
    provider = FakeProvider()
    use_case = make_use_case(provider, ttl_minutes=0)

    use_case.execute(TRIGLAV, TODAY)
    use_case.execute(TRIGLAV, TODAY)

    assert len(provider.calls) == 2


def test_last_day_of_the_window_is_available():
    provider = FakeProvider()

    result = make_use_case(provider, max_days=14).execute(
        TRIGLAV, TODAY + timedelta(days=14)
    )

    assert result.available


@pytest.mark.parametrize("days", [15, 60, -1])
def test_days_outside_the_window_are_not_available(days):
    provider = FakeProvider()

    result = make_use_case(provider, max_days=14).execute(
        TRIGLAV, TODAY + timedelta(days=days)
    )

    assert not result.available
    assert result.forecast is None
    assert result.fetched_at is None
    assert result.source == "fake"
    assert provider.calls == []  # not even asked


def test_today_is_the_day_in_slovenia_not_in_utc():
    # 23:30 UTC on 15 Dec = 00:30 on 16 Dec in Ljubljana: the 15th is already in the past.
    clock = FakeClock(datetime(2026, 12, 15, 23, 30, tzinfo=UTC))
    use_case = make_use_case(FakeProvider(), clock)

    assert not use_case.execute(TRIGLAV, TODAY).available
    assert use_case.execute(TRIGLAV, TODAY + timedelta(days=1)).available


def test_provider_failure_is_passed_on_and_nothing_is_cached():
    cache = InMemoryForecastCache()
    use_case = make_use_case(FakeProvider(fail=True), cache=cache)

    with pytest.raises(WeatherUnavailable):
        use_case.execute(TRIGLAV, TODAY)
    assert cache.get(TRIGLAV.rounded(), TODAY) is None
