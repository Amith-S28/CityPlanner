"""
AUOA Phase 3 — FastAPI Bridge API
Public surface for external consumption and testing.
"""

from .config import Settings, settings
from .main import app, create_app
from .models import (
    ErrorDetail,
    HealthResponse,
    LoadParcelsRequest,
    LoadParcelsResponse,
    OptimizeResponse,
    ParcelsCountResponse,
    RescoreRequest,
    SchemaResponse,
)

__all__ = [
    # Models
    "ErrorDetail",
    "HealthResponse",
    "LoadParcelsRequest",
    "LoadParcelsResponse",
    "OptimizeResponse",
    "ParcelsCountResponse",
    "RescoreRequest",
    "SchemaResponse",
    "Settings",
    # App
    "app",
    "create_app",
    # Config
    "settings",
]
