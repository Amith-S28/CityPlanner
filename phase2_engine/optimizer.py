"""
AUOA Phase 2 — Python Batch Optimizer (optimizer.py)
=====================================================
Pure-Python weighted scoring for small parcel batches (< 10K).

Role in the pipeline
--------------------
For **production workloads**, scoring is performed in DuckDB SQL via
``engine.py::DuckDBSpatialEngine.run()`` — which pushes the entire
computation to the database engine and returns Arrow IPC bytes with zero
Python-level looping.

This module serves a different purpose:

1. **LLM agent weight tuning preview**: Qwen 3.5 can call ``rank_parcels()``
   on a small sample to preview how a proposed ``OptimizationWeights`` object
   changes rankings before committing to a full DuckDB run.

2. **Unit test oracle**: Tests assert that Python-level scores match SQL scores
   for the same inputs, verifying the two implementations are consistent.

3. **Rapid prototyping**: Useful during Phase 1 agent development before
   the DuckDB engine is available.

The normalisation formulas in ``normalize_parcel()`` **must** remain
bit-for-bit identical to the SQL expressions in
``engine.py::_build_scoring_sql()``. Any divergence is a bug.
"""

from __future__ import annotations

from collections.abc import Sequence

from .schemas import (
    CoordinateArray,
    OptimizationWeights,
    ScoredParcel,
    UrbanParcel,
)

# ─────────────────────────────────────────────────────────────────────────────
# Normalisation helpers  (must mirror SQL expressions in engine.py exactly)
# ─────────────────────────────────────────────────────────────────────────────


def _cap(value: float, max_val: float) -> float:
    """Normalise and cap to [0.0, 1.0]. Equivalent to ``LEAST(x/max, 1.0)``."""
    return min(value / max_val, 1.0)


def _inv(value: float, max_val: float) -> float:
    """Invert-normalise to [0.0, 1.0]. Lower raw values → higher score."""
    return 1.0 - min(value / max_val, 1.0)


# ─────────────────────────────────────────────────────────────────────────────
# Core scoring function
# ─────────────────────────────────────────────────────────────────────────────


def normalize_parcel(parcel: UrbanParcel, weights: OptimizationWeights) -> float:
    """
    Compute a weighted efficiency score ∈ [0.0, 1.0] for a single parcel.

    This function mirrors the SQL scoring expression in
    ``engine.py::_build_scoring_sql()`` exactly. Any change to normalisation
    ranges or inversion logic must be applied identically to both.

    Returns:
        Efficiency score clamped to [0.0, 1.0].
    """
    e = parcel.environmental
    i = parcel.infrastructure
    h = parcel.health_safety
    m = parcel.mobility
    lz = parcel.land_zoning
    w = weights

    raw = (
        # Environmental
        w.w_air_quality * _inv(e.air_quality_index, 500.0)
        + w.w_solar_irradiance * _cap(e.solar_irradiance_kwh_m2_day, 12.0)
        + w.w_wind_comfort * _inv(e.wind_speed_ms, 30.0)
        # Infrastructure
        + w.w_sewage_capacity * _cap(i.sewage_capacity_liters_day, 1_000_000.0)
        + w.w_water_pressure * _cap(i.water_pressure_bar, 10.0)
        + w.w_electricity_availability * _inv(i.electricity_grid_load_pct, 100.0)
        + w.w_telecom_coverage * _cap(i.telecom_coverage_pct, 100.0)
        # Health & safety
        + w.w_hospital_access * _inv(h.hospital_access_minutes, 180.0)
        + w.w_fire_station_access * _inv(h.fire_station_access_minutes, 120.0)
        + w.w_noise_comfort * _inv(h.noise_db, 140.0)
        # Mobility
        + w.w_walkability * _cap(m.walkability_score, 100.0)
        + w.w_transit * _cap(m.transit_score, 100.0)
        + w.w_road_density * _cap(m.road_density_km_km2, 30.0)
        # Land & zoning
        + w.w_green_coverage * _cap(lz.green_coverage_pct, 100.0)
        + w.w_floor_area_ratio * _cap(lz.max_floor_area_ratio, 10.0)
    )

    # Safety clamp — handles floating-point rounding at weight sum boundaries
    return max(0.0, min(raw, 1.0))


# ─────────────────────────────────────────────────────────────────────────────
# Batch ranking
# ─────────────────────────────────────────────────────────────────────────────


def rank_parcels(
    parcels: Sequence[UrbanParcel],
    weights: OptimizationWeights,
    top_k: int = 500,
) -> list[ScoredParcel]:
    """
    Score and rank parcels by efficiency score, returning the top-K results.

    Hard constraints are **not** applied here — this function scores all
    provided parcels regardless of flood risk / seismic zone / utility status.
    Use ``HardConstraintEvaluator.evaluate()`` to pre-filter before calling
    this function, or rely on the SQL ``WHERE`` clause in production.

    Args:
        parcels: Sequence of ``UrbanParcel`` objects to score.
        weights: Validated ``OptimizationWeights`` (sum must equal 1.0).
        top_k: Maximum number of results to return (sorted descending).

    Returns:
        List of ``ScoredParcel`` objects, sorted by ``efficiency_score`` DESC.
    """
    scored: list[ScoredParcel] = []

    for parcel in parcels:
        score = normalize_parcel(parcel, weights)
        scored.append(
            ScoredParcel(
                parcel_id=parcel.parcel_id,
                longitude=parcel.longitude,
                latitude=parcel.latitude,
                elevation_m=parcel.elevation_m,
                efficiency_score=score,
                zoning_class=parcel.land_zoning.zoning_class,
                floor_area_ratio=parcel.land_zoning.max_floor_area_ratio,
            )
        )

    scored.sort(key=lambda p: p.efficiency_score, reverse=True)
    return scored[:top_k]


def scored_parcels_to_coordinate_array(
    parcels: list[ScoredParcel],
) -> CoordinateArray:
    """
    Convert a ranked list of ``ScoredParcel`` objects to a ``CoordinateArray``.

    The output is the same schema consumed by ``exporters.py`` for Arrow IPC
    serialisation and by Deck.gl for GPU rendering.
    """
    return CoordinateArray(
        parcel_ids=[p.parcel_id for p in parcels],
        x=[p.longitude for p in parcels],
        y=[p.latitude for p in parcels],
        z=[p.elevation_m for p in parcels],
        score=[p.efficiency_score for p in parcels],
        zoning_class=[p.zoning_class.value for p in parcels],
        max_floor_area_ratio=[p.floor_area_ratio for p in parcels],
    )
