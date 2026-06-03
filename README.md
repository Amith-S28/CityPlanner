# AUOA — Autonomous Urban Optimization Agent

## Phase 2: GIS Compute Engine

Local, procedural DuckDB Spatial engine that ingests environmental, infrastructure,
health, mobility, and land-use data for urban parcels and outputs 3D coordinate
arrays ranked by a configurable multi-objective efficiency score.

### Stack
- **Python 3.12** + **uv** (dependency management)
- **Pydantic V2** (strict data contract)
- **DuckDB** + Spatial extension (in-process GIS compute)
- **PyArrow** (Arrow IPC wire format for zero-copy GPU transfer)

### Quick Start
```bash
uv sync --extra dev
uv run pytest tests/ -v
```

### Architecture
### Phase 1 — AI Planner
A local Gemma 4 model (via LM Studio) translates natural-language city
descriptions into `OptimizationWeights` and population targets.

See `phase2_engine/schemas.py` for the full data contract and
`phase2_engine/engine.py` for the DuckDB Spatial engine.
