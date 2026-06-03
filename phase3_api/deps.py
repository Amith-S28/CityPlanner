"""
AUOA Phase 3 — FastAPI Dependency Injection (deps.py)
======================================================
Provides reusable FastAPI dependencies for route handlers.

Engine access pattern
---------------------
The ``DuckDBSpatialEngine`` is a long-lived object stored in ``app.state``
and initialised in the lifespan context (``main.py``). Route handlers access
it via ``Depends(get_engine)`` — a thin Request-extracting dependency.

This pattern allows tests to replace the engine in ``app.state`` before
making requests, without needing ``dependency_overrides``.

Concurrency note
----------------
DuckDB connections are not thread-safe. Since this API targets local
Apple Silicon operation (single process, limited concurrent requests),
we serialise engine access with ``asyncio.Lock`` stored in ``app.state``.
For high-concurrency production, replace with a connection pool.
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, Request

from phase2_engine.engine import DuckDBSpatialEngine
from phase2_engine.schemas import RegionConfig

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Engine dependency
# ─────────────────────────────────────────────────────────────────────────────


def get_engine(request: Request) -> DuckDBSpatialEngine:
    """
    FastAPI dependency: extract the persistent DuckDB engine from ``app.state``.

    The engine is initialised during the lifespan startup in ``main.py`` and
    remains open for the lifetime of the server process.
    """
    engine: DuckDBSpatialEngine = request.app.state.engine
    try:
        _ = engine.conn  # triggers RuntimeError if not initialised
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail="DuckDB engine is not initialised. Server may be starting up.",
        ) from exc
    return engine


# ─────────────────────────────────────────────────────────────────────────────
# Session state dependencies
# ─────────────────────────────────────────────────────────────────────────────


def get_current_config(request: Request) -> RegionConfig:
    """
    FastAPI dependency: retrieve the stored ``RegionConfig`` from the session.

    Set by ``POST /optimize``; required by ``POST /optimize/rescore``.
    Raises 400 if no optimization has been run yet.
    """
    config: RegionConfig | None = request.app.state.current_config
    if config is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "No active optimization session. "
                "Call POST /api/v1/optimize first to establish a session."
            ),
        )
    return config


def require_parcels_loaded(request: Request) -> int:
    """
    FastAPI dependency: ensure the parcels table has at least one row.

    Raises 400 if no data has been ingested via ``POST /parcels/load``
    or ``POST /optimize`` (with a valid ``data_source_path``).
    """
    engine: DuckDBSpatialEngine = request.app.state.engine
    try:
        count = engine.count()
    except Exception:
        count = 0

    if count == 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "No parcel data loaded. "
                "Call POST /api/v1/parcels/load with a GeoJSON or Parquet path, "
                "or include a valid data_source_path in the optimize request."
            ),
        )
    return count
