"""Tests for app/config.py: where settings come from and which source wins."""

import pytest

from app.config import Settings

# Environment variables that could be set on the laptop and would change the results.
OUR_VARIABLES = [
    "LOG_LEVEL",
    "OPEN_METEO_URL",
    "OPEN_METEO_TIMEOUT_SECONDS",
    "CACHE_TTL_MINUTES",
    "FORECAST_MAX_DAYS",
]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in OUR_VARIABLES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    """A YAML config file like the one the chart's ConfigMap mounts at /config/app.yaml."""
    path = tmp_path / "app.yaml"
    path.write_text(
        "log_level: WARNING\n"
        "open_meteo_timeout_seconds: 2.5\n"
        "cache_ttl_minutes: 30\n"
        "forecast_max_days: 7\n"
    )
    monkeypatch.setenv("CONFIG_FILE", str(path))
    return path


def settings() -> Settings:
    # _env_file=None: ignore a .env file in the repo, so only env vars + YAML + defaults count.
    return Settings(_env_file=None)


def test_defaults_without_any_config(monkeypatch, tmp_path):
    monkeypatch.setenv("CONFIG_FILE", str(tmp_path / "missing.yaml"))

    s = settings()

    assert s.log_level == "INFO"
    assert s.open_meteo_url == "https://api.open-meteo.com/v1/forecast"
    assert s.open_meteo_timeout_seconds == 5.0
    assert s.cache_ttl_minutes == 180
    assert s.forecast_max_days == 14


def test_values_come_from_the_yaml_file(config_file):
    s = settings()

    assert s.log_level == "WARNING"
    assert s.open_meteo_timeout_seconds == 2.5
    assert s.cache_ttl_minutes == 30
    assert s.forecast_max_days == 7


def test_environment_variable_wins_over_the_yaml_file(config_file, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("CACHE_TTL_MINUTES", "0")

    s = settings()

    assert s.log_level == "DEBUG"
    assert s.cache_ttl_minutes == 0
    assert s.forecast_max_days == 7  # not overridden: still from the file


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LOG_LEVEL", "LOUD"),
        ("OPEN_METEO_TIMEOUT_SECONDS", "0"),
        ("CACHE_TTL_MINUTES", "-1"),
        ("FORECAST_MAX_DAYS", "16"),  # Open-Meteo only goes to today + 15
    ],
)
def test_invalid_value_fails_at_startup(config_file, monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError):
        settings()
