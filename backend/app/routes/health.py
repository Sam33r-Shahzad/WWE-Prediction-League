from flask import Blueprint

from ..deps import get_ai
from ..extensions import limiter

bp = Blueprint("health", __name__)


@bp.get("/api/health")
@limiter.exempt
def health():
    """Liveness + feature flags the frontend needs (no secrets)."""
    return {"ok": True, "ai_enabled": get_ai().enabled}
