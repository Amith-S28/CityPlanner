"""
AUOA Phase 2 — Canonical Data Contract (schemas.py)
====================================================
Defines the strict Pydantic V2 type system for all urban parcel variables,
optimization weights, geographic scope, and output coordinate arrays.

Design principles
-----------------
- ``ConfigDict(strict=True)`` — Zero implicit type coercion. All fields must be
  the declared Python type exactly. Prevents silent data corruption from LLM
  agent JSON output.
- Units encoded in field names: ``_ms``, ``_bar``, ``_pct``, ``_m2``, ``_db``.
- All numeric bounds explicit via ``Field(ge=..., le=...)``.
- Hard-constraint enums (FloodRiskLevel, SeismicZone) use ``IntEnum`` for
  direct SQL integer comparison without additional parsing.
- ``OptimizationWeights`` carries a ``@model_validator`` enforcing sum == 1.0.

Constraint taxonomy
-------------------
HARD (SQL ``WHERE`` exclusion — not scored, binary):
  - ``flood_risk_level >= FloodRiskLevel.EXTREME``
  - ``seismic_zone >= SeismicZone.VERY_HIGH``
  - ``sewage_capacity_liters_day <= 0`` (unconnected parcel)
  - ``electricity_grid_load_pct >= 95.0`` (saturated distribution grid)
  - ``heritage_protection == True`` (optional, configurable)

SOFT (Weighted objective, normalized to [0.0, 1.0] efficiency scale):
  All remaining 15 variables, controlled by ``OptimizationWeights``.
"""

from __future__ import annotations

from enum import Enum, IntEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing_extensions import Self  # Python 3.10 compat

# ─────────────────────────────────────────────────────────────────────────────
# § 1 — Enumerations
# ─────────────────────────────────────────────────────────────────────────────


class FloodRiskLevel(IntEnum):
    """
    Standardized flood risk classification.

    Aligned with FEMA FIRM categories and JBA global flood risk methodology.
    Using ``IntEnum`` allows direct SQL integer comparison::

        WHERE flood_risk_level < 4  -- excludes EXTREME
    """

    NONE = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    EXTREME = 4


class SeismicZone(IntEnum):
    """
    Seismic hazard zone classification.

    Aligned with IS:1893-2016 (Bureau of Indian Standards) and USGS National
    Seismic Hazard Maps. VERY_HIGH zones are unconditionally excluded::

        WHERE seismic_zone < 5  -- excludes VERY_HIGH
    """

    VERY_LOW = 1
    LOW = 2
    MEDIUM = 3
    HIGH = 4
    VERY_HIGH = 5


class ZoningClass(str, Enum):
    """
    Municipal zoning classification codes.

    Governs permissible land use, maximum FAR, and development typologies.
    Uses ``str`` mixin so the value serialises as a plain string in JSON/Arrow.
    """

    RESIDENTIAL = "residential"
    COMMERCIAL = "commercial"
    INDUSTRIAL = "industrial"
    MIXED_USE = "mixed_use"
    GREEN_SPACE = "green_space"
    INSTITUTIONAL = "institutional"
    TRANSIT_ORIENTED = "transit_oriented"
    ZOO = "zoo"
    WATER_PARK = "water_park"
    MALL = "mall"
    PARKING = "parking"
    ROAD_HIGHWAY = "road_highway"
    ROAD_ARTERIAL = "road_arterial"
    ROAD_CONNECTOR = "road_connector"
    ROAD_NORMAL = "road_normal"
    ROAD_VEINAL = "road_veinal"
    SCHOOL = "school"
    ROUNDABOUT = "roundabout"
    TRIANGULAR_PARCEL = "triangular_parcel"


# ─────────────────────────────────────────────────────────────────────────────
# § 2 — Constraint Sub-Models (composable, each validates independently)
# ─────────────────────────────────────────────────────────────────────────────


