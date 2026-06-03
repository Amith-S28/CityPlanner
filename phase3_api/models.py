"""
AUOA Phase 3 — API Request / Response Models (models.py)
=========================================================
Pydantic models specific to the HTTP API layer.

Phase 2 schemas (RegionConfig, OptimizationWeights, etc.) are used directly
as FastAPI request bodies. This module defines API-specific *response* shapes
and utility request wrappers that do not belong in the core data contract.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from phase2_engine.schemas import BoundingBox, OptimizationWeights

# ─────────────────────────────────────────────────────────────────────────────
# Health & Diagnostics
# ─────────────────────────────────────────────────────────────────────────────


class HealthResponse(BaseModel):
    """Payload returned by ``GET /api/v1/health``."""

    status: Literal["ok", "degraded"] = "ok"
    duckdb_version: str
    spatial_loaded: bool
    parcels_loaded: int = Field(description="Row count currently in the parcels table.")
    active_session: bool = Field(
        description="True if a prior POST /optimize has stored a region config."
    )


class SchemaFieldInfo(BaseModel):
    """One column in the canonical Arrow IPC output schema."""

    name: str
    arrow_type: str
    nullable: bool
    description: str = ""


class SchemaResponse(BaseModel):
    """
    Payload returned by ``GET /api/v1/schema``.

    Describes the canonical ``COORDINATE_ARRAY_SCHEMA`` that all Arrow IPC
    responses conform to. Used by the Phase 4 frontend to set up typed array
    readers before the first optimization call.
    """

    schema_version: str = "2.0"
    crs: str = "EPSG:4326"
    score_range: str = "[0.0, 1.0]"
    fields: list[SchemaFieldInfo]


# ─────────────────────────────────────────────────────────────────────────────
# Parcel Ingestion
# ─────────────────────────────────────────────────────────────────────────────


class LoadParcelsRequest(BaseModel):
    """
    Request body for ``POST /api/v1/parcels/load``.

    Provides the server-side path to the parcel data file.
    The file must be accessible from the server's filesystem.
    """

    path: str = Field(
        description=(
            "Absolute path to the parcel data file on the server. "
            "GeoJSON: each Feature's 'properties' must contain all 21 parcel variables. "
            "Parquet: must include a 'geometry' column in WKB format."
        )
    )
    format: Literal["geojson", "parquet"] = Field(
        default="geojson",
        description="File format. 'geojson' uses ST_Read (OGR); 'parquet' uses read_parquet.",
    )


class LoadParcelsResponse(BaseModel):
    """Response from ``POST /api/v1/parcels/load``."""

    rows_loaded: int
    format: str
    path: str
    message: str


class ParcelsCountResponse(BaseModel):
    """Response from ``GET /api/v1/parcels/count``."""

    count: int
    table_name: str = "urban_parcels"


# ─────────────────────────────────────────────────────────────────────────────
# Optimization & Rescoring
# ─────────────────────────────────────────────────────────────────────────────


class OptimizeResponse(BaseModel):
    """
    Metadata headers returned alongside the Arrow IPC stream body.

    FastAPI returns the Arrow IPC bytes as the response body with
    ``Content-Type: application/vnd.apache.arrow.stream``.
    These fields are sent as HTTP response headers for the client to inspect
    without parsing the binary body.
    """

    parcels_returned: int
    ipc_bytes: int
    crs: str = "EPSG:4326"
    schema_version: str = "2.0"


class RescoreRequest(BaseModel):
    """
    Request body for ``POST /api/v1/optimize/rescore``.

    Allows the frontend to send updated ``OptimizationWeights`` and get a new
    scored Arrow IPC stream without re-running the LLM or re-loading parcel data.

    Optionally overrides ``top_k_results`` and ``bbox`` from the stored session.
    """

    weights: OptimizationWeights
    top_k_results: int | None = Field(
        default=None,
        ge=1,
        le=500_000,
        description="Optional override for number of results to return.",
    )
    bbox: BoundingBox | None = Field(
        default=None,
        description="Optional override for the spatial bounding box.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Error shapes
# ─────────────────────────────────────────────────────────────────────────────


class ErrorDetail(BaseModel):
    """Standard error response body."""

    detail: str
    error_type: str = "api_error"
    hint: str = ""


class ChatMessage(BaseModel):
    role: str
    content: str


class AgentPromptRequest(BaseModel):
    """Payload for POST /api/v1/agent/prompt"""

    prompt: str = Field(..., description="Natural language prompt for the Gemma LLM")
    history: list[ChatMessage] | None = Field(
        default=None, description="Previous chat message history"
    )
