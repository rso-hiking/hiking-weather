"""Health endpoints for Kubernetes probes (R11).

live:  "is the process alive?"  No dependency checks, otherwise a short database outage would
       make Kubernetes restart every pod, which doesn't fix the database.
ready: "may this pod get traffic?"  Checks the database (the forecast cache); while it fails,
       the Service stops sending requests to this pod, but nothing is restarted.

Open-Meteo is deliberately NOT checked: it's outside our cluster, so taking our pods out of
service wouldn't fix it, and while it's down we can still answer from the cache.
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.web.schemas import HealthOut

router = APIRouter(tags=["health"])


# response_model_exclude_none: fields that are None (checks, on /health/live) are left out.
@router.get("/health/live", summary="Liveness probe", response_model_exclude_none=True)
def health_live() -> HealthOut:
    """Returns 200 while the process is running."""
    return HealthOut(status="ok")


@router.get(
    "/health/ready",
    summary="Readiness probe",
    response_model_exclude_none=True,
    responses={
        503: {"model": HealthOut, "description": "The database is not reachable"}
    },
)
def health_ready(request: Request) -> HealthOut:
    """Returns 200 when the database answers, 503 otherwise."""
    if request.app.state.cache.is_available():
        return HealthOut(status="ok", checks={"database": "ok"})
    # A different status code than the declared one: return the response ourselves.
    unavailable = HealthOut(status="unavailable", checks={"database": "down"})
    return JSONResponse(
        status_code=503, content=unavailable.model_dump(exclude_none=True)
    )