class EnvironmentalConstraints(BaseModel):
    """
    Environmental hazard and renewable resource variables for a parcel.

    Data sources: ERA5 reanalysis (wind/solar), FIRMS satellite (air quality),
    JBA / FEMA flood hazard maps (flood risk).
    """

    model_config = ConfigDict(strict=True)

    wind_speed_ms: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description=(
                "Mean annual wind speed in metres per second at 10 m height. "
                "Beaufort force 12 ≈ 32.7 m/s; 100 m/s is a physical ceiling."
            ),
        ),
    ]
    wind_direction_deg: Annotated[
        float,
        Field(
            ge=0.0,
            lt=360.0,
            description=(
                "Prevailing wind direction in degrees from true north "
                "(meteorological convention: 0° = wind from north, "
                "90° = wind from east). Exclusive upper bound keeps 0° canonical."
            ),
        ),
    ]
    flood_risk_level: FloodRiskLevel = Field(
        description=(
            "Composite flood risk classification. "
            "EXTREME is a hard constraint — parcel unconditionally excluded."
        )
    )
    air_quality_index: Annotated[
        int,
        Field(
            ge=0,
            le=500,
            description=(
                "Air Quality Index on the US EPA 0-500 scale. "
                "0-50: Good; 51-100: Moderate; 151-200: Unhealthy; "
                "301-500: Hazardous. Higher AQI degrades the efficiency score."
            ),
        ),
    ]
    solar_irradiance_kwh_m2_day: Annotated[
        float,
        Field(
            ge=0.0,
            le=12.0,
            description=(
                "Daily mean global horizontal irradiance in kWh/m²/day. "
                "Theoretical maximum near equator ≈ 12 kWh/m²/day. "
                "Drives solar potential objective."
            ),
        ),
    ]


class InfrastructureConstraints(BaseModel):
    """
    Core utility infrastructure capacity and quality variables.

    Zero sewage capacity and saturated electricity grids are hard constraints.
    Non-zero but low values contribute negatively to the efficiency score.
    """

    model_config = ConfigDict(strict=True)

    sewage_capacity_liters_day: Annotated[
        float,
        Field(
            ge=0.0,
            description=(
                "Available sewage treatment capacity in litres/day at the "
                "connected municipal node. 0 = no connection — hard constraint."
            ),
        ),
    ]
    water_pressure_bar: Annotated[
        float,
        Field(
            ge=0.0,
            le=20.0,
            description=(
                "Municipal water supply pressure at the service connection in bar. "
                "Typical residential: 3-6 bar. "
                "20 bar is the rated maximum for standard HDPE pipes."
            ),
        ),
    ]
    electricity_grid_load_pct: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description=(
                "Current load on the local distribution transformer as % of "
                "nameplate capacity. ≥ 95% triggers hard exclusion (overload risk)."
            ),
        ),
    ]
    telecom_coverage_pct: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description=(
                "LTE/5G signal coverage percentage within the parcel boundary, "
                "based on carrier propagation maps."
            ),
        ),
    ]


class AgentResponse(BaseModel):
    """
    The full payload returned by the AI planner, containing both optimization
    weights and physical generation parameters.
    """

    weights: OptimizationWeights
    target_population: int = Field(gt=0, default=100000)
    target_density: float = Field(ge=0.0, le=1.0, default=0.5)


class HealthSafetyConstraints(BaseModel):
    """
    Emergency services access times and environmental hazard exposure.

    Access times are network-distance-based (routed), not Euclidean.
    High seismic zones are hard constraints per IS:1893 and IBC provisions.
    """

    model_config = ConfigDict(strict=True)

    hospital_access_minutes: Annotated[
        float,
        Field(
            ge=0.0,
            le=180.0,
            description=(
                "Routed travel time to the nearest Level-II+ (secondary-care) "
                "hospital in minutes, via ambient traffic conditions. "
                "WHO guideline target: ≤ 60 minutes."
            ),
        ),
    ]
    fire_station_access_minutes: Annotated[
        float,
        Field(
            ge=0.0,
            le=120.0,
            description=(
                "Routed travel time to the nearest municipal fire station "
                "in minutes. NFPA 1710 target response: ≤ 4 minutes."
            ),
        ),
    ]
    seismic_zone: SeismicZone = Field(
        description=(
            "Seismic hazard classification. "
            "VERY_HIGH is a hard constraint — parcel unconditionally excluded."
        )
    )
    noise_db: Annotated[
        float,
        Field(
            ge=0.0,
            le=140.0,
            description=(
                "Ambient noise level in dB(A) at the parcel boundary, "
                "measured as the 24-hour day-night average (Ldn). "
                "WHO residential guideline: ≤ 53 dB(A) outdoors."
            ),
        ),
    ]


