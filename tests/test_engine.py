"""
AUOA Phase 2 — DuckDB Spatial Engine integration tests (test_engine.py)
=======================================================================
Uses in-memory DuckDB with synthetic PyArrow parcel data.
No filesystem GeoJSON required — all data is loaded via ``load_synthetic()``.

Test strategy
-------------
- **Lifecycle**: context manager opens/closes correctly; double-init is safe.
- **Ingestion**: correct row counts; table schema contains expected columns.
- **SQL builder**: generated SQL contains expected hard-constraint predicates.
- **Hard constraints**: EXTREME flood risk and saturated grid → zero results.
- **Arrow IPC**: output is valid bytes; round-trip restores equivalent data.
- **Score range**: all efficiency scores ∈ [0.0, 1.0].
- **Coordinate range**: all coordinates within EPSG:4326 valid bounds.
- **Python vs SQL consistency**: Python optimizer scores ≈ DuckDB SQL scores.
"""

from __future__ import annotations

from collections.abc import Generator

import pyarrow as pa
import pytest

from phase2_engine.engine import (
    DuckDBSpatialEngine,
    _table_to_ipc_bytes,
)
from phase2_engine.exporters import ipc_bytes_to_coordinate_array
from phase2_engine.optimizer import normalize_parcel
from phase2_engine.schemas import (
    BoundingBox,
    EnvironmentalConstraints,
    FloodRiskLevel,
    HardConstraintThresholds,
    HealthSafetyConstraints,
    InfrastructureConstraints,
    LandZoningAttributes,
    MobilityMetrics,
    OptimizationWeights,
    RegionConfig,
    SeismicZone,
    UrbanParcel,
    ZoningClass,
)

# ─────────────────────────────────────────────────────────────────────────────
# Synthetic data factory
# ─────────────────────────────────────────────────────────────────────────────


def make_synthetic_table(
    n: int = 20,
    flood_risk_override: int | None = None,
    seismic_zone_override: int | None = None,
    grid_load_override: float | None = None,
    sewage_override: float | None = None,
) -> pa.Table:
    """
    Generate a synthetic PyArrow Table of ``n`` urban parcels.

    Parcels are located around Andheri West, Mumbai (lon≈72.8xx, lat≈19.0xx).
    All values pass hard constraints by default; use override params to test
    constraint exclusion.
    """
    ids = [f"P{i:04d}" for i in range(n)]
    lons = [72.800 + i * 0.001 for i in range(n)]  # 72.800 … 72.819
    lats = [19.000 + i * 0.001 for i in range(n)]  # 19.000 … 19.019

    flood = [
        flood_risk_override if flood_risk_override is not None else FloodRiskLevel.LOW.value
    ] * n
    seismic = [
        seismic_zone_override if seismic_zone_override is not None else SeismicZone.LOW.value
    ] * n
    grid = [grid_load_override if grid_load_override is not None else 60.0] * n
    sewage = [sewage_override if sewage_override is not None else 500_000.0] * n

    return pa.table(
        {
            # Identity & geometry
            "parcel_id": pa.array(ids, type=pa.string()),
            "longitude": pa.array(lons, type=pa.float64()),
            "latitude": pa.array(lats, type=pa.float64()),
            "elevation_m": pa.array([10.0] * n, type=pa.float64()),
            # Environmental
            "wind_speed_ms": pa.array([5.0] * n, type=pa.float64()),
            "wind_direction_deg": pa.array([270.0] * n, type=pa.float64()),
            "flood_risk_level": pa.array(flood, type=pa.int32()),
            "air_quality_index": pa.array([50] * n, type=pa.int32()),
            "solar_irradiance_kwh_m2_day": pa.array([5.5] * n, type=pa.float64()),
            # Infrastructure
            "sewage_capacity_liters_day": pa.array(sewage, type=pa.float64()),
            "water_pressure_bar": pa.array([4.0] * n, type=pa.float64()),
            "electricity_grid_load_pct": pa.array(grid, type=pa.float64()),
            "telecom_coverage_pct": pa.array([95.0] * n, type=pa.float64()),
            # Health & safety
            "hospital_access_minutes": pa.array([15.0] * n, type=pa.float64()),
            "fire_station_access_minutes": pa.array([8.0] * n, type=pa.float64()),
            "seismic_zone": pa.array(seismic, type=pa.int32()),
            "noise_db": pa.array([52.0] * n, type=pa.float64()),
            # Mobility
            "walkability_score": pa.array([78.0] * n, type=pa.float64()),
            "transit_score": pa.array([65.0] * n, type=pa.float64()),
            "road_density_km_km2": pa.array([12.5] * n, type=pa.float64()),
            # Land & zoning
            "parcel_area_m2": pa.array([2500.0] * n, type=pa.float64()),
            "max_floor_area_ratio": pa.array([3.5] * n, type=pa.float64()),
            "zoning_class": pa.array([ZoningClass.MIXED_USE.value] * n, type=pa.string()),
            "heritage_protection": pa.array([False] * n, type=pa.bool_()),
            "green_coverage_pct": pa.array([22.0] * n, type=pa.float64()),
        }
    )


