"""
AUOA Phase 2 — DuckDB Spatial Engine (engine.py)
=================================================
Manages a local DuckDB session with the Spatial extension for all GIS
computations. Provides data ingestion, mixed-constraint scoring, and
Arrow IPC buffer export.

Architecture decisions (locked)
--------------------------------
- **Coordinate system**: EPSG:4326 stored; GPU reprojection by Deck.gl.
- **Output format**: Arrow IPC via ``pyarrow`` — DuckDB ``.arrow()`` method
  avoids all text serialisation overhead; FastAPI streams raw bytes.
- **Optimization model**: Mixed constrained — hard SQL ``WHERE`` filters
  (flood, seismic, utility) then weighted [0.0, 1.0] objective scoring.
- **Spatial scope**: Centroid-based ``ST_Point(lon, lat)`` containment check,
  compatible with both flat Arrow tables and GeoJSON ingestion.
- **Memory**: In-process ``:memory:`` DuckDB by default. Apple Silicon M-series
  unified memory allows zero-copy Arrow table hand-off from DuckDB to pyarrow.

Normalisation convention
------------------------
All objective variables are mapped to [0.0, 1.0] where **1.0 = optimal**:

=================================== ================================== ======
Variable                            Formula                            Dir
=================================== ================================== ======
air_quality_index (0-500)           ``1 - AQI/500``                    ↓ bad
solar_irradiance (0-12 kWh/m²/day) ``solar/12``                       ↑ good
wind_speed (0-100 m/s)              ``1 - min(speed/30, 1)``           ↓ bad
sewage_capacity (0-∞ L/day)        ``min(sewage/1e6, 1)``             ↑ good
water_pressure (0-20 bar)           ``min(pressure/10, 1)``            ↑ good
electricity_grid_load (0-100%)      ``1 - load/100``                   ↓ bad
telecom_coverage (0-100%)           ``coverage/100``                   ↑ good
hospital_access (0-180 min)         ``1 - min(t/180, 1)``              ↓ bad
fire_station_access (0-120 min)     ``1 - min(t/120, 1)``              ↓ bad
noise_db (0-140 dB)                 ``1 - min(dB/140, 1)``             ↓ bad
walkability_score (0-100)           ``score/100``                      ↑ good
transit_score (0-100)               ``score/100``                      ↑ good
road_density (0-50 km/km²)         ``min(density/30, 1)``             ↑ good
green_coverage (0-100%)             ``coverage/100``                   ↑ good
max_floor_area_ratio (0-30)         ``min(FAR/10, 1)``                 ↑ good
=================================== ================================== ======
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import duckdb
import pyarrow as pa

from .schemas import (
    BoundingBox,
    CoordinateArray,
    HardConstraintThresholds,
    OptimizationWeights,
    RegionConfig,
)

logger = logging.getLogger(__name__)

# Thread-local storage — future-proofs the engine for FastAPI async workers
_local = threading.local()


class DuckDBSpatialEngine:
    """
    Context-manager-aware DuckDB session with the Spatial extension loaded.

    Recommended usage (context manager)::

        with DuckDBSpatialEngine() as engine:
            engine.ingest_geojson("parcels.geojson")
            ipc_bytes = engine.run(config)

    Manual usage::

        engine = DuckDBSpatialEngine()
        engine.initialize()
        engine.ingest_geojson("parcels.geojson")
        ipc_bytes = engine.run(config)
        engine.close()

    The engine is not thread-safe. For concurrent FastAPI workloads, create
    one engine per request (``":memory:"`` databases are cheap on Apple Silicon).
    """

    PARCELS_TABLE: str = "urban_parcels"

    def __init__(self, db_path: str = ":memory:") -> None:
        """
        Args:
            db_path: DuckDB database path.

                - ``":memory:"`` — ephemeral in-process database. Recommended
                  for request-scoped API computation. Fast creation, zero disk I/O.
                - ``"path/to/auoa.duckdb"`` — persisted database. Use for
                  caching large ingested datasets between API calls.
        """
        self._db_path = db_path
        self._conn: duckdb.DuckDBPyConnection | None = None

    # ─────────────────────────────────────────────────────────────────────────
    # Lifecycle
    # ─────────────────────────────────────────────────────────────────────────

    def initialize(self) -> None:
        """Open DuckDB connection and load the Spatial extension. Idempotent."""
        if self._conn is not None:
            return
        logger.info("Initialising DuckDB (path=%s)", self._db_path)
        self._conn = duckdb.connect(self._db_path)
        self._load_spatial_extension()

    def _load_spatial_extension(self) -> None:
        """
        Install and load the DuckDB Spatial extension.

        ``INSTALL spatial`` downloads the extension on first run and caches it
        in ``~/.duckdb/extensions/``. Subsequent calls are no-ops (idempotent).
        ``LOAD spatial`` must be called every new connection to activate the
        extension for the current session.

        Raises:
            RuntimeError: If extension loading fails (no network on first run,
                          or a corrupted cache).
        """
        assert self._conn is not None, "Connection must be open before loading extensions"
        logger.info("Loading DuckDB Spatial extension...")
        try:
            # LOAD activates the extension for this session.
            # The extension binary must be pre-cached in ~/.duckdb/extensions/.
            # If not cached, run once manually:
            #   python -c "import duckdb; c=duckdb.connect(); c.execute('INSTALL spatial')"
            # or use the Makefile target: make install-spatial
            self._conn.execute("LOAD spatial")
            row = self._conn.execute(
                "SELECT extension_name, extension_version, installed "
                "FROM duckdb_extensions() "
                "WHERE extension_name = 'spatial'"
            ).fetchone()
            logger.info("Spatial extension ready: %s", row)
        except Exception as exc:
            raise RuntimeError(
                "Failed to load DuckDB Spatial extension. "
                "Ensure the extension is cached locally. "
                'Run: python -c "import duckdb; c=duckdb.connect(); '
                "c.execute('INSTALL spatial')\" "
                "(requires internet access on first run only). "
                "Cache location: ~/.duckdb/extensions/"
            ) from exc

    def close(self) -> None:
        """Close the DuckDB connection and release all resources."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            logger.info("DuckDB connection closed.")

    def __enter__(self) -> DuckDBSpatialEngine:
        self.initialize()
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    # ─────────────────────────────────────────────────────────────────────────
    # Properties & Diagnostics
    # ─────────────────────────────────────────────────────────────────────────

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        """Active DuckDB connection. Raises if engine is not initialised."""
        if self._conn is None:
            raise RuntimeError(
                "DuckDBSpatialEngine is not initialised. "
                "Call initialize() or use as a context manager."
            )
        return self._conn

    def version(self) -> str:
        """Return DuckDB version string — useful for health-check endpoints."""
        result = self.conn.execute("SELECT version()").fetchone()
        return str(result[0]) if result else "unknown"

    def count(self) -> int:
        """Return total row count of the currently loaded parcels table, or 0 if not yet created."""
        try:
            result = self.conn.execute(f"SELECT COUNT(*) FROM {self.PARCELS_TABLE}").fetchone()
            return int(result[0]) if result else 0
        except Exception:
            return 0

    def table_info(self) -> list[tuple]:  # type: ignore[type-arg]
        """Return (column_name, column_type, ...) tuples for the parcels table,
        or [] if not created."""
        try:
            return self.conn.execute(f"DESCRIBE {self.PARCELS_TABLE}").fetchall()
        except Exception:
            return []

    # ─────────────────────────────────────────────────────────────────────────
    # Data Ingestion
    # ─────────────────────────────────────────────────────────────────────────

    def ingest_geojson(self, geojson_path: str | Path) -> int:
        """
        Ingest a GeoJSON FeatureCollection into DuckDB via the Spatial extension.

        Uses ``ST_Read()`` — DuckDB's OGR-backed reader — which handles
        GeoJSON, GeoPackage, Shapefile, FlatGeobuf, and other OGR formats.
        The ``geom`` column is populated automatically from the Feature geometry.

        Each Feature's ``properties`` object must contain all columns
        defined in ``UrbanParcel`` (flat structure, not nested sub-models).

        Args:
            geojson_path: Path to the ``.geojson`` file (absolute recommended).

        Returns:
            Number of rows ingested.
        """
        path = str(Path(geojson_path).resolve())
        logger.info("Ingesting GeoJSON: %s", path)
        self.conn.execute(
            f"CREATE OR REPLACE TABLE {self.PARCELS_TABLE} AS SELECT * FROM ST_Read('{path}')"
        )
        n = self.count()
        logger.info("Ingested %d parcels from GeoJSON", n)
        return n

    def ingest_parquet(self, parquet_path: str | Path) -> int:
        """
        Ingest a Parquet file with a WKB-encoded ``geometry`` column.

        Parquet is the preferred format for large datasets (columnar, zstd
        compressed, predicate push-down). The ``geometry`` column must be
        WKB (Well-Known Binary) — Geopandas and GeoPandas-compatible tools
        write this format by default.

        Args:
            parquet_path: Path to the ``.parquet`` file.

        Returns:
            Number of rows ingested.
        """
        path = str(Path(parquet_path).resolve())
        logger.info("Ingesting Parquet: %s", path)
        self.conn.execute(
            f"CREATE OR REPLACE TABLE {self.PARCELS_TABLE} AS "
            f"SELECT *, ST_GeomFromWKB(geometry) AS geom "
            f"FROM read_parquet('{path}')"
        )
        n = self.count()
        logger.info("Ingested %d parcels from Parquet", n)
        return n

    def load_synthetic(self, arrow_table: pa.Table) -> int:
        """
        Load a PyArrow table directly into DuckDB. Zero filesystem I/O.

        DuckDB can consume Arrow tables via ``register()`` — this is the
        in-memory zero-copy path used for unit tests and LLM agent dry-runs.
        No geometry column is required; the SQL uses
        ``ST_Point(longitude, latitude)`` for spatial containment.

        Args:
            arrow_table: PyArrow Table with all parcel columns.

        Returns:
            Number of rows loaded.
        """
        self.conn.register("_tmp_synthetic", arrow_table)
        self.conn.execute(
            f"CREATE OR REPLACE TABLE {self.PARCELS_TABLE} AS SELECT * FROM _tmp_synthetic"
        )
        self.conn.unregister("_tmp_synthetic")
        n = self.count()
        logger.info("Loaded %d synthetic parcels into DuckDB", n)
        return n

    # ─────────────────────────────────────────────────────────────────────────
    # Core Pipeline
    # ─────────────────────────────────────────────────────────────────────────

    def run(self, config: RegionConfig) -> bytes:
        """
        Execute the full mixed-constraint optimization pipeline and return
        the result as Arrow IPC stream bytes.

        Pipeline
        --------
        1. Build SQL with hard-constraint ``WHERE`` predicates.
        2. Apply spatial bounding box / multi-polygon filter.
        3. Compute weighted efficiency score (normalised [0.0, 1.0]).
        4. ``ORDER BY efficiency_score DESC LIMIT top_k``.
        5. Retrieve result as ``pa.Table`` via DuckDB's zero-copy ``.arrow()``.
        6. Serialise to Arrow IPC stream bytes.

        The returned bytes are the **canonical wire format** for Phase 3
        (FastAPI ``StreamingResponse``) and Phase 4 (Arrow JS GPU upload).

        Args:
            config: Fully validated ``RegionConfig`` from the LLM agent or API.

        Returns:
            Arrow IPC stream bytes. Empty stream if all parcels are filtered.
        """
        sql = self._build_scoring_sql(
            bbox=config.bbox,
            weights=config.weights,
            constraints=config.constraints,
            top_k=config.top_k_results,
        )
        logger.info(
            "Executing optimization query for '%s' (top_k=%d)...",
            config.region_name,
            config.top_k_results,
        )
        # DuckDB 1.5.x: execute().arrow() returns a RecordBatchReader;
        # call read_all() to materialise the full pa.Table.
        raw_table = self.conn.execute(sql).arrow().read_all()
        logger.info("Query returned %d scored parcels", raw_table.num_rows)
        # Rename DuckDB column names to canonical Arrow schema (x/y/z/score)
        # so the IPC bytes are compatible with ipc_bytes_to_coordinate_array().
        canonical = _rename_to_canonical(raw_table)
        return _table_to_ipc_bytes(canonical)

    def run_to_coordinate_array(self, config: RegionConfig) -> CoordinateArray:
        """
        Same as ``run()`` but returns a validated ``CoordinateArray`` instead
        of raw IPC bytes. Useful for server-side post-processing and testing.
        """
        sql = self._build_scoring_sql(
            bbox=config.bbox,
            weights=config.weights,
            constraints=config.constraints,
            top_k=config.top_k_results,
        )
        tbl = self.conn.execute(sql).arrow().read_all()
        return _arrow_to_coordinate_array(tbl)

    # ─────────────────────────────────────────────────────────────────────────
    # SQL Builder
    # ─────────────────────────────────────────────────────────────────────────

    def _build_scoring_sql(
        self,
        bbox: BoundingBox | None,
        weights: OptimizationWeights,
        constraints: HardConstraintThresholds,
        top_k: int,
    ) -> str:
        """
        Build the DuckDB scoring SQL query string.

        All weight values injected into the SQL are validated ``float`` scalars
        from a Pydantic model — no raw user strings are interpolated.
        The only string interpolated from a path is ``bbox.geojson_path``,
        which is documented as a server-controlled configuration value.

        The spatial filter uses ``ST_Point(longitude, latitude)`` for centroid
        containment. This works uniformly for both flat Arrow tables (no polygon
        geometry column) and GeoJSON-ingested tables.

        Hard constraints use ``IntEnum`` integer comparisons::

            flood_risk_level < 4   -- excludes EXTREME (value=4)
            seismic_zone     < 5   -- excludes VERY_HIGH (value=5)
        """
        w = weights
        c = constraints

        # Spatial predicate — multi-polygon takes precedence over bbox rectangle
        spatial_pred = ""
        if bbox:
            if bbox.geojson_path:
                # Escape single quotes to prevent SQL injection via path strings.
                # DuckDB escapes ' by doubling it: ''
                safe_path = bbox.geojson_path.replace("'", "''")
                spatial_pred = (
                    "ST_Intersects(\n"
                    "  ST_Point(longitude, latitude),\n"
                    f"  (SELECT ST_Union_Agg(geom) FROM ST_Read('{safe_path}'))\n"
                    ")"
                )
            else:
                spatial_pred = (
                    "ST_Intersects(\n"
                    "  ST_Point(longitude, latitude),\n"
                    f"  ST_GeomFromText('{bbox.as_wkt}')\n"
                    ")"
                )
        else:
            spatial_pred = "true"

        heritage_clause = "AND heritage_protection = FALSE" if c.exclude_heritage else ""

        return f"""
        SELECT
            parcel_id,
            longitude,
            latitude,
            COALESCE(elevation_m, 0.0)           AS elevation_m,
            zoning_class,
            max_floor_area_ratio,
            CAST((
                /* ── Environmental ─────────────────────────────────── */
                {w.w_air_quality}
                    * (1.0 - LEAST(CAST(air_quality_index AS DOUBLE) / 500.0, 1.0))
              + {w.w_solar_irradiance}
                    * LEAST(solar_irradiance_kwh_m2_day / 12.0, 1.0)
              + {w.w_wind_comfort}
                    * (1.0 - LEAST(wind_speed_ms / 30.0, 1.0))

                /* ── Infrastructure ─────────────────────────────────── */
              + {w.w_sewage_capacity}
                    * LEAST(sewage_capacity_liters_day / 1000000.0, 1.0)
              + {w.w_water_pressure}
                    * LEAST(water_pressure_bar / 10.0, 1.0)
              + {w.w_electricity_availability}
                    * (1.0 - LEAST(electricity_grid_load_pct / 100.0, 1.0))
              + {w.w_telecom_coverage}
                    * (telecom_coverage_pct / 100.0)

                /* ── Health & Safety ────────────────────────────────── */
              + {w.w_hospital_access}
                    * (1.0 - LEAST(hospital_access_minutes / 180.0, 1.0))
              + {w.w_fire_station_access}
                    * (1.0 - LEAST(fire_station_access_minutes / 120.0, 1.0))
              + {w.w_noise_comfort}
                    * (1.0 - LEAST(noise_db / 140.0, 1.0))

                /* ── Mobility ───────────────────────────────────────── */
              + {w.w_walkability}
                    * (walkability_score / 100.0)
              + {w.w_transit}
                    * (transit_score / 100.0)
              + {w.w_road_density}
                    * LEAST(road_density_km_km2 / 30.0, 1.0)

                /* ── Land & Zoning ──────────────────────────────────── */
              + {w.w_green_coverage}
                    * (green_coverage_pct / 100.0)
              + {w.w_floor_area_ratio}
                    * LEAST(max_floor_area_ratio / 10.0, 1.0)

            ) AS DOUBLE)                          AS efficiency_score

        FROM {self.PARCELS_TABLE}

        WHERE
            /* Hard constraints — Environmental hazards */
            flood_risk_level    <= {c.max_flood_risk.value}
            AND seismic_zone    <= {c.max_seismic_zone.value}

            /* Hard constraints — Core utility connectivity */
            AND sewage_capacity_liters_day    >  {c.min_sewage_capacity_liters_day}
            AND electricity_grid_load_pct     <  {c.max_grid_load_pct}

            /* Heritage exclusion (configurable) */
            {heritage_clause}

            /* Spatial containment filter (centroid-based, EPSG:4326) */
            AND {spatial_pred}

        ORDER BY efficiency_score DESC
        LIMIT {top_k}
        """