class MobilityMetrics(BaseModel):
    """
    Pedestrian, transit, and road network accessibility scores.

    Walkability and transit scores follow Walk Score® methodology (0-100).
    Higher scores are better; the objective function maps them linearly to [0,1].
    """

    model_config = ConfigDict(strict=True)

    walkability_score: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description=(
                "Composite pedestrian walkability index. "
                "0-24: Car-Dependent; 25-49: Car-Dependent; "
                "50-69: Somewhat Walkable; 70-89: Very Walkable; "
                "90-100: Walker's Paradise."
            ),
        ),
    ]
    transit_score: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description=(
                "Transit accessibility score. "
                "0-24: Minimal Transit; 25-49: Some Transit; "
                "50-69: Excellent Transit; 70-89: Excellent Transit; "
                "90-100: Rider's Paradise."
            ),
        ),
    ]
    road_density_km_km2: Annotated[
        float,
        Field(
            ge=0.0,
            le=50.0,
            description=(
                "Road network density in km of road per km² of area. "
                "Urban centres: 15-30 km/km². Saturates normalisation at 30 km/km²."
            ),
        ),
    ]


class LandZoningAttributes(BaseModel):
    """
    Land registration and municipal zoning attributes.

    Determines development feasibility, regulatory compliance, and
    the theoretical build capacity of a parcel.
    """

    model_config = ConfigDict(strict=True)

    parcel_area_m2: Annotated[
        float,
        Field(
            ge=1.0,
            description="Registered parcel area in square metres (cadastral record).",
        ),
    ]
    max_floor_area_ratio: Annotated[
        float,
        Field(
            ge=0.0,
            le=30.0,
            description=(
                "Maximum permitted Floor Area Ratio (total permissible floor area "
                "÷ site area). 0 = undevelopable. Dense CBDs can reach 10-15+."
            ),
        ),
    ]
    zoning_class: ZoningClass = Field(
        description="Municipal zoning classification governing permissible land uses."
    )
    heritage_protection: bool = Field(
        description=(
            "True if the parcel or an adjacent structure carries statutory "
            "heritage protection. May restrict FAR, demolition, and façade changes."
        )
    )
    green_coverage_pct: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description=(
                "Percentage of parcel area covered by permeable green surface "
                "(grass, trees, parks, green roofs). "
                "Influences urban heat island and stormwater runoff scoring."
            ),
        ),
    ]


# ─────────────────────────────────────────────────────────────────────────────
# § 3 — Parcel Composite Model
# ─────────────────────────────────────────────────────────────────────────────


class UrbanParcel(BaseModel):
    """
    Canonical record for a single geo-referenced urban parcel.

    Composes all five constraint sub-models into a single flat-serialisable
    unit. Each instance corresponds to one row in the DuckDB ``urban_parcels``
    table. The ``geometry`` column (polygon WKB) is managed separately by
    DuckDB Spatial's ``ST_Read`` ingestion path and is not part of this schema.

    Coordinate system: EPSG:4326 (WGS84). Deck.gl projects to Web Mercator
    on the GPU at render time — no server-side reprojection required.
    """

    model_config = ConfigDict(strict=True)

    parcel_id: str = Field(description="Unique parcel identifier (cadastral reference or UUID).")
    longitude: Annotated[
        float,
        Field(
            ge=-180.0,
            le=180.0,
            description="Parcel centroid longitude in EPSG:4326 (WGS84 decimal degrees).",
        ),
    ]
    latitude: Annotated[
        float,
        Field(
            ge=-90.0,
            le=90.0,
            description="Parcel centroid latitude in EPSG:4326 (WGS84 decimal degrees).",
        ),
    ]
    elevation_m: Annotated[
        float,
        Field(
            ge=-500.0,
            le=9000.0,
            description=(
                "Ground elevation above WGS84 ellipsoid in metres. "
                "Mapped to Deck.gl ColumnLayer height for 3D extrusion."
            ),
        ),
    ]

    # Sub-model composition
    environmental: EnvironmentalConstraints
    infrastructure: InfrastructureConstraints
    health_safety: HealthSafetyConstraints
    mobility: MobilityMetrics
    land_zoning: LandZoningAttributes


# ─────────────────────────────────────────────────────────────────────────────
# § 4 — Geographic Scope
# ─────────────────────────────────────────────────────────────────────────────


