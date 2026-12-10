from fastapi import APIRouter, Depends, Request

from nasj_ai.core.security import require_service_key
from nasj_ai.wellness.kumo_status import KumoRuntimeStatus, get_kumo_runtime_status

# Service-authenticated versioned API. Feature routers are included here.
router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_service_key)])


@router.get("/wellness/kumo/status", tags=["wellness"])
def kumo_status(request: Request) -> KumoRuntimeStatus:
    """Report deployment asset status; never exposes or executes Kumo scores."""
    return get_kumo_runtime_status(request.app.state.settings.kumo_checkpoint_path)
