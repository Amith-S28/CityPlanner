"""
AUOA Phase 2 — Public API surface for Phase 3 (FastAPI) integration.

Import from here, not from sub-modules directly:

    from phase2_engine import DuckDBSpatialEngine, RegionConfig, ...
"""

from .constraints import (
    ConstraintReport,
    ConstraintViolation,
    HardConstraintEvaluator,
)
from .engine import DuckDBSpatialEngine
from .exporters import (
    COORDINATE_ARRAY_SCHEMA,
    arrow_table_to_ipc_bytes,
    coordinate_array_to_ipc_bytes,
    ipc_bytes_to_coordinate_array,
    read_ipc_file,
    write_ipc_file,
)
from .optimizer import (
    normalize_parcel,
    rank_parcels,
    scored_parcels_to_coordinate_array,
)
from .schemas import (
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
    ScoredParcel,
    SeismicZone,
    UrbanParcel,
    ZoningClass,
)

__all__ = [
    # Exporters
    "COORDINATE_ARRAY_SCHEMA",
    # Schemas
    "BoundingBox",
    # Constraints
    "ConstraintReport",
    "ConstraintViolation",
    "CoordinateArray",
    # Engine
    "DuckDBSpatialEngine",
    "EnvironmentalConstraints",
    "FloodRiskLevel",
    "HardConstraintEvaluator",
    "HardConstraintThresholds",
    "HealthSafetyConstraints",
    "InfrastructureConstraints",
    "LandZoningAttributes",
    "MobilityMetrics",
    "OptimizationWeights",
    "RegionConfig",
    "ScoredParcel",
    "SeismicZone",
    "UrbanParcel",
    "ZoningClass",
    "arrow_table_to_ipc_bytes",
    "coordinate_array_to_ipc_bytes",
    "ipc_bytes_to_coordinate_array",
    # Optimizer
    "normalize_parcel",
    "rank_parcels",
    "read_ipc_file",
    "scored_parcels_to_coordinate_array",
    "write_ipc_file",
]