class BoundingBox(BaseModel):
    """
    Axis-aligned geographic bounding box in EPSG:4326.

    Used as the primary spatial pre-filter before constraint evaluation.
    Supports extension to irregular municipal boundaries via an optional
    GeoJSON multi-polygon file path (``geojson_path``).

    When ``geojson_path`` is set, the engine uses a sub-query::

        ST_Within(ST_Point(lon, lat),
                  (SELECT ST_Union_Agg(geom) FROM ST_Read(geojson_path)))

    This allows district-level precision beyond a simple bounding rectangle.
    """

    model_config = ConfigDict(strict=True)

    min_lon: Annotated[float, Field(ge=-180.0, le=180.0)]
    min_lat: Annotated[float, Field(ge=-90.0, le=90.0)]
    max_lon: Annotated[float, Field(ge=-180.0, le=180.0)]
    max_lat: Annotated[float, Field(ge=-90.0, le=90.0)]
    geojson_path: str | None = Field(
        default=None,
        description=(
            "Optional absolute path to a GeoJSON FeatureCollection of Polygons "
            "or MultiPolygons for irregular municipal boundaries. "
            "Overrides the bbox rectangle when present."
        ),
    )

    @model_validator(mode="after")
    def _validate_bounds(self) -> Self:
        if self.max_lon <= self.min_lon:
            raise ValueError(
                f"max_lon ({self.max_lon}) must be strictly greater than min_lon ({self.min_lon})"
            )
        if self.max_lat <= self.min_lat:
            raise ValueError(
                f"max_lat ({self.max_lat}) must be strictly greater than min_lat ({self.min_lat})"
            )
        return self

    @property
    def as_wkt(self) -> str:
        """WKT POLYGON string for ``ST_GeomFromText`` in DuckDB."""
        lo, la, hi, ha = self.min_lon, self.min_lat, self.max_lon, self.max_lat
        return f"POLYGON(({lo} {la}, {hi} {la}, {hi} {ha}, {lo} {ha}, {lo} {la}))"

    @property
    def area_deg2(self) -> float:
        """Approximate area in square degrees (diagnostic use only)."""
        return (self.max_lon - self.min_lon) * (self.max_lat - self.min_lat)


# ─────────────────────────────────────────────────────────────────────────────
# § 5 — Optimization Weights  (Dynamic Runtime Override)
# ─────────────────────────────────────────────────────────────────────────────


