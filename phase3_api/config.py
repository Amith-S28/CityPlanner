"""
AUOA Phase 3 — FastAPI Bridge API (config.py)
=============================================
Application settings via pydantic-settings.
All fields can be overridden with ``AUOA_`` environment variables or a ``.env`` file.

Examples::

    AUOA_DB_PATH=/data/auoa.duckdb
    AUOA_DEFAULT_GEOJSON_PATH=/data/mumbai_parcels.geojson
    AUOA_CORS_ORIGINS='["http://localhost:5173"]'
    AUOA_LOG_LEVEL=DEBUG
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Runtime configuration for the AUOA FastAPI bridge.

    Loaded once at import time via the module-level ``settings`` singleton.
    All settings are overridable via ``AUOA_*`` environment variables.
    """

    model_config = SettingsConfigDict(
        env_prefix="AUOA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Database ──────────────────────────────────────────────────────────────
    db_path: str = Field(
        default=":memory:",
        description=(
            "DuckDB database path. Use ':memory:' for ephemeral sessions "
            "(fast, no disk I/O). Use a file path to persist parcel data "
            "between server restarts."
        ),
    )

    # ── Data Loading ──────────────────────────────────────────────────────────
    default_geojson_path: str | None = Field(
        default=None,
        description=(
            "Optional path to a GeoJSON file to auto-load at server startup. "
            "If set, parcels are available immediately without calling "
            "POST /api/v1/parcels/load."
        ),
    )

    # ── API ───────────────────────────────────────────────────────────────────
    app_title: str = Field(default="AUOA GIS Compute API")
    app_version: str = Field(default="2.0.0")
    api_prefix: str = Field(default="/api/v1")

    # ── CORS ──────────────────────────────────────────────────────────────────
    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://localhost:5173"],
        description=(
            "Allowed CORS origins. Phase 4 (React/Deck.gl) frontend origins. "
            "Add production domain when deploying."
        ),
    )
    cors_allow_credentials: bool = Field(default=True)

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = Field(default="INFO")


# Module-level singleton — imported by all modules
settings = Settings()