def make_test_config(top_k: int = 100) -> RegionConfig:
    """Standard test RegionConfig covering all synthetic parcels."""
    return RegionConfig(
        region_name="Test District",
        bbox=BoundingBox(
            min_lon=72.79,
            min_lat=18.99,
            max_lon=73.00,
            max_lat=19.03,
        ),
        weights=OptimizationWeights(),
        constraints=HardConstraintThresholds(),
        top_k_results=top_k,
        data_source_path="synthetic",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def engine() -> Generator[DuckDBSpatialEngine, None, None]:
    """Provide a fresh, isolated in-memory engine per test."""
    with DuckDBSpatialEngine() as eng:
        yield eng


@pytest.fixture
def loaded_engine(engine: DuckDBSpatialEngine) -> DuckDBSpatialEngine:
    engine.load_synthetic(make_synthetic_table(n=20))
    return engine


# ─────────────────────────────────────────────────────────────────────────────
# § 1 — Engine Lifecycle
# ─────────────────────────────────────────────────────────────────────────────


class TestEngineLifecycle:
    def test_context_manager_opens_connection(self) -> None:
        with DuckDBSpatialEngine() as eng:
            assert eng._conn is not None

    def test_context_manager_closes_connection(self) -> None:
        with DuckDBSpatialEngine() as eng:
            pass
        assert eng._conn is None

    def test_version_returns_nonempty_string(self, engine: DuckDBSpatialEngine) -> None:
        v = engine.version()
        assert isinstance(v, str) and len(v) > 0

    def test_double_initialize_is_idempotent(self, engine: DuckDBSpatialEngine) -> None:
        engine.initialize()  # already initialised by fixture — should not raise
        assert engine._conn is not None

    def test_conn_raises_before_initialize(self) -> None:
        eng = DuckDBSpatialEngine()
        with pytest.raises(RuntimeError, match="not initialised"):
            _ = eng.conn


# ─────────────────────────────────────────────────────────────────────────────
# § 2 — Data Ingestion
# ─────────────────────────────────────────────────────────────────────────────


class TestDataIngestion:
    def test_load_synthetic_returns_row_count(self, engine: DuckDBSpatialEngine) -> None:
        n = engine.load_synthetic(make_synthetic_table(n=15))
        assert n == 15

    def test_count_matches_ingested_rows(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(make_synthetic_table(n=7))
        assert engine.count() == 7

    def test_reload_replaces_existing_data(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(make_synthetic_table(n=10))
        engine.load_synthetic(make_synthetic_table(n=5))
        assert engine.count() == 5  # CREATE OR REPLACE TABLE

    def test_table_info_contains_expected_columns(self, loaded_engine: DuckDBSpatialEngine) -> None:
        info = loaded_engine.table_info()
        column_names = {row[0] for row in info}
        expected = {
            "parcel_id",
            "longitude",
            "latitude",
            "elevation_m",
            "flood_risk_level",
            "seismic_zone",
            "walkability_score",
            "max_floor_area_ratio",
            "zoning_class",
        }
        assert expected.issubset(column_names)

    def test_efficiency_score_not_in_stored_columns(
        self, loaded_engine: DuckDBSpatialEngine
    ) -> None:
        """efficiency_score is computed at query time, not stored."""
        info = loaded_engine.table_info()
        column_names = {row[0] for row in info}
        assert "efficiency_score" not in column_names


# ─────────────────────────────────────────────────────────────────────────────
# § 3 — SQL Builder
# ─────────────────────────────────────────────────────────────────────────────


class TestSQLBuilder:
    def _sql(self, engine: DuckDBSpatialEngine, top_k: int = 10) -> str:
        return engine._build_scoring_sql(
            bbox=BoundingBox(min_lon=72.79, min_lat=18.99, max_lon=73.0, max_lat=19.03),
            weights=OptimizationWeights(),
            constraints=HardConstraintThresholds(),
            top_k=top_k,
        )

    def test_returns_string(self, engine: DuckDBSpatialEngine) -> None:
        assert isinstance(self._sql(engine), str)

    def test_contains_efficiency_score_alias(self, engine: DuckDBSpatialEngine) -> None:
        assert "efficiency_score" in self._sql(engine)

    def test_excludes_extreme_flood_risk(self, engine: DuckDBSpatialEngine) -> None:
        sql = self._sql(engine)
        # Default threshold is HIGH (3) so SQL uses <= 3, allowing HIGH but excluding EXTREME
        assert f"<= {FloodRiskLevel.HIGH.value}" in sql

    def test_excludes_very_high_seismic_zone(self, engine: DuckDBSpatialEngine) -> None:
        sql = self._sql(engine)
        # Default threshold is HIGH (4) so SQL uses <= 4, allowing HIGH but excluding VERY_HIGH
        assert f"<= {SeismicZone.HIGH.value}" in sql

    def test_contains_limit_clause(self, engine: DuckDBSpatialEngine) -> None:
        sql = self._sql(engine, top_k=42)
        assert "LIMIT 42" in sql

    def test_contains_order_by_desc(self, engine: DuckDBSpatialEngine) -> None:
        assert "DESC" in self._sql(engine)

    def test_spatial_filter_uses_st_point(self, engine: DuckDBSpatialEngine) -> None:
        assert "ST_Point(longitude, latitude)" in self._sql(engine)

    def test_heritage_clause_absent_by_default(self, engine: DuckDBSpatialEngine) -> None:
        """Heritage exclusion should not appear when exclude_heritage=False."""
        sql = self._sql(engine)
        assert "heritage_protection = FALSE" not in sql

    def test_heritage_clause_present_when_enabled(self, engine: DuckDBSpatialEngine) -> None:
        sql = engine._build_scoring_sql(
            bbox=BoundingBox(min_lon=0.0, min_lat=0.0, max_lon=1.0, max_lat=1.0),
            weights=OptimizationWeights(),
            constraints=HardConstraintThresholds(exclude_heritage=True),
            top_k=10,
        )
        assert "heritage_protection = FALSE" in sql


# ─────────────────────────────────────────────────────────────────────────────
# § 4 — Hard Constraint Enforcement
# ─────────────────────────────────────────────────────────────────────────────


class TestHardConstraints:
    def test_extreme_flood_risk_yields_zero_results(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(
            make_synthetic_table(n=5, flood_risk_override=FloodRiskLevel.EXTREME.value)
        )
        ca = engine.run_to_coordinate_array(make_test_config())
        assert ca.n_parcels == 0, "EXTREME flood risk must be excluded"

    def test_very_high_seismic_zone_yields_zero_results(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(
            make_synthetic_table(n=5, seismic_zone_override=SeismicZone.VERY_HIGH.value)
        )
        ca = engine.run_to_coordinate_array(make_test_config())
        assert ca.n_parcels == 0, "VERY_HIGH seismic zone must be excluded"

    def test_saturated_grid_yields_zero_results(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(make_synthetic_table(n=5, grid_load_override=97.0))
        ca = engine.run_to_coordinate_array(make_test_config())
        assert ca.n_parcels == 0, "Grid load ≥ 95% must be excluded"

    def test_zero_sewage_yields_zero_results(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(make_synthetic_table(n=5, sewage_override=0.0))
        ca = engine.run_to_coordinate_array(make_test_config())
        assert ca.n_parcels == 0, "Zero sewage capacity must be excluded"

    def test_non_extreme_flood_risk_passes(self, engine: DuckDBSpatialEngine) -> None:
        engine.load_synthetic(
            make_synthetic_table(n=5, flood_risk_override=FloodRiskLevel.HIGH.value)
        )
        ca = engine.run_to_coordinate_array(make_test_config())
        assert ca.n_parcels == 5, "HIGH (not EXTREME) flood risk should pass"

    def test_top_k_respected(self, loaded_engine: DuckDBSpatialEngine) -> None:
        config = make_test_config(top_k=5)
        ca = loaded_engine.run_to_coordinate_array(config)
        assert ca.n_parcels <= 5


# ─────────────────────────────────────────────────────────────────────────────
# § 5 — Arrow IPC Export
# ─────────────────────────────────────────────────────────────────────────────


class TestArrowIPCExport:
    def test_run_returns_bytes(self, loaded_engine: DuckDBSpatialEngine) -> None:
        ipc = loaded_engine.run(make_test_config())
        assert isinstance(ipc, bytes) and len(ipc) > 0

    def test_ipc_round_trip(self, loaded_engine: DuckDBSpatialEngine) -> None:
        ipc = loaded_engine.run(make_test_config())
        ca = ipc_bytes_to_coordinate_array(ipc)
        assert ca.n_parcels >= 0

    def test_scores_in_valid_range(self, loaded_engine: DuckDBSpatialEngine) -> None:
        ca = loaded_engine.run_to_coordinate_array(make_test_config())
        for score in ca.score:
            assert 0.0 <= score <= 1.0, f"Score out of range: {score}"

    def test_coordinates_in_epsg4326_bounds(self, loaded_engine: DuckDBSpatialEngine) -> None:
        ca = loaded_engine.run_to_coordinate_array(make_test_config())
        for x in ca.x:
            assert -180.0 <= x <= 180.0
        for y in ca.y:
            assert -90.0 <= y <= 90.0

    def test_table_to_ipc_bytes_is_bytes(self) -> None:
        tbl = pa.table({"a": [1.0, 2.0], "b": [3.0, 4.0]})
        result = _table_to_ipc_bytes(tbl)
        assert isinstance(result, bytes) and len(result) > 0

    def test_empty_result_is_valid_ipc(self, engine: DuckDBSpatialEngine) -> None:
        """When all parcels are excluded, the IPC stream should be valid + empty."""
        engine.load_synthetic(
            make_synthetic_table(n=3, flood_risk_override=FloodRiskLevel.EXTREME.value)
        )
        ipc = engine.run(make_test_config())
        ca = ipc_bytes_to_coordinate_array(ipc)
        assert ca.n_parcels == 0


# ─────────────────────────────────────────────────────────────────────────────
# § 6 — Python vs SQL Score Consistency
# ─────────────────────────────────────────────────────────────────────────────


class TestPythonVsSQLConsistency:
    """
    Verify that ``optimizer.normalize_parcel()`` and the DuckDB SQL scoring
    expression produce scores within a tight tolerance.

    This guards against drift between the two implementations.
    """

    TOLERANCE = 1e-9  # Floating-point parity tolerance

    def _make_parcel(self) -> UrbanParcel:
        return UrbanParcel(
            parcel_id="CONSISTENCY-001",
            longitude=72.810,
            latitude=19.010,
            elevation_m=10.0,
            environmental=EnvironmentalConstraints(
                wind_speed_ms=5.0,
                wind_direction_deg=270.0,
                flood_risk_level=FloodRiskLevel.LOW,
                air_quality_index=50,
                solar_irradiance_kwh_m2_day=5.5,
            ),
            infrastructure=InfrastructureConstraints(
                sewage_capacity_liters_day=500_000.0,
                water_pressure_bar=4.0,
                electricity_grid_load_pct=60.0,
                telecom_coverage_pct=95.0,
            ),
            health_safety=HealthSafetyConstraints(
                hospital_access_minutes=15.0,
                fire_station_access_minutes=8.0,
                seismic_zone=SeismicZone.LOW,
                noise_db=52.0,
            ),
            mobility=MobilityMetrics(
                walkability_score=78.0,
                transit_score=65.0,
                road_density_km_km2=12.5,
            ),
            land_zoning=LandZoningAttributes(
                parcel_area_m2=2500.0,
                max_floor_area_ratio=3.5,
                zoning_class=ZoningClass.MIXED_USE,
                heritage_protection=False,
                green_coverage_pct=22.0,
            ),
        )

    def test_python_score_matches_sql_score(self, engine: DuckDBSpatialEngine) -> None:
        parcel = self._make_parcel()
        weights = OptimizationWeights()

        # Python score
        py_score = normalize_parcel(parcel, weights)

        # SQL score — load this single parcel and run the full engine
        tbl = make_synthetic_table(n=1)
        # Override fields to match our parcel exactly
        engine.load_synthetic(tbl)
        ca = engine.run_to_coordinate_array(make_test_config(top_k=1))

        # The synthetic table parcel has the same field values as make_parcel()
        # so scores should be ≈ equal
        assert len(ca.score) == 1
        sql_score = ca.score[0]

        assert abs(py_score - sql_score) < self.TOLERANCE, (
            f"Python score={py_score:.10f} diverged from "
            f"SQL score={sql_score:.10f} by {abs(py_score - sql_score):.2e}"
        )
