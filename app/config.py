"""All configuration of the weather service, in one place (R14).

Every setting can come from several places. When the same setting is in more than one, the
FIRST source in this list wins:

  1. environment variables (case-insensitive: LOG_LEVEL -> log_level). In Kubernetes the
     secret ones (DATABASE_URL) come from a Secret, and are environment variables too.
  2. a `.env` file in the current folder (only for local runs; never in the image)
  3. the YAML file /config/app.yaml (in Kubernetes: mounted from the chart's ConfigMap).
     Another path can be given with the CONFIG_FILE environment variable.
  4. the defaults below

Settings are read once, when the app starts. After a change, restart the pods (the chart
does this by itself on `helm upgrade`, see helm/templates/deployment.yaml).
"""

import os
from typing import Literal

from pydantic import Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

DEFAULT_CONFIG_FILE = "/config/app.yaml"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str | None = Field(
        default=None,
        description=(
            "SQLAlchemy URL of the weather database (the forecast cache), e.g. "
            "postgresql+psycopg://weather:weather@localhost:5434/weather. If unset, the cache "
            "is kept in memory (lost on restart). Secret (contains a password)."
        ),
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        description="How much the service logs. DEBUG also logs every cache hit.",
    )
    open_meteo_url: str = Field(
        default="https://api.open-meteo.com/v1/forecast",
        description="Open-Meteo's forecast endpoint (free, no API key for non-commercial use).",
    )
    open_meteo_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        description=(
            "How long to wait for Open-Meteo (to connect, and then for each part of the "
            "answer). Slower = the request fails with 503 WEATHER_UNAVAILABLE."
        ),
    )
    cache_ttl_minutes: int = Field(
        default=180,
        ge=0,
        description=(
            "How long a fetched forecast is reused before Open-Meteo is asked again. "
            "0 = always ask Open-Meteo."
        ),
    )
    forecast_max_days: int = Field(
        default=14,
        ge=0,
        # Open-Meteo accepts dates up to today + 15; a larger value would only produce errors.
        le=15,
        description=(
            "Forecasts are given for today up to today + this many days; other days answer "
            '"available": false.'
        ),
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """pydantic-settings asks this which sources to read, and in which order (first wins).

        We keep its usual sources and add the YAML file after the environment, so an
        environment variable can always override the file. A missing file is simply skipped.
        """
        yaml_file = os.environ.get("CONFIG_FILE", DEFAULT_CONFIG_FILE)
        return (
            init_settings,  # Settings(log_level=...) in code: only used by tests
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=yaml_file),
            file_secret_settings,
        )