class OptimizationWeights(BaseModel):
    """
    Per-variable scoring weights for the multi-objective efficiency function.

    Constraints
    -----------
    - All weights ``∈ [0.0, 1.0]``.
    - Weights must sum to exactly **1.0** (± 1e-6 floating-point tolerance).
    - ``@model_validator`` enforces the sum constraint at construction time.

    Lifecycle
    ---------
    1. Qwen 3.5 (Phase 1) generates an initial ``OptimizationWeights`` JSON
       payload based on interpreted user intent (e.g. "prioritise green areas").
    2. The validated object is passed to the FastAPI engine endpoint.
    3. Frontend sliders can POST a modified ``OptimizationWeights`` to the
       ``/weights`` endpoint — the engine re-scores without re-running the LLM.

    Note: Variables with hard-constraint semantics (``flood_risk_level``,
    ``seismic_zone``) are intentionally absent — they are enforced via
    SQL ``WHERE`` predicates, not the scoring formula.
    """

    model_config = ConfigDict(strict=True)

    # ── Environmental objectives ──────────────────────────────────────────────
    # Higher AQI → worse; higher solar → better; lower wind → more comfortable
    w_air_quality: Annotated[float, Field(ge=0.0, le=1.0)] = 0.05
    w_solar_irradiance: Annotated[float, Field(ge=0.0, le=1.0)] = 0.05
    w_wind_comfort: Annotated[float, Field(ge=0.0, le=1.0)] = 0.03

    # ── Infrastructure objectives ─────────────────────────────────────────────
    w_sewage_capacity: Annotated[float, Field(ge=0.0, le=1.0)] = 0.07
    w_water_pressure: Annotated[float, Field(ge=0.0, le=1.0)] = 0.05
    w_electricity_availability: Annotated[float, Field(ge=0.0, le=1.0)] = 0.08
    w_telecom_coverage: Annotated[float, Field(ge=0.0, le=1.0)] = 0.05

    # ── Health & safety objectives ────────────────────────────────────────────
    # Both access times are inverted: shorter travel → higher score
    w_hospital_access: Annotated[float, Field(ge=0.0, le=1.0)] = 0.10
    w_fire_station_access: Annotated[float, Field(ge=0.0, le=1.0)] = 0.07
    w_noise_comfort: Annotated[float, Field(ge=0.0, le=1.0)] = 0.05

    # ── Mobility objectives ───────────────────────────────────────────────────
    w_walkability: Annotated[float, Field(ge=0.0, le=1.0)] = 0.12
    w_transit: Annotated[float, Field(ge=0.0, le=1.0)] = 0.10
    w_road_density: Annotated[float, Field(ge=0.0, le=1.0)] = 0.04

    # ── Land & zoning objectives ──────────────────────────────────────────────
    w_green_coverage: Annotated[float, Field(ge=0.0, le=1.0)] = 0.08
    w_floor_area_ratio: Annotated[float, Field(ge=0.0, le=1.0)] = 0.06

    @model_validator(mode="after")
    def _normalize_weights(self) -> Self:
        total = (
            self.w_air_quality
            + self.w_solar_irradiance
            + self.w_wind_comfort
            + self.w_sewage_capacity
            + self.w_water_pressure
            + self.w_electricity_availability
            + self.w_telecom_coverage
            + self.w_hospital_access
            + self.w_fire_station_access
            + self.w_noise_comfort
            + self.w_walkability
            + self.w_transit
            + self.w_road_density
            + self.w_green_coverage
            + self.w_floor_area_ratio
        )
        if total > 0 and abs(total - 1.0) > 1e-6:
            self.w_air_quality /= total
            self.w_solar_irradiance /= total
            self.w_wind_comfort /= total
            self.w_sewage_capacity /= total
            self.w_water_pressure /= total
            self.w_electricity_availability /= total
            self.w_telecom_coverage /= total
            self.w_hospital_access /= total
            self.w_fire_station_access /= total
            self.w_noise_comfort /= total
            self.w_walkability /= total
            self.w_transit /= total
            self.w_road_density /= total
            self.w_green_coverage /= total
            self.w_floor_area_ratio /= total
        elif abs(total) < 1e-9:
            val = 1.0 / 15.0
            self.w_air_quality = val
            self.w_solar_irradiance = val
            self.w_wind_comfort = val
            self.w_sewage_capacity = val
            self.w_water_pressure = val
            self.w_electricity_availability = val
            self.w_telecom_coverage = val
            self.w_hospital_access = val
            self.w_fire_station_access = val
            self.w_noise_comfort = val
            self.w_walkability = val
            self.w_transit = val
            self.w_road_density = val
            self.w_green_coverage = val
            self.w_floor_area_ratio = val
        return self

    def as_dict(self) -> dict[str, float]:
        """Return all weights as a plain dict (for SQL template injection)."""
        return self.model_dump()


# ─────────────────────────────────────────────────────────────────────────────
# § 6 — Hard Constraint Thresholds  (Configurable Safety Rails)
# ─────────────────────────────────────────────────────────────────────────────


