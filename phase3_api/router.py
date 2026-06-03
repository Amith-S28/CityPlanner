"""
AUOA Phase 3 — Route Handlers (router.py)
==========================================
All FastAPI route definitions for the AUOA GeoArrow Bridge API.

Route map
---------
Health & Diagnostics::

    GET  /api/v1/health          Engine status, DuckDB version, parcel count
    GET  /api/v1/schema          Canonical Arrow IPC output schema (JSON)
    GET  /api/v1/parcels/count   Current row count in the parcels table

Data Ingestion::

    POST /api/v1/parcels/load    Load GeoJSON or Parquet file into DuckDB

Optimization::

    POST /api/v1/optimize        Full pipeline — (optional) ingest + score → Arrow IPC
    POST /api/v1/optimize/rescore  Re-score with new weights, no LLM re-run needed

Arrow IPC Response Format
--------------------------
Both optimization endpoints return::

    Content-Type: application/vnd.apache.arrow.stream
    X-Parcels-Returned: <int>
    X-IPC-Bytes: <int>

The response body is a raw Arrow IPC stream conforming to
``COORDINATE_ARRAY_SCHEMA`` (parcel_id, x, y, z, score, zoning_class).
The frontend reads it with Arrow JS ``tableFromIPC(response.body)``.
"""

from __future__ import annotations

import asyncio
import io
import logging
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from phase1_agent.agent import generate_weights_from_prompt
from phase2_engine.engine import DuckDBSpatialEngine
from phase2_engine.exporters import COORDINATE_ARRAY_SCHEMA
from phase2_engine.generator import generate_grid_table
from phase2_engine.schemas import AgentResponse, RegionConfig

from .deps import get_current_config, get_engine, require_parcels_loaded
from .models import (
    AgentPromptRequest,
    HealthResponse,
    LoadParcelsRequest,
    LoadParcelsResponse,
    ParcelsCountResponse,
    RescoreRequest,
    SchemaFieldInfo,
    SchemaResponse,
)

logger = logging.getLogger(__name__)


def _validate_data_path(raw_path: str) -> Path:
    """
    Validate a server-side data file path for ingestion.

    Rules
    -------
    1. Must be an absolute path (no relative traversal).
    2. Must exist on the filesystem.
    3. Must not contain null bytes or other control characters.
    4. ``Path.resolve()`` is used to collapse ``..`` and symlinks.

    Raises
    ------
    HTTPException(400) if the path violates any rule.
    """
    if "\x00" in raw_path:
        raise HTTPException(status_code=400, detail="Path contains null bytes.")
    if raw_path.startswith("~"):
        raise HTTPException(status_code=400, detail="Home-relative paths are not allowed.")
    path = Path(raw_path)
    if not path.is_absolute():
        raise HTTPException(status_code=400, detail=f"Path must be absolute: {raw_path}")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(
            status_code=404, detail=f"File not found or inaccessible: {raw_path}"
        ) from exc
    return resolved


router = APIRouter()

# ─────────────────────────────────────────────────────────────────────────────
# § 1 — Health & Diagnostics
# ─────────────────────────────────────────────────────────────────────────────


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Engine health check",
    tags=["diagnostics"],
)
async def health(
    request: Request,
    engine: Annotated[DuckDBSpatialEngine, Depends(get_engine)],
) -> HealthResponse:
    """
    Return engine status, DuckDB version, and current parcel count.

    Use this endpoint from the frontend to confirm the API is ready before
    sending optimization requests.
    """
    try:
        duckdb_version = engine.version()
        spatial_loaded = True
    except Exception as exc:
        logger.warning("Health check degraded: %s", exc)
        return HealthResponse(
            status="degraded",
            duckdb_version="unknown",
            spatial_loaded=False,
            parcels_loaded=0,
            active_session=False,
        )

    try:
        parcels_loaded = engine.count()
    except Exception:
        parcels_loaded = 0

    return HealthResponse(
        status="ok",
        duckdb_version=duckdb_version,
        spatial_loaded=spatial_loaded,
        parcels_loaded=parcels_loaded,
        active_session=request.app.state.current_config is not None,
    )


