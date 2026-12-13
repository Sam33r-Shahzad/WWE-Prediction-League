"""Flask extensions created at import time so routes can use their decorators."""
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(get_remote_address, default_limits=["120 per minute"])

PREDICTION_LIMIT = "10 per minute"
ADMIN_LIMIT = "30 per minute"
AI_LIMIT = "5 per minute"
