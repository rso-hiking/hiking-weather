"""Checks on the generated API documentation (/openapi.json, shown at /docs). R5."""

from app.adapters.memory import InMemoryForecastCache
from app.main import create_app
from tests.fakes import FakeProvider

spec = create_app(InMemoryForecastCache(), FakeProvider()).openapi()
paths = spec["paths"]
forecast = paths["/forecast"]["get"]


def ref(response: dict) -> str:
    return response["content"]["application/json"]["schema"]["$ref"]


def test_errors_are_documented_with_our_error_model():
    error_model = "#/components/schemas/ErrorResponse"
    assert ref(forecast["responses"]["422"]) == error_model
    assert ref(forecast["responses"]["503"]) == error_model
    # FastAPI's default validation error model is replaced.
    assert "HTTPValidationError" not in spec["components"]["schemas"]


def test_forecast_documents_both_kinds_of_answer():
    ok = forecast["responses"]["200"]["content"]["application/json"]

    assert ok["schema"]["$ref"] == "#/components/schemas/ForecastOut"
    assert set(ok["examples"]) == {"available", "notAvailable"}


def test_query_parameters_use_the_public_names():
    names = {parameter["name"] for parameter in forecast["parameters"]}

    assert names == {"lat", "lon", "date"}


def test_every_endpoint_has_a_summary_and_a_tag():
    for path, operations in paths.items():
        for method, operation in operations.items():
            assert operation.get("summary"), f"{method.upper()} {path} has no summary"
            assert operation.get("tags"), f"{method.upper()} {path} has no tag"