@router.get(
    "/schema",
    response_model=SchemaResponse,
    summary="Canonical Arrow IPC output schema",
    tags=["diagnostics"],
)
async def get_schema() -> SchemaResponse:
    """
    Return the canonical Arrow IPC schema for all optimization outputs.

    Phase 4 (Deck.gl frontend) uses this to set up typed array readers
    before the first ``/optimize`` call. The schema is stable across
    all API versions — changes here are breaking changes.
    """
    _DESCRIPTIONS = {
        "parcel_id": "Unique parcel identifier (cadastral reference or UUID)",
        "x": "Parcel centroid longitude in EPSG:4326 — GPU-projected by Deck.gl",
        "y": "Parcel centroid latitude in EPSG:4326",
        "z": "Ground elevation in metres — mapped to ColumnLayer extrusion height",
        "score": "Efficiency score ∈ [0.0, 1.0] — drives color ramp",
        "zoning_class": "ZoningClass enum value — used for categorical coloring",
    }
    fields = [
        SchemaFieldInfo(
            name=field.name,
            arrow_type=str(field.type),
            nullable=field.nullable,
            description=_DESCRIPTIONS.get(field.name, ""),
        )
        for field in COORDINATE_ARRAY_SCHEMA
    ]
    return SchemaResponse(fields=fields)


@router.get(
    "/parcels/count",
    response_model=ParcelsCountResponse,
    summary="Current parcel row count",
    tags=["diagnostics"],
)
async def parcels_count(
    engine: Annotated[DuckDBSpatialEngine, Depends(get_engine)],
) -> ParcelsCountResponse:
    """Return the number of parcels currently loaded in the DuckDB session."""
    try:
        count = engine.count()
    except Exception:
        count = 0
    return ParcelsCountResponse(count=count)


# ─────────────────────────────────────────────────────────────────────────────
# § 2 — Data Ingestion
# ─────────────────────────────────────────────────────────────────────────────


@router.post(
    "/parcels/load",
    response_model=LoadParcelsResponse,
    summary="Load parcel data from GeoJSON or Parquet",
    tags=["ingestion"],
)
async def load_parcels(
    body: LoadParcelsRequest,
    request: Request,
    engine: Annotated[DuckDBSpatialEngine, Depends(get_engine)],
) -> LoadParcelsResponse:
    """
    Ingest parcel data from a server-side GeoJSON or Parquet file.

    The file path must be accessible from the server's filesystem.
    Calling this endpoint replaces any previously loaded parcel data
    (``CREATE OR REPLACE TABLE``). Call before ``/optimize`` when
    managing parcel data independently of the optimization config.
    """
    _validate_data_path(body.path)

    async with request.app.state.engine_lock:
        try:
            loop = asyncio.get_event_loop()
            if body.format == "parquet":
                n = await loop.run_in_executor(None, engine.ingest_parquet, body.path)
            else:
                n = await loop.run_in_executor(None, engine.ingest_geojson, body.path)
        except Exception as exc:
            logger.exception("Failed to ingest parcels from %s", body.path)
            raise HTTPException(
                status_code=422,
                detail=f"Ingestion failed: {exc}",
            ) from exc

    # Reset session — new data invalidates previous optimization
    request.app.state.current_config = None

    return LoadParcelsResponse(
        rows_loaded=n,
        format=body.format,
        path=body.path,
        message=f"Successfully loaded {n:,} parcels. Previous session cleared.",
    )


# ─────────────────────────────────────────────────────────────────────────────
# § 3 — Optimization Pipeline
# ─────────────────────────────────────────────────────────────────────────────


