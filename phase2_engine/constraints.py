"""
AUOA Phase 2 — Hard Constraint Evaluator (constraints.py)
==========================================================
Provides a Python-level pre-validator for ``UrbanParcel`` hard constraints.

Role in the pipeline
--------------------
The **primary enforcement** of hard constraints is via SQL ``WHERE`` predicates
in ``engine.py::_build_scoring_sql()``. This module serves as:

1. **Pre-ingestion validator**: Validate a small batch of parcels before
   committing them to DuckDB. Produces human-readable violation reports for
   debugging and LLM agent introspection.

2. **Unit test oracle**: Tests can generate parcels with known violations
   and verify the evaluator correctly identifies them.

3. **LLM feedback loop**: The ``ConstraintReport`` can be serialised to JSON
   and returned to the Qwen agent to inform constraint weight adjustments.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from .schemas import (
    HardConstraintThresholds,
    UrbanParcel,
)

# ─────────────────────────────────────────────────────────────────────────────
# Report types
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ConstraintViolation:
    """Immutable record describing a single hard constraint violation."""

    parcel_id: str
    """Parcel that violated the constraint."""

    field: str
    """Name of the constraint field that was violated."""

    reason: str
    """Human-readable explanation of the violation (LLM-digestible)."""


@dataclass
class ConstraintReport:
    """
    Summary report produced by ``HardConstraintEvaluator.evaluate()``.

    Serialise via ``dataclasses.asdict()`` for JSON transport to the LLM agent.
    """

    total_evaluated: int
    total_passed: int
    total_failed: int
    violations: list[ConstraintViolation] = field(default_factory=list)

    @property
    def pass_rate(self) -> float:
        """Fraction of parcels that passed all hard constraints [0.0, 1.0]."""
        if self.total_evaluated == 0:
            return 0.0
        return self.total_passed / self.total_evaluated

    @property
    def is_clean(self) -> bool:
        """True if all evaluated parcels passed (no violations)."""
        return self.total_failed == 0


# ─────────────────────────────────────────────────────────────────────────────
# Evaluator
# ─────────────────────────────────────────────────────────────────────────────


class HardConstraintEvaluator:
    """
    Validates ``UrbanParcel`` objects against ``HardConstraintThresholds``.

    Designed for pre-ingestion validation of small batches. For the production
    bulk-scoring path, hard constraints are enforced in SQL.

    Example::

        thresholds = HardConstraintThresholds(exclude_heritage=True)
        evaluator = HardConstraintEvaluator(thresholds)
        report = evaluator.evaluate(parcels)
        if not report.is_clean:
            logger.warning("Rejected %d parcels", report.total_failed)
    """

    def __init__(self, thresholds: HardConstraintThresholds | None = None) -> None:
        self.thresholds = thresholds or HardConstraintThresholds()

    # ──────────────────────────────────────────────────────────────────────────

    def evaluate(self, parcels: Sequence[UrbanParcel]) -> ConstraintReport:
        """
        Evaluate all parcels and return a ``ConstraintReport``.

        A parcel is counted as *failed* if it triggers **any** hard constraint.
        Individual violations are listed in ``report.violations`` for debugging.

        Args:
            parcels: Sequence of ``UrbanParcel`` objects to evaluate.

        Returns:
            ``ConstraintReport`` with per-parcel violation details.
        """
        violations: list[ConstraintViolation] = []
        passed = 0

        for parcel in parcels:
            parcel_violations = self._check_parcel(parcel)
            if parcel_violations:
                violations.extend(parcel_violations)
            else:
                passed += 1

        failed = len(parcels) - passed
        return ConstraintReport(
            total_evaluated=len(parcels),
            total_passed=passed,
            total_failed=failed,
            violations=violations,
        )

    def passes(self, parcel: UrbanParcel) -> bool:
        """Return True if a single parcel satisfies all hard constraints."""
        return len(self._check_parcel(parcel)) == 0

    # ──────────────────────────────────────────────────────────────────────────

    def _check_parcel(self, parcel: UrbanParcel) -> list[ConstraintViolation]:
        """Run all constraint checks for one parcel; collect all violations."""
        viols: list[ConstraintViolation] = []
        pid = parcel.parcel_id
        t = self.thresholds

        env = parcel.environmental
        infra = parcel.infrastructure
        hs = parcel.health_safety
        lz = parcel.land_zoning

        # ── Flood risk ───────────────────────────────────────────────────────
        if env.flood_risk_level > t.max_flood_risk:
            viols.append(
                ConstraintViolation(
                    parcel_id=pid,
                    field="flood_risk_level",
                    reason=(
                        f"flood_risk_level={env.flood_risk_level.name} "
                        f"exceeds maximum permitted={t.max_flood_risk.name}. "
                        f"Parcel is unconditionally excluded."
                    ),
                )
            )

        # ── Seismic zone ─────────────────────────────────────────────────────
        if hs.seismic_zone > t.max_seismic_zone:
            viols.append(
                ConstraintViolation(
                    parcel_id=pid,
                    field="seismic_zone",
                    reason=(
                        f"seismic_zone={hs.seismic_zone.name} "
                        f"exceeds maximum permitted={t.max_seismic_zone.name}. "
                        f"Structural risk too high for development."
                    ),
                )
            )

        # ── Sewage connectivity ──────────────────────────────────────────────
        if infra.sewage_capacity_liters_day <= t.min_sewage_capacity_liters_day:
            viols.append(
                ConstraintViolation(
                    parcel_id=pid,
                    field="sewage_capacity_liters_day",
                    reason=(
                        f"sewage_capacity={infra.sewage_capacity_liters_day:.2f} L/day "
                        f"is at or below minimum={t.min_sewage_capacity_liters_day} L/day. "
                        f"Parcel has no municipal sewage connection."
                    ),
                )
            )

        # ── Electricity grid saturation ───────────────────────────────────────
        if infra.electricity_grid_load_pct >= t.max_grid_load_pct:
            viols.append(
                ConstraintViolation(
                    parcel_id=pid,
                    field="electricity_grid_load_pct",
                    reason=(
                        f"electricity_grid_load={infra.electricity_grid_load_pct:.1f}% "
                        f"meets or exceeds threshold={t.max_grid_load_pct}%. "
                        f"Distribution transformer is saturated — new connections disallowed."
                    ),
                )
            )

        # ── Heritage protection (optional) ────────────────────────────────────
        if t.exclude_heritage and lz.heritage_protection:
            viols.append(
                ConstraintViolation(
                    parcel_id=pid,
                    field="heritage_protection",
                    reason=(
                        "Parcel has statutory heritage protection status and "
                        "exclude_heritage=True is set in HardConstraintThresholds. "
                        "Regulatory conservatism mode excludes this parcel."
                    ),
                )
            )

        return viols
