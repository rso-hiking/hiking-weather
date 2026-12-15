"""Business errors. The web layer (app/web/errors.py) maps each one to an HTTP status."""


class DomainError(Exception):
    """Base class: every business error has a stable machine-readable code."""

    code = "DOMAIN_ERROR"


class WeatherUnavailable(DomainError):
    """The weather provider could not give a forecast: it is down, too slow, or its answer
    makes no sense. The web layer turns this into a 503 (try again later)."""

    code = "WEATHER_UNAVAILABLE"