@router.post(
    "/optimize",
    summary="Full optimization pipeline → Arrow IPC stream",
    tags=["optimization"],
    responses={
        200: {
            "content": {"application/vnd.apache.arrow.stream": {}},
            "description": "Arrow IPC stream of scored parcels (COORDINATE_ARRAY_SCHEMA)",
        }
    },
)
async def optimize(
    config: RegionConfig,
    request: Request,
    engine: Annotated[DuckDBSpatialEngine, Depends(get_engine)],
) -> StreamingResponse:
    """
    Execute the full AUOA optimization pipeline and stream Arrow IPC bytes.

    **Pipeline steps:**
    1. If ``data_source_path`` points to an existing file → ingest parcels.
    2. Apply hard SQL constraints (flood, seismic, utility).
    3. Apply spatial bounding box / multi-polygon filter.
    4. Compute weighted efficiency scores → rank ``top_k_results``.
    5. Stream Arrow IPC bytes (``COORDINATE_ARRAY_SCHEMA``).

    **Idiomatic usage (LLM agent → frontend):**

    The Gemma 4 agent (Phase 1, via LM Studio) generates a ``RegionConfig`` JSON
    payload and POSTs it here. The session is stored — subsequent ``/rescore``
    calls can change ``OptimizationWeights`` without re-running the LLM or
    re-loading data.

    **Response headers:**

    - ``Content-Type: application/vnd.apache.arrow.stream``
    - ``X-Parcels-Returned``: number of parcels in the result
    - ``X-IPC-Bytes``: size of the Arrow IPC payload in bytes
    """
    # Conditionally ingest if a grid_dimensions or real file path is provided
    if config.grid_dimensions is not None:
        async with request.app.state.engine_lock:
            loop = asyncio.get_event_loop()
            try:
                # Get prompt statelessly from grid_dimensions, falling back to app state
                if config.grid_dimensions.prompt is not None:
                    prompt = config.grid_dimensions.prompt
                    # Update backend state as well
                    request.app.state.last_prompt = prompt
                else:
                    prompt = getattr(request.app.state, "last_prompt", "")
                table = await loop.run_in_executor(
                    None,
                    generate_grid_table,
                    config.grid_dimensions.width_km,
                    config.grid_dimensions.height_km,
                    config.grid_dimensions.resolution_m,
                    config.grid_dimensions.target_population,
                    config.grid_dimensions.target_density,
                    config.weights.w_green_coverage,
                    prompt,
                )
                await loop.run_in_executor(None, engine.load_synthetic, table)
            except Exception as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Failed to generate grid: {exc}",
                ) from exc
    else:
        data_path = config.data_source_path.strip() if config.data_source_path else ""
        if data_path and not data_path.startswith(":"):
            try:
                file_path = _validate_data_path(data_path)
            except HTTPException as exc:
                if engine.count() == 0:
                    raise exc
                # If parcels are already loaded, allow the invalid path to be ignored
                file_path = None
            if file_path is not None:
                async with request.app.state.engine_lock:
                    loop = asyncio.get_event_loop()
                    try:
                        if file_path.suffix == ".parquet":
                            await loop.run_in_executor(None, engine.ingest_parquet, data_path)
                        else:
                            await loop.run_in_executor(None, engine.ingest_geojson, data_path)
                    except Exception as exc:
                        raise HTTPException(
                            status_code=422,
                            detail=f"Failed to ingest data from {data_path}: {exc}",
                        ) from exc
            elif engine.count() == 0:
                raise HTTPException(
                    status_code=404,
                    detail=(
                        f"Data file not found and no parcels are currently loaded: {data_path}. "
                        "Call POST /api/v1/parcels/load first, or use a valid file path."
                    ),
                )

    # Store config in session for rescore calls
    request.app.state.current_config = config

    # Run optimization (CPU-bound → thread executor, non-blocking)
    async with request.app.state.engine_lock:
        loop = asyncio.get_event_loop()
        try:
            ipc_bytes: bytes = await loop.run_in_executor(None, engine.run, config)
        except Exception as exc:
            logger.exception("Optimization query failed for region '%s'", config.region_name)
            raise HTTPException(
                status_code=500,
                detail=f"Optimization failed: {exc}",
            ) from exc

    # Parse parcel count from IPC for header reporting (lightweight: read schema only)
    import pyarrow as pa
    import pyarrow.ipc as pa_ipc

    reader = pa_ipc.open_stream(pa.BufferReader(ipc_bytes))  # type: ignore[no-untyped-call]
    result_table = reader.read_all()
    n_parcels = result_table.num_rows

    logger.info(
        "Optimization complete for '%s': %d parcels, %d bytes IPC",
        config.region_name,
        n_parcels,
        len(ipc_bytes),
    )

    return StreamingResponse(
        content=io.BytesIO(ipc_bytes),
        media_type="application/vnd.apache.arrow.stream",
        headers={
            "X-Parcels-Returned": str(n_parcels),
            "X-IPC-Bytes": str(len(ipc_bytes)),
            "X-Region-Name": config.region_name,
            "X-CRS": "EPSG:4326",
        },
    )


