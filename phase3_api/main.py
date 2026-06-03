"""
AUOA Phase 3 — FastAPI Application Factory (main.py)
=====================================================
Creates the FastAPI application with:
  - Lifespan context manager (DuckDB engine init/teardown)
  - CORS middleware (Phase 4 Deck.gl frontend origins)
  - API router mounted at ``/api/v1``
  - OpenAPI docs at ``/docs`` and ``/redoc``
  - ``start()`` entrypoint for ``auoa-api`` CLI script

Startup sequence
----------------
1. Create DuckDB engine (persistent or in-memory, per ``AUOA_DB_PATH``).
2. Load Spatial extension (reads from ``~/.duckdb/extensions/`` cache).
3. Auto-load parcels if ``AUOA_DEFAULT_GEOJSON_PATH`` is set.
4. Store engine, asyncio.Lock, and empty session state in ``app.state``.
5. Serve requests.

Shutdown sequence
-----------------
6. Close DuckDB connection (flushes WAL if using file-based DB).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from phase2_engine.engine import DuckDBSpatialEngine

from .config import settings
from .router import router

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Lifespan
# ─────────────────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    FastAPI lifespan context manager.

    Initialises the DuckDB Spatial engine at startup and tears it down
    gracefully at shutdown. All application state lives in ``app.state``.
    """
    logger.info("AUOA API starting — db_path=%s", settings.db_path)

    engine = DuckDBSpatialEngine(db_path=settings.db_path)
    engine.initialize()

    # Shared state accessible from all request handlers
    app.state.engine = engine
    app.state.engine_lock = asyncio.Lock()  # Serialises concurrent DuckDB access
    app.state.current_config = None  # Set by POST /optimize

    # Auto-load parcel data if configured
    if settings.default_geojson_path:
        try:
            loop = asyncio.get_event_loop()
            n = await loop.run_in_executor(
                None, engine.ingest_geojson, settings.default_geojson_path
            )
            logger.info("Auto-loaded %d parcels from %s", n, settings.default_geojson_path)
        except Exception as exc:
            logger.warning(
                "Failed to auto-load parcels from %s: %s",
                settings.default_geojson_path,
                exc,
            )

    logger.info(
        "AUOA API ready — DuckDB %s | %d parcels loaded",
        engine.version(),
        engine.count(),
    )

    yield  # ← server is running; handle requests

    # Teardown
    engine.close()
    logger.info("AUOA API shutdown complete.")


# ─────────────────────────────────────────────────────────────────────────────
# Application Factory
# ─────────────────────────────────────────────────────────────────────────────


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns a fully configured ``FastAPI`` instance with:
    - DuckDB lifespan management
    - CORS middleware for Phase 4 frontend origins
    - API router mounted at the configured prefix
    - OpenAPI metadata
    """
    app = FastAPI(
        title=settings.app_title,
        version=settings.app_version,
        description=(
            "GeoArrow Bridge API for the Autonomous Urban Optimization Agent. "
            "Serves optimized 3D urban parcel coordinate arrays as Apache Arrow IPC streams "
            "for zero-copy GPU ingestion by the Deck.gl Phase 4 frontend."
        ),
        openapi_tags=[
            {
                "name": "diagnostics",
                "description": "Health checks, schema inspection, and parcel counts.",
            },
            {
                "name": "ingestion",
                "description": "Load parcel data from GeoJSON or Parquet files into DuckDB.",
            },
            {
                "name": "optimization",
                "description": (
                    "Run the mixed-constraint optimization pipeline and stream "
                    "Arrow IPC coordinate arrays."
                ),
            },
        ],
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[
            "X-Parcels-Returned",
            "X-IPC-Bytes",
            "X-Region-Name",
            "X-CRS",
            "X-Rescore",
        ],
    )

    # ── Routes ────────────────────────────────────────────────────────────────
    app.include_router(router, prefix=settings.api_prefix)

    return app


# ─────────────────────────────────────────────────────────────────────────────
# Module-level app instance (used by uvicorn and TestClient)
# ─────────────────────────────────────────────────────────────────────────────

app = create_app()


# ─────────────────────────────────────────────────────────────────────────────
# CLI entrypoint
# ─────────────────────────────────────────────────────────────────────────────


def start() -> None:
    """
    Entrypoint for the ``auoa-api`` CLI script defined in ``pyproject.toml``.

    Usage::

        uv run auoa-api
        # or:
        uv run uvicorn phase3_api.main:app --reload --port 8000
    """
    uvicorn.run(
        "phase3_api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    start()