# ─────────────────────────────────────────────────────────────────────────────
# Module-level helpers (also re-exported by exporters.py for convenience)
# ─────────────────────────────────────────────────────────────────────────────


def _table_to_ipc_bytes(table: pa.Table) -> bytes:
    """Serialise a PyArrow Table to Arrow IPC stream bytes (in-memory)."""
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return sink.getvalue().to_pybytes()  # type: ignore[no-any-return]


def _arrow_to_coordinate_array(table: pa.Table) -> CoordinateArray:
    """Convert a scored PyArrow Table to a validated ``CoordinateArray``."""
    return CoordinateArray(
        parcel_ids=table.column("parcel_id").to_pylist(),
        x=table.column("longitude").to_pylist(),
        y=table.column("latitude").to_pylist(),
        z=table.column("elevation_m").to_pylist(),
        score=table.column("efficiency_score").to_pylist(),
        zoning_class=table.column("zoning_class").to_pylist(),
        max_floor_area_ratio=table.column("max_floor_area_ratio").to_pylist(),
    )


def _rename_to_canonical(table: pa.Table) -> pa.Table:
    """
    Rename DuckDB result columns to the canonical Arrow IPC schema.

    DuckDB outputs: longitude, latitude, elevation_m, efficiency_score
    Canonical wire: x, y, z, score

    Keeps parcel_id, zoning_class, max_floor_area_ratio unchanged.
    Only the 6 columns that form ``COORDINATE_ARRAY_SCHEMA`` are kept.
    """
    return pa.table(
        {
            "parcel_id": table.column("parcel_id"),
            "x": table.column("longitude"),
            "y": table.column("latitude"),
            "z": table.column("elevation_m"),
            "score": table.column("efficiency_score"),
            "zoning_class": table.column("zoning_class"),
            "max_floor_area_ratio": table.column("max_floor_area_ratio"),
        }
    )
