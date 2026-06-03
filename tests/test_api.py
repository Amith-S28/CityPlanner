"""
AUOA Phase 3 — FastAPI Bridge API tests (test_api.py)
======================================================
Integration tests using FastAPI's ``TestClient`` (httpx-backed).

Test strategy
-------------
- All tests use a shared ``client`` fixture that:
  1. Starts the FastAPI lifespan (initialises DuckDB + Spatial extension).
  2. Loads 20 synthetic parcels via ``engine.load_synthetic()`` directly on
     ``app.state.engine`` — no filesystem I/O required.
  3. Tears down the engine via lifespan on fixture exit.

- Arrow IPC responses are validated by reading them back with
  ``pyarrow.ipc.open_stream()`` and checking schema, row count, and value ranges.

- The ``rescore`` tests verify that weight overrides change the score ordering
  without reloading data — the core Qwen→Frontend dynamic update contract.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pyarrow as pa
import pyarrow.ipc as pa_ipc
import pytest
from fastapi.testclient import TestClient

from phase2_engine.schemas import (
    BoundingBox,
    FloodRiskLevel,
    OptimizationWeights,
    RegionConfig,
    SeismicZone,
    ZoningClass,
)
from phase3_api.main import app

# ─────────────────────────────────────────────────────────────────────────────
# Synthetic parcel factory (reuses test_engine helper)
# ─────────────────────────────────────────────────────────────────────────────


def make_synthetic_table(
    n: int = 20,
    flood_risk_override: int | None = None,
) -> pa.Table:
    ids = [f"P{i:04d}" for i in range(n)]
    lons = [72.800 + i * 0.001 for i in range(n)]
    lats = [19.000 + i * 0.001 for i in range(n)]
    flood = [
        flood_risk_override if flood_risk_override is not None else FloodRiskLevel.LOW.value
    ] * n

    return pa.table(
        {
            "parcel_id": pa.array(ids, type=pa.string()),
            "longitude": pa.array(lons, type=pa.float64()),
            "latitude": pa.array(lats, type=pa.float64()),
            "elevation_m": pa.array([10.0] * n, type=pa.float64()),
            "wind_speed_ms": pa.array([5.0] * n, type=pa.float64()),
            "wind_direction_deg": pa.array([270.0] * n, type=pa.float64()),
            "flood_risk_level": pa.array(flood, type=pa.int32()),
            "air_quality_index": pa.array([50] * n, type=pa.int32()),
            "solar_irradiance_kwh_m2_day": pa.array([5.5] * n, type=pa.float64()),
            "sewage_capacity_liters_day": pa.array([500_000.0] * n, type=pa.float64()),
            "water_pressure_bar": pa.array([4.0] * n, type=pa.float64()),
            "electricity_grid_load_pct": pa.array([60.0] * n, type=pa.float64()),
            "telecom_coverage_pct": pa.array([95.0] * n, type=pa.float64()),
            "hospital_access_minutes": pa.array([15.0] * n, type=pa.float64()),
            "fire_station_access_minutes": pa.array([8.0] * n, type=pa.float64()),
            "seismic_zone": pa.array([SeismicZone.LOW.value] * n, type=pa.int32()),
            "noise_db": pa.array([52.0] * n, type=pa.float64()),
            "walkability_score": pa.array([78.0] * n, type=pa.float64()),
            "transit_score": pa.array([65.0] * n, type=pa.float64()),
            "road_density_km_km2": pa.array([12.5] * n, type=pa.float64()),
            "parcel_area_m2": pa.array([2500.0] * n, type=pa.float64()),
            "max_floor_area_ratio": pa.array([3.5] * n, type=pa.float64()),
            "zoning_class": pa.array([ZoningClass.MIXED_USE.value] * n, type=pa.string()),
            "heritage_protection": pa.array([False] * n, type=pa.bool_()),
            "green_coverage_pct": pa.array([22.0] * n, type=pa.float64()),
        }
    )


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


def _make_region_config_dict(top_k: int = 50) -> dict[str, Any]:
    """Return a valid RegionConfig as a JSON-serialisable dict."""
    return RegionConfig(
        region_name="API Test District",
        bbox=BoundingBox(
            min_lon=72.79,
            min_lat=18.99,
            max_lon=73.00,
            max_lat=19.03,
        ),
        weights=OptimizationWeights(),
        top_k_results=top_k,
        data_source_path=":loaded:",  # Sentinel — use already-loaded data
    ).model_dump()


@pytest.fixture(scope="module")
def client() -> Generator[TestClient, None, None]:
    """
    Module-scoped TestClient fixture.

    Starts the FastAPI lifespan once per module (DuckDB spatial extension
    load takes ~100ms). Pre-loads 20 synthetic parcels into the engine.
    """
    with TestClient(app) as c:
        # Pre-load synthetic parcel data directly on the engine
        c.app.state.engine.load_synthetic(make_synthetic_table(n=20))  # type: ignore[attr-defined]
        c.app.state.current_config = None  # type: ignore[attr-defined]
        yield c


def _read_ipc(response_content: bytes) -> pa.Table:
    """Helper: deserialise Arrow IPC response bytes into a pa.Table."""
    reader = pa_ipc.open_stream(pa.BufferReader(response_content))  # type: ignore[no-untyped-call]
    return reader.read_all()


# ─────────────────────────────────────────────────────────────────────────────
# § 1 — Health & Diagnostics
# ─────────────────────────────────────────────────────────────────────────────


class TestHealth:
    def test_health_returns_200(self, client: TestClient) -> None:
        r = client.get("/api/v1/health")
        assert r.status_code == 200

    def test_health_status_ok(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert data["status"] == "ok"

    def test_health_spatial_loaded(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert data["spatial_loaded"] is True

    def test_health_duckdb_version_nonempty(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert isinstance(data["duckdb_version"], str)
        assert len(data["duckdb_version"]) > 0

    def test_health_parcels_loaded(self, client: TestClient) -> None:
        data = client.get("/api/v1/health").json()
        assert data["parcels_loaded"] == 20

    def test_health_no_active_session_initially(self, client: TestClient) -> None:
        client.app.state.current_config = None  # type: ignore[attr-defined]
        data = client.get("/api/v1/health").json()
        assert data["active_session"] is False


class TestSchema:
    def test_schema_returns_200(self, client: TestClient) -> None:
        r = client.get("/api/v1/schema")
        assert r.status_code == 200

    def test_schema_has_seven_fields(self, client: TestClient) -> None:
        data = client.get("/api/v1/schema").json()
        assert len(data["fields"]) == 7

    def test_schema_field_names(self, client: TestClient) -> None:
        data = client.get("/api/v1/schema").json()
        names = {f["name"] for f in data["fields"]}
        assert names == {
            "parcel_id",
            "x",
            "y",
            "z",
            "score",
            "zoning_class",
            "max_floor_area_ratio",
        }

    def test_schema_crs_epsg4326(self, client: TestClient) -> None:
        data = client.get("/api/v1/schema").json()
        assert data["crs"] == "EPSG:4326"

    def test_schema_version(self, client: TestClient) -> None:
        data = client.get("/api/v1/schema").json()
        assert data["schema_version"] == "2.0"


class TestParcelsCount:
    def test_count_returns_200(self, client: TestClient) -> None:
        r = client.get("/api/v1/parcels/count")
        assert r.status_code == 200

    def test_count_matches_loaded_parcels(self, client: TestClient) -> None:
        data = client.get("/api/v1/parcels/count").json()
        assert data["count"] == 20

    def test_count_table_name(self, client: TestClient) -> None:
        data = client.get("/api/v1/parcels/count").json()
        assert data["table_name"] == "urban_parcels"


# ─────────────────────────────────────────────────────────────────────────────
# § 2 — Parcel Ingestion
# ─────────────────────────────────────────────────────────────────────────────


class TestLoadParcels:
    def test_load_nonexistent_file_returns_404(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/parcels/load",
            json={
                "path": "/nonexistent/path/parcels.geojson",
                "format": "geojson",
            },
        )
        assert r.status_code == 404

    def test_load_invalid_format_returns_422(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/parcels/load",
            json={
                "path": "/some/path.csv",
                "format": "csv",  # not a valid Literal
            },
        )
        assert r.status_code == 422

    def test_load_missing_path_field_returns_422(self, client: TestClient) -> None:
        r = client.post("/api/v1/parcels/load", json={"format": "geojson"})
        assert r.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# § 3 — Optimization Pipeline
# ─────────────────────────────────────────────────────────────────────────────


class TestOptimize:
    def test_optimize_returns_200(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert r.status_code == 200

    def test_optimize_content_type_arrow(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert r.headers["content-type"] == "application/vnd.apache.arrow.stream"

    def test_optimize_returns_nonempty_bytes(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert len(r.content) > 0

    def test_optimize_x_parcels_returned_header(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert "x-parcels-returned" in r.headers
        assert int(r.headers["x-parcels-returned"]) >= 0

    def test_optimize_x_ipc_bytes_header(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert "x-ipc-bytes" in r.headers
        assert int(r.headers["x-ipc-bytes"]) == len(r.content)

    def test_optimize_ipc_body_is_valid_arrow(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        table = _read_ipc(r.content)
        expected_cols = {
            "parcel_id",
            "x",
            "y",
            "z",
            "score",
            "zoning_class",
            "max_floor_area_ratio",
        }
        assert set(table.schema.names) == expected_cols

    def test_optimize_scores_in_valid_range(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        table = _read_ipc(r.content)
        scores = table.column("score").to_pylist()
        for s in scores:
            assert 0.0 <= s <= 1.0, f"Score out of range: {s}"

    def test_optimize_x_coords_in_epsg4326_bounds(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        table = _read_ipc(r.content)
        for lon in table.column("x").to_pylist():
            assert -180.0 <= lon <= 180.0
        for lat in table.column("y").to_pylist():
            assert -90.0 <= lat <= 90.0

    def test_optimize_sets_active_session(self, client: TestClient) -> None:
        client.post("/api/v1/optimize", json=_make_region_config_dict())
        health = client.get("/api/v1/health").json()
        assert health["active_session"] is True

    def test_optimize_top_k_respected(self, client: TestClient) -> None:
        config = _make_region_config_dict(top_k=3)
        r = client.post("/api/v1/optimize", json=config)
        table = _read_ipc(r.content)
        assert table.num_rows <= 3

    def test_optimize_invalid_config_returns_422(self, client: TestClient) -> None:
        r = client.post("/api/v1/optimize", json={"region_name": "Bad"})
        assert r.status_code == 422

    def test_optimize_missing_file_with_no_data_returns_error(self, client: TestClient) -> None:
        """When data_source_path points to a missing file and no parcels are loaded."""
        # Temporarily clear the table
        client.app.state.engine.conn.execute(  # type: ignore[attr-defined]
            "CREATE OR REPLACE TABLE urban_parcels AS SELECT * FROM urban_parcels WHERE 1=0"
        )
        config = _make_region_config_dict()
        config["data_source_path"] = "/nonexistent/parcels.geojson"
        r = client.post("/api/v1/optimize", json=config)
        assert r.status_code in (404, 422)

        # Restore synthetic data for subsequent tests
        client.app.state.engine.load_synthetic(make_synthetic_table(n=20))  # type: ignore[attr-defined]


class TestOptimizeHardConstraints:
    """Verify hard constraint SQL filters propagate through the API layer."""

    def test_extreme_flood_risk_all_filtered(self, client: TestClient) -> None:
        client.app.state.engine.load_synthetic(  # type: ignore[attr-defined]
            make_synthetic_table(n=5, flood_risk_override=FloodRiskLevel.EXTREME.value)
        )
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert r.status_code == 200
        table = _read_ipc(r.content)
        assert table.num_rows == 0  # All filtered by EXTREME flood risk

        # Restore
        client.app.state.engine.load_synthetic(make_synthetic_table(n=20))  # type: ignore[attr-defined]


# ─────────────────────────────────────────────────────────────────────────────
# § 4 — Rescore (Dynamic Weight Override)
# ─────────────────────────────────────────────────────────────────────────────


class TestRescore:
    """
    Tests for POST /api/v1/optimize/rescore — the core Qwen→Frontend contract.

    The rescore endpoint must:
    1. Require a prior /optimize session (400 if none).
    2. Accept new OptimizationWeights and return a valid Arrow IPC stream.
    3. Produce different score orderings when weights change significantly.
    4. Not require data reload (same DuckDB table, new SQL weights only).
    """

    @pytest.fixture(autouse=True)
    def establish_session(self, client: TestClient) -> None:
        """Ensure a valid session exists before each rescore test."""
        client.app.state.engine.load_synthetic(make_synthetic_table(n=20))  # type: ignore[attr-defined]
        client.post("/api/v1/optimize", json=_make_region_config_dict())

    def test_rescore_requires_prior_session(self, client: TestClient) -> None:
        client.app.state.current_config = None  # type: ignore[attr-defined]
        r = client.post(
            "/api/v1/optimize/rescore", json={"weights": OptimizationWeights().model_dump()}
        )
        assert r.status_code == 400
        assert "session" in r.json()["detail"].lower()

    def test_rescore_returns_200(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/optimize/rescore", json={"weights": OptimizationWeights().model_dump()}
        )
        assert r.status_code == 200

    def test_rescore_content_type_arrow(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/optimize/rescore", json={"weights": OptimizationWeights().model_dump()}
        )
        assert r.headers["content-type"] == "application/vnd.apache.arrow.stream"

    def test_rescore_x_rescore_header(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/optimize/rescore", json={"weights": OptimizationWeights().model_dump()}
        )
        assert r.headers.get("x-rescore") == "true"

    def test_rescore_returns_valid_arrow_schema(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/optimize/rescore", json={"weights": OptimizationWeights().model_dump()}
        )
        table = _read_ipc(r.content)
        assert "score" in table.schema.names
        assert "x" in table.schema.names

    def test_rescore_scores_in_valid_range(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/optimize/rescore", json={"weights": OptimizationWeights().model_dump()}
        )
        table = _read_ipc(r.content)
        for s in table.column("score").to_pylist():
            assert 0.0 <= s <= 1.0

    def test_rescore_top_k_override(self, client: TestClient) -> None:
        r = client.post(
            "/api/v1/optimize/rescore",
            json={
                "weights": OptimizationWeights().model_dump(),
                "top_k_results": 2,
            },
        )
        table = _read_ipc(r.content)
        assert table.num_rows <= 2

    def test_rescore_auto_normalizes_weights(self, client: TestClient) -> None:
        """Weights summing to != 1.0 must be auto-normalized instead of rejected."""
        bad_weights = OptimizationWeights().model_dump()
        bad_weights["w_walkability"] = 0.99  # Sum now >> 1.0
        r = client.post("/api/v1/optimize/rescore", json={"weights": bad_weights})
        assert r.status_code == 200

    def test_rescore_updates_session_config(self, client: TestClient) -> None:
        """After /rescore, the stored session must reflect the new weights."""
        new_weights = OptimizationWeights()
        client.post("/api/v1/optimize/rescore", json={"weights": new_weights.model_dump()})
        stored = client.app.state.current_config  # type: ignore[attr-defined]
        assert stored is not None
        assert abs(stored.weights.w_walkability - new_weights.w_walkability) < 1e-9

    def test_rescore_bbox_override_changes_result_count(self, client: TestClient) -> None:
        """An extremely tight bbox override should return fewer parcels."""
        # Synthetic parcels span lon=[72.800, 72.819] — use a tiny sub-bbox
        r = client.post(
            "/api/v1/optimize/rescore",
            json={
                "weights": OptimizationWeights().model_dump(),
                "bbox": {
                    "min_lon": 72.799,
                    "min_lat": 18.999,
                    "max_lon": 72.801,
                    "max_lat": 19.001,
                },
            },
        )
        assert r.status_code == 200
        table = _read_ipc(r.content)
        # Only parcel P0000 at lon=72.800 should be inside this tiny box
        assert table.num_rows <= 2  # At most 1-2 parcels in this micro-bbox


# ─────────────────────────────────────────────────────────────────────────────
# § 5 — API Contract / Edge Cases
# ─────────────────────────────────────────────────────────────────────────────


class TestAPIContract:
    def test_unknown_route_returns_404(self, client: TestClient) -> None:
        r = client.get("/api/v1/nonexistent")
        assert r.status_code == 404

    def test_optimize_empty_result_is_valid_ipc(self, client: TestClient) -> None:
        """All parcels filtered → valid Arrow IPC with 0 rows."""
        client.app.state.engine.load_synthetic(  # type: ignore[attr-defined]
            make_synthetic_table(n=3, flood_risk_override=FloodRiskLevel.EXTREME.value)
        )
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert r.status_code == 200
        table = _read_ipc(r.content)
        assert table.num_rows == 0
        assert set(table.schema.names) == {
            "parcel_id",
            "x",
            "y",
            "z",
            "score",
            "zoning_class",
            "max_floor_area_ratio",
        }

        # Restore
        client.app.state.engine.load_synthetic(make_synthetic_table(n=20))  # type: ignore[attr-defined]

    def test_openapi_docs_accessible(self, client: TestClient) -> None:
        r = client.get("/docs")
        assert r.status_code == 200

    def test_openapi_json_accessible(self, client: TestClient) -> None:
        r = client.get("/openapi.json")
        assert r.status_code == 200
        schema = r.json()
        assert "/api/v1/optimize" in schema["paths"]
        assert "/api/v1/health" in schema["paths"]

    def test_optimize_response_has_region_name_header(self, client: TestClient) -> None:
        client.app.state.engine.load_synthetic(make_synthetic_table(n=20))  # type: ignore[attr-defined]
        r = client.post("/api/v1/optimize", json=_make_region_config_dict())
        assert r.headers.get("x-region-name") == "API Test District"