class HardConstraintThresholds(BaseModel):
    """
    Configurable upper/lower bounds for hard SQL exclusion predicates.

    Defaults reflect internationally recognised safety standards:
    - ``max_flood_risk = HIGH``  → excludes EXTREME (FEMA Zone AE equivalent)
    - ``max_seismic_zone = HIGH`` → excludes VERY_HIGH (IS:1893 Zone V)
    - ``min_sewage_capacity = 0.1 L/day`` → excludes disconnected parcels
    - ``max_grid_load = 95%`` → excludes overloaded distribution transformers

    Override at runtime to tighten/loosen safety margins for specific regions.
    """

    model_config = ConfigDict(strict=True)

    max_flood_risk: FloodRiskLevel = FloodRiskLevel.HIGH
    max_seismic_zone: SeismicZone = SeismicZone.HIGH
    min_sewage_capacity_liters_day: Annotated[
        float,
        Field(ge=0.0, description="Minimum sewage capacity; parcels at or below are excluded."),
    ] = 0.1
    max_grid_load_pct: Annotated[
        float,
        Field(
            ge=0.0,
            le=100.0,
            description="Maximum grid load percentage; parcels at or above are excluded.",
        ),
    ] = 95.0
    exclude_heritage: bool = Field(
        default=False,
        description=(
            "When True, heritage-protected parcels are excluded from "
            "development candidates (regulatory conservatism mode)."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _coerce_enums(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Coerce integer inputs to IntEnums to support JSON deserialisation in strict mode."""
        if isinstance(data, dict):
            if "max_flood_risk" in data and isinstance(data["max_flood_risk"], int):
                data["max_flood_risk"] = FloodRiskLevel(data["max_flood_risk"])
            if "max_seismic_zone" in data and isinstance(data["max_seismic_zone"], int):
                data["max_seismic_zone"] = SeismicZone(data["max_seismic_zone"])
        return data


# ─────────────────────────────────────────────────────────────────────────────
# § 7 — Region Configuration  (Top-Level Engine Input)
# ─────────────────────────────────────────────────────────────────────────────


class GridDimensions(BaseModel):
    """
    Abstract dimensions for procedural city generation around (0,0).
    """

    width_km: float = Field(gt=0.0, default=9.0)
    height_km: float = Field(gt=0.0, default=4.0)
    resolution_m: float = Field(gt=0.0, default=50.0)
    target_population: int = Field(gt=0, default=100000)
    target_density: float = Field(ge=0.0, le=1.0, default=0.5)
    prompt: str | None = Field(
        default=None,
        description="Natural language design prompt to influence grid layout generation.",
    )


class RegionConfig(BaseModel):
    """
    Top-level payload for initializing an optimization session.
    """

    model_config = ConfigDict(strict=True)

    region_name: str = Field(description="Human-readable region identifier (e.g. 'Andheri West').")
    grid_dimensions: GridDimensions | None = None
    bbox: BoundingBox | None = None
    weights: OptimizationWeights
    constraints: HardConstraintThresholds = Field(default_factory=HardConstraintThresholds)
    top_k_results: Annotated[
        int,
        Field(
            ge=1,
            le=500_000,
            description="Number of top-ranked parcels to include in the output array.",
        ),
    ] = 500
    data_source_path: str | None = Field(
        default=None,
        description=(
            "Absolute path to the GeoJSON or Parquet file containing parcel data. "
            "GeoJSON: use ST_Read (OGR driver). "
            "Parquet: use read_parquet with WKB geometry column."
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# § 8 — Output Models  (Phase 3 / Phase 4 Data Contract)
# ─────────────────────────────────────────────────────────────────────────────


class ScoredParcel(BaseModel):
    """
    Single scored parcel result — used internally before Arrow serialisation.

    Produced by ``optimizer.rank_parcels()`` for Python-level batch scoring.
    For production DuckDB workloads, scoring is done in SQL and this model
    is not used in the hot path.
    """

    model_config = ConfigDict(strict=True)

    parcel_id: str
    longitude: float
    latitude: float
    elevation_m: float
    efficiency_score: Annotated[float, Field(ge=0.0, le=1.0)]
    zoning_class: ZoningClass
    floor_area_ratio: float
    passed_hard_constraints: bool = True


class CoordinateArray(BaseModel):
    """
    3D coordinate output model — the primary data contract between Phase 2
    (GIS Engine), Phase 3 (FastAPI), and Phase 4 (Deck.gl).

    All six arrays are parallel and equal-length. Serialised as Arrow IPC bytes
    by ``exporters.coordinate_array_to_ipc_bytes()`` for zero-copy GPU transfer.

    Deck.gl consumption
    -------------------
    - ``x`` / ``y`` → EPSG:4326 lon/lat projected by Deck.gl WebGPU shader
    - ``z`` → elevation in metres → ``ColumnLayer`` extrusion height
    - ``score`` → [0.0, 1.0] drives color ramp (viridis / custom LUT)
    - ``zoning_class`` → categorical coloring per zone type
    """

    model_config = ConfigDict(strict=True)

    parcel_ids: list[str]
    x: list[float]  # longitude  (EPSG:4326)
    y: list[float]  # latitude   (EPSG:4326)
    z: list[float]  # elevation  (metres above ellipsoid)
    score: list[float]  # efficiency score ∈ [0.0, 1.0]
    zoning_class: list[str]  # ZoningClass.value — categorical
    max_floor_area_ratio: list[float]

    @model_validator(mode="after")
    def validate_lengths(self) -> Self:
        lengths = {
            "parcel_ids": len(self.parcel_ids),
            "x": len(self.x),
            "y": len(self.y),
            "z": len(self.z),
            "score": len(self.score),
            "zoning_class": len(self.zoning_class),
            "max_floor_area_ratio": len(self.max_floor_area_ratio),
        }
        if len(set(lengths.values())) != 1:
            raise ValueError(f"All coordinate arrays must have equal length. Got: {lengths}")
        return self

    @property
    def n_parcels(self) -> int:
        """Number of parcels in this result set."""
        return len(self.x)