@router.post(
    "/optimize/rescore",
    summary="Re-score with new weights — no LLM re-run",
    tags=["optimization"],
    responses={
        200: {
            "content": {"application/vnd.apache.arrow.stream": {}},
            "description": "Re-scored Arrow IPC stream using updated weights",
        }
    },
)
async def rescore(
    body: RescoreRequest,
    request: Request,
    engine: Annotated[DuckDBSpatialEngine, Depends(get_engine)],
    stored_config: Annotated[RegionConfig, Depends(get_current_config)],
    _: Annotated[int, Depends(require_parcels_loaded)],
) -> StreamingResponse:
    """
    Re-score loaded parcels with new ``OptimizationWeights`` without invoking the LLM.

    **Use case:** The user drags a weight slider in the Deck.gl frontend.
    The frontend POSTs new weights here; the engine re-runs the SQL scoring
    query on already-loaded DuckDB data and streams updated coordinates.

    This endpoint is **O(parcels)** — orders of magnitude faster than a full
    ``/optimize`` cycle since data loading and LLM inference are skipped.

    Optionally override ``top_k_results`` and ``bbox`` from the stored session.
    """
    # Build updated config from stored session + new weights
    update_fields: dict[str, Any] = {"weights": body.weights}
    if body.top_k_results is not None:
        update_fields["top_k_results"] = body.top_k_results
    if body.bbox is not None:
        update_fields["bbox"] = body.bbox

    new_config = stored_config.model_copy(update=update_fields)

    # Persist updated config as new session state
    request.app.state.current_config = new_config

    async with request.app.state.engine_lock:
        loop = asyncio.get_event_loop()
        try:
            ipc_bytes: bytes = await loop.run_in_executor(None, engine.run, new_config)
        except Exception as exc:
            logger.exception("Rescore failed for region '%s'", new_config.region_name)
            raise HTTPException(
                status_code=500,
                detail=f"Rescore failed: {exc}",
            ) from exc

    import pyarrow as pa
    import pyarrow.ipc as pa_ipc

    reader = pa_ipc.open_stream(pa.BufferReader(ipc_bytes))  # type: ignore[no-untyped-call]
    n_parcels = reader.read_all().num_rows

    logger.info(
        "Rescore complete for '%s': %d parcels, %d bytes IPC",
        new_config.region_name,
        n_parcels,
        len(ipc_bytes),
    )

    return StreamingResponse(
        content=io.BytesIO(ipc_bytes),
        media_type="application/vnd.apache.arrow.stream",
        headers={
            "X-Parcels-Returned": str(n_parcels),
            "X-IPC-Bytes": str(len(ipc_bytes)),
            "X-Rescore": "true",
        },
    )


@router.post(
    "/agent/prompt",
    response_model=AgentResponse,
    summary="Convert natural language to AgentResponse",
    tags=["optimization"],
)
async def agent_prompt(
    body: AgentPromptRequest,
    request: Request,
) -> AgentResponse:
    try:
        history_list = []
        if body.history:
            for msg in body.history:
                history_list.append({"role": msg.role, "content": msg.content})

        response = await generate_weights_from_prompt(body.prompt, history_list)

        # Combine all user prompts in history to preserve cumulative layout instructions
        user_prompts = (
            [msg.content for msg in body.history if msg.role == "user"] if body.history else []
        )
        user_prompts.append(body.prompt)
        combined_prompt = " ".join(user_prompts)

        # Store the combined prompt in the app state to influence procedural generation
        request.app.state.last_prompt = combined_prompt
        return response
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
