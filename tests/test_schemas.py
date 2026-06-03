"""
AUOA Phase 2 — Schema validation test suite (test_schemas.py)
=============================================================
Validates Pydantic V2 strict type enforcement for all data contract models.

Test strategy
-------------
- Positive: valid models construct without error.
- Negative: invalid inputs (wrong type, out-of-range, sum != 1.0) raise
  ``pydantic.ValidationError``.
- Semantic: enum ordering, WKT format, property correctness.
- Round-trip: JSON serialise → deserialise produces identical models.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from phase2_engine.schemas import (
    BoundingBox,
    CoordinateArray,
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
# Shared fixtures
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture()
def valid_env() -> EnvironmentalConstraints:
    return EnvironmentalConstraints(
        wind_speed_ms=5.0,
        wind_direction_deg=270.0,
        flood_risk_level=FloodRiskLevel.LOW,
        air_quality_index=42,
        solar_irradiance_kwh_m2_day=5.5,
    )


@pytest.fixture()
def valid_infra() -> InfrastructureConstraints:
    return InfrastructureConstraints(
        sewage_capacity_liters_day=500_000.0,
        water_pressure_bar=4.0,
        electricity_grid_load_pct=60.0,
        telecom_coverage_pct=95.0,
    )


@pytest.fixture()
def valid_health() -> HealthSafetyConstraints:
    return HealthSafetyConstraints(
        hospital_access_minutes=15.0,
        fire_station_access_minutes=8.0,
        seismic_zone=SeismicZone.LOW,
        noise_db=52.0,
    )


@pytest.fixture()
def valid_mobility() -> MobilityMetrics:
    return MobilityMetrics(
        walkability_score=78.0,
        transit_score=65.0,
        road_density_km_km2=12.5,
    )


@pytest.fixture()
def valid_land() -> LandZoningAttributes:
    return LandZoningAttributes(
        parcel_area_m2=2500.0,
        max_floor_area_ratio=3.5,
        zoning_class=ZoningClass.MIXED_USE,
        heritage_protection=False,
        green_coverage_pct=22.0,
    )


@pytest.fixture()
def valid_parcel(
    valid_env: EnvironmentalConstraints,
    valid_infra: InfrastructureConstraints,
    valid_health: HealthSafetyConstraints,
    valid_mobility: MobilityMetrics,
    valid_land: LandZoningAttributes,
) -> UrbanParcel:
    return UrbanParcel(
        parcel_id="PARCEL-001",
        longitude=72.8777,
        latitude=19.0760,
        elevation_m=14.0,
        environmental=valid_env,
        infrastructure=valid_infra,
        health_safety=valid_health,
        mobility=valid_mobility,
        land_zoning=valid_land,
    )


@pytest.fixture()
def default_weights() -> OptimizationWeights:
    """Default OptimizationWeights — weights sum to 1.0 by definition."""
    return OptimizationWeights()


# ─────────────────────────────────────────────────────────────────────────────
# § 1 — Enum Tests
# ─────────────────────────────────────────────────────────────────────────────


class TestEnums:
    def test_flood_risk_ordering(self) -> None:
        assert FloodRiskLevel.NONE < FloodRiskLevel.LOW
        assert FloodRiskLevel.LOW < FloodRiskLevel.MEDIUM
        assert FloodRiskLevel.HIGH < FloodRiskLevel.EXTREME

    def test_seismic_zone_ordering(self) -> None:
        assert SeismicZone.VERY_LOW < SeismicZone.LOW
        assert SeismicZone.HIGH < SeismicZone.VERY_HIGH

    def test_zoning_class_string_values(self) -> None:
        assert ZoningClass.MIXED_USE.value == "mixed_use"
        assert ZoningClass.TRANSIT_ORIENTED.value == "transit_oriented"
        assert ZoningClass.GREEN_SPACE.value == "green_space"

    def test_flood_risk_int_comparison(self) -> None:
        """Verify IntEnum supports direct integer SQL-like comparison."""
        assert FloodRiskLevel.EXTREME.value == 4
        assert FloodRiskLevel.EXTREME > 3  # SQL: flood_risk_level < 4

    def test_seismic_zone_int_comparison(self) -> None:
        assert SeismicZone.VERY_HIGH.value == 5
        assert SeismicZone.VERY_HIGH > 4  # SQL: seismic_zone < 5


# ─────────────────────────────────────────────────────────────────────────────
# § 2 — EnvironmentalConstraints
# ─────────────────────────────────────────────────────────────────────────────


class TestEnvironmentalConstraints:
    def test_valid_construction(self, valid_env: EnvironmentalConstraints) -> None:
        assert valid_env.wind_speed_ms == 5.0
        assert valid_env.flood_risk_level == FloodRiskLevel.LOW
        assert valid_env.air_quality_index == 42

    def test_rejects_negative_wind_speed(self) -> None:
        with pytest.raises(ValidationError) as exc:
            EnvironmentalConstraints(
                wind_speed_ms=-1.0,
                wind_direction_deg=0.0,
                flood_risk_level=FloodRiskLevel.NONE,
                air_quality_index=0,
                solar_irradiance_kwh_m2_day=5.0,
            )
        assert "wind_speed_ms" in str(exc.value)

    def test_rejects_aqi_above_500(self) -> None:
        invalid_aqi: int = 501
        with pytest.raises(ValidationError):
            EnvironmentalConstraints(
                wind_speed_ms=5.0,
                wind_direction_deg=0.0,
                flood_risk_level=FloodRiskLevel.NONE,
                air_quality_index=invalid_aqi,
                solar_irradiance_kwh_m2_day=5.0,
            )

    def test_rejects_wind_direction_360(self) -> None:
        """360° is excluded (lt=360.0) — 0° is the canonical north direction."""
        with pytest.raises(ValidationError):
            EnvironmentalConstraints(
                wind_speed_ms=5.0,
                wind_direction_deg=360.0,
                flood_risk_level=FloodRiskLevel.NONE,
                air_quality_index=0,
                solar_irradiance_kwh_m2_day=5.0,
            )

    def test_rejects_solar_above_12(self) -> None:
        with pytest.raises(ValidationError):
            EnvironmentalConstraints(
                wind_speed_ms=5.0,
                wind_direction_deg=0.0,
                flood_risk_level=FloodRiskLevel.NONE,
                air_quality_index=0,
                solar_irradiance_kwh_m2_day=12.001,
            )

    def test_strict_mode_rejects_string_for_float(self) -> None:
        """Pydantic strict=True must reject string → float coercion."""
        with pytest.raises(ValidationError):
            EnvironmentalConstraints(
                wind_speed_ms="5.0",  # type: ignore[arg-type]
                wind_direction_deg=0.0,
                flood_risk_level=FloodRiskLevel.NONE,
                air_quality_index=0,
                solar_irradiance_kwh_m2_day=5.0,
            )

    def test_strict_mode_accepts_int_for_float(self) -> None:
        """
        Pydantic V2 strict mode follows PEP 3141 (numeric tower):
        ``int`` is a valid subtype of ``float``, so passing an int to a
        ``float`` field is permitted even in strict mode.
        This tests that the engine correctly handles integer-valued inputs
        from the LLM agent (which may emit JSON integers for decimal fields).
        """
        env = EnvironmentalConstraints(
            wind_speed_ms=5,  # int accepted as float
            wind_direction_deg=0.0,
            flood_risk_level=FloodRiskLevel.NONE,
            air_quality_index=0,
            solar_irradiance_kwh_m2_day=5.0,
        )
        assert env.wind_speed_ms == 5.0


# ─────────────────────────────────────────────────────────────────────────────
# § 3 — InfrastructureConstraints
# ─────────────────────────────────────────────────────────────────────────────


class TestInfrastructureConstraints:
    def test_valid_construction(self, valid_infra: InfrastructureConstraints) -> None:
        assert valid_infra.sewage_capacity_liters_day == 500_000.0

    def test_rejects_negative_sewage(self) -> None:
        with pytest.raises(ValidationError):
            InfrastructureConstraints(
                sewage_capacity_liters_day=-100.0,
                water_pressure_bar=4.0,
                electricity_grid_load_pct=60.0,
                telecom_coverage_pct=90.0,
            )

    def test_rejects_grid_load_above_100(self) -> None:
        with pytest.raises(ValidationError):
            InfrastructureConstraints(
                sewage_capacity_liters_day=1000.0,
                water_pressure_bar=4.0,
                electricity_grid_load_pct=100.1,
                telecom_coverage_pct=90.0,
            )


# ─────────────────────────────────────────────────────────────────────────────
# § 4 — OptimizationWeights
# ─────────────────────────────────────────────────────────────────────────────


class TestOptimizationWeights:
    def test_default_weights_sum_to_one(self, default_weights: OptimizationWeights) -> None:
        total = sum(default_weights.as_dict().values())
        assert abs(total - 1.0) < 1e-6, f"Default weights sum = {total}"

    def test_default_weights_count(self, default_weights: OptimizationWeights) -> None:
        """There must be exactly 15 objective weights."""
        assert len(default_weights.as_dict()) == 15

    def test_custom_weights_valid(self) -> None:
        # Equal weights across all 15 objectives
        w = 1.0 / 15.0
        weights = OptimizationWeights(
            w_air_quality=w,
            w_solar_irradiance=w,
            w_wind_comfort=w,
            w_sewage_capacity=w,
            w_water_pressure=w,
            w_electricity_availability=w,
            w_telecom_coverage=w,
            w_hospital_access=w,
            w_fire_station_access=w,
            w_noise_comfort=w,
            w_walkability=w,
            w_transit=w,
            w_road_density=w,
            w_green_coverage=w,
            w_floor_area_ratio=w,
        )
        assert abs(sum(weights.as_dict().values()) - 1.0) < 1e-6

    def test_normalizes_weights_not_summing_to_one(self) -> None:
        # All 15 weights set to 0.1 = 1.5 total → must be normalized
        weights = OptimizationWeights(
            w_air_quality=0.1,
            w_solar_irradiance=0.1,
            w_wind_comfort=0.1,
            w_sewage_capacity=0.1,
            w_water_pressure=0.1,
            w_electricity_availability=0.1,
            w_telecom_coverage=0.1,
            w_hospital_access=0.1,
            w_fire_station_access=0.1,
            w_noise_comfort=0.1,
            w_walkability=0.1,
            w_transit=0.1,
            w_road_density=0.1,
            w_green_coverage=0.1,
            w_floor_area_ratio=0.1,
        )
        total = sum(weights.as_dict().values())
        assert abs(total - 1.0) < 1e-6
        assert abs(weights.w_air_quality - (1.0 / 15.0)) < 1e-6

    def test_rejects_negative_weight(self) -> None:
        with pytest.raises(ValidationError):
            OptimizationWeights(w_walkability=-0.01)

    def test_rejects_weight_above_one(self) -> None:
        with pytest.raises(ValidationError):
            OptimizationWeights(w_walkability=1.5)


# ─────────────────────────────────────────────────────────────────────────────
# § 5 — BoundingBox
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundingBox:
    def test_valid_bbox(self) -> None:
        bbox = BoundingBox(min_lon=72.8, min_lat=18.9, max_lon=73.0, max_lat=19.2)
        assert bbox.area_deg2 > 0.0

    def test_wkt_contains_polygon_keyword(self) -> None:
        bbox = BoundingBox(min_lon=0.0, min_lat=0.0, max_lon=1.0, max_lat=1.0)
        assert bbox.as_wkt.startswith("POLYGON((")

    def test_wkt_closes_ring(self) -> None:
        """WKT ring must start and end with the same coordinate."""
        bbox = BoundingBox(min_lon=10.0, min_lat=20.0, max_lon=11.0, max_lat=21.0)
        wkt = bbox.as_wkt
        # The first and last coordinate pairs should be identical
        coords = wkt.replace("POLYGON((", "").replace("))", "").split(", ")
        assert coords[0] == coords[-1], "WKT ring must be closed"

    def test_rejects_inverted_longitude(self) -> None:
        with pytest.raises(ValidationError) as exc:
            BoundingBox(min_lon=73.0, min_lat=18.9, max_lon=72.8, max_lat=19.2)
        assert "max_lon" in str(exc.value)

    def test_rejects_inverted_latitude(self) -> None:
        with pytest.raises(ValidationError) as exc:
            BoundingBox(min_lon=72.8, min_lat=19.2, max_lon=73.0, max_lat=18.9)
        assert "max_lat" in str(exc.value)

    def test_rejects_equal_longitude(self) -> None:
        """Degenerate zero-width bbox should fail (strictly greater than)."""
        with pytest.raises(ValidationError):
            BoundingBox(min_lon=72.8, min_lat=18.9, max_lon=72.8, max_lat=19.2)

    def test_geojson_path_optional(self) -> None:
        bbox = BoundingBox(min_lon=0.0, min_lat=0.0, max_lon=1.0, max_lat=1.0)
        assert bbox.geojson_path is None

    def test_geojson_path_accepted(self) -> None:
        bbox = BoundingBox(
            min_lon=0.0,
            min_lat=0.0,
            max_lon=1.0,
            max_lat=1.0,
            geojson_path="/data/district.geojson",
        )
        assert bbox.geojson_path == "/data/district.geojson"


# ─────────────────────────────────────────────────────────────────────────────
# § 6 — HardConstraintThresholds
# ─────────────────────────────────────────────────────────────────────────────


class TestHardConstraintThresholds:
    def test_default_thresholds(self) -> None:
        t = HardConstraintThresholds()
        assert t.max_flood_risk == FloodRiskLevel.HIGH
        assert t.max_seismic_zone == SeismicZone.HIGH
        assert t.max_grid_load_pct == 95.0
        assert t.exclude_heritage is False

    def test_custom_thresholds(self) -> None:
        t = HardConstraintThresholds(
            max_flood_risk=FloodRiskLevel.MEDIUM,
            exclude_heritage=True,
        )
        assert t.max_flood_risk == FloodRiskLevel.MEDIUM
        assert t.exclude_heritage is True


# ─────────────────────────────────────────────────────────────────────────────
# § 7 — CoordinateArray
# ─────────────────────────────────────────────────────────────────────────────


class TestCoordinateArray:
    def test_valid_construction(self) -> None:
        ca = CoordinateArray(
            parcel_ids=["P1", "P2", "P3"],
            x=[72.87, 72.88, 72.89],
            y=[19.07, 19.08, 19.09],
            z=[10.0, 15.0, 20.0],
            score=[0.85, 0.72, 0.61],
            zoning_class=["mixed_use", "residential", "commercial"],
            max_floor_area_ratio=[1.0, 2.0, 3.0],
        )
        assert ca.n_parcels == 3

    def test_n_parcels_property(self) -> None:
        ca = CoordinateArray(
            parcel_ids=["P1"],
            x=[72.87],
            y=[19.07],
            z=[10.0],
            score=[0.85],
            zoning_class=["mixed_use"],
            max_floor_area_ratio=[1.0],
        )
        assert ca.n_parcels == 1

    def test_rejects_mismatched_x_length(self) -> None:
        with pytest.raises(ValidationError) as exc:
            CoordinateArray(
                parcel_ids=["P1"],
                x=[72.87, 72.88],  # length 2 — mismatch
                y=[19.07],
                z=[10.0],
                score=[0.85],
                zoning_class=["mixed_use"],
                max_floor_area_ratio=[1.0],
            )
        assert "equal length" in str(exc.value)

    def test_rejects_mismatched_score_length(self) -> None:
        with pytest.raises(ValidationError):
            CoordinateArray(
                parcel_ids=["P1", "P2"],
                x=[72.87, 72.88],
                y=[19.07, 19.08],
                z=[10.0, 15.0],
                score=[0.85],  # length 1 — mismatch
                zoning_class=["mixed_use", "residential"],
                max_floor_area_ratio=[1.0, 2.0],
            )

    def test_empty_coordinate_array_valid(self) -> None:
        """Empty arrays are valid (no parcels passed the filters)."""
        ca = CoordinateArray(
            parcel_ids=[],
            x=[],
            y=[],
            z=[],
            score=[],
            zoning_class=[],
            max_floor_area_ratio=[],
        )
        assert ca.n_parcels == 0


# ─────────────────────────────────────────────────────────────────────────────
# § 8 — UrbanParcel Integration
# ─────────────────────────────────────────────────────────────────────────────


class TestUrbanParcel:
    def test_valid_parcel_fields(self, valid_parcel: UrbanParcel) -> None:
        assert valid_parcel.parcel_id == "PARCEL-001"
        assert valid_parcel.longitude == 72.8777
        assert valid_parcel.environmental.flood_risk_level == FloodRiskLevel.LOW

    def test_model_dump_includes_sub_models(self, valid_parcel: UrbanParcel) -> None:
        data = valid_parcel.model_dump()
        assert "environmental" in data
        assert data["environmental"]["flood_risk_level"] == FloodRiskLevel.LOW.value
        assert "land_zoning" in data

    def test_json_roundtrip(self, valid_parcel: UrbanParcel) -> None:
        json_str = valid_parcel.model_dump_json()
        restored = UrbanParcel.model_validate_json(json_str)
        assert restored.parcel_id == valid_parcel.parcel_id
        assert restored.longitude == valid_parcel.longitude
        assert (
            restored.environmental.flood_risk_level == valid_parcel.environmental.flood_risk_level
        )
        assert restored.land_zoning.zoning_class == valid_parcel.land_zoning.zoning_class

    def test_rejects_longitude_above_180(
        self,
        valid_env: EnvironmentalConstraints,
        valid_infra: InfrastructureConstraints,
        valid_health: HealthSafetyConstraints,
        valid_mobility: MobilityMetrics,
        valid_land: LandZoningAttributes,
    ) -> None:
        with pytest.raises(ValidationError):
            UrbanParcel(
                parcel_id="BAD",
                longitude=200.0,
                latitude=19.0,
                elevation_m=0.0,
                environmental=valid_env,
                infrastructure=valid_infra,
                health_safety=valid_health,
                mobility=valid_mobility,
                land_zoning=valid_land,
            )

    def test_rejects_latitude_above_90(
        self,
        valid_env: EnvironmentalConstraints,
        valid_infra: InfrastructureConstraints,
        valid_health: HealthSafetyConstraints,
        valid_mobility: MobilityMetrics,
        valid_land: LandZoningAttributes,
    ) -> None:
        with pytest.raises(ValidationError):
            UrbanParcel(
                parcel_id="BAD",
                longitude=72.0,
                latitude=91.0,
                elevation_m=0.0,
                environmental=valid_env,
                infrastructure=valid_infra,
                health_safety=valid_health,
                mobility=valid_mobility,
                land_zoning=valid_land,
            )


# ─────────────────────────────────────────────────────────────────────────────
# § 9 — RegionConfig
# ─────────────────────────────────────────────────────────────────────────────


class TestRegionConfig:
    def test_valid_region_config(self) -> None:
        config = RegionConfig(
            region_name="Andheri West",
            bbox=BoundingBox(
                min_lon=72.82,
                min_lat=19.10,
                max_lon=72.85,
                max_lat=19.14,
            ),
            weights=OptimizationWeights(),
            top_k_results=200,
            data_source_path="/data/mumbai_parcels.geojson",
        )
        assert config.region_name == "Andheri West"
        assert config.top_k_results == 200

    def test_default_constraints(self) -> None:
        config = RegionConfig(
            region_name="Test",
            bbox=BoundingBox(min_lon=0.0, min_lat=0.0, max_lon=1.0, max_lat=1.0),
            weights=OptimizationWeights(),
            data_source_path="/data/test.geojson",
        )
        assert config.constraints.max_flood_risk == FloodRiskLevel.HIGH

    def test_top_k_below_minimum_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RegionConfig(
                region_name="Test",
                bbox=BoundingBox(min_lon=0.0, min_lat=0.0, max_lon=1.0, max_lat=1.0),
                weights=OptimizationWeights(),
                data_source_path="/data/test.geojson",
                top_k_results=0,
            )

    def test_top_k_above_maximum_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RegionConfig(
                region_name="Test",
                bbox=BoundingBox(min_lon=0.0, min_lat=0.0, max_lon=1.0, max_lat=1.0),
                weights=OptimizationWeights(),
                data_source_path="/data/test.geojson",
                top_k_results=500_001,
            )
