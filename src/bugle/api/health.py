from fastapi import APIRouter
from pydantic import BaseModel

from bugle.core.settings import get_settings

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str = "ok"
    app_name: str


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Liveness probe for load balancers and orchestrators."""
    settings = get_settings()
    return HealthResponse(app_name=settings.app_name)
