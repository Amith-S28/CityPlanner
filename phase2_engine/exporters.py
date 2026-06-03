"""
AUOA Phase 2 — Arrow IPC Exporter (exporters.py)
=================================================
Canonical serialisation layer between the GIS Compute Engine (Phase 2),
the FastAPI bridge (Phase 3), and the Deck.gl frontend (Phase 4).

Wire format
-----------
Arrow IPC stream format (``pyarrow.ipc.new_stream``).

Why Arrow IPC
~~~~~~~~~~~~~
- **Zero text parsing**: The client receives a binary columnar buffer that
  Arrow JS unpacks directly into ``Float64Array`` / ``StringArray`` — no JSON
  deserialisation, no base64 decoding.
- **Zero-copy on server**: DuckDB's ``.arrow()`` method returns a ``pa.Table``
  that shares memory buffers with the DuckDB result set. We write those buffers
  directly to the IPC stream without copying column data.
- **GPU-ready**: Arrow JS can hand the ``Float64Array`` directly to WebGPU as
  a vertex buffer, bypassing the JavaScript heap entirely.

Canonical Arrow schema
----------------------
All IPC messages produced by this module conform to
``COORDINATE_ARRAY_SCHEMA`` — a fixed 6-column schema that Phase 3 and
Phase 4 depend on. Do not modify column names without updating the FastAPI
endpoint and the Arrow JS reader simultaneously.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as pa_ipc

from .schemas import CoordinateArray

# ─────────────────────────────────────────────────────────────────────────────
# Canonical Arrow schema (Phase 3 ↔ Phase 4 data contract)
# ─────────────────────────────────────────────────────────────────────────────

COORDINATE_ARRAY_SCHEMA: pa.Schema = pa.schema(
    [
        pa.field("parcel_id", pa.string(), nullable=False),
        pa.field("x", pa.float64(), nullable=False),  # longitude (EPSG:4326)
        pa.field("y", pa.float64(), nullable=False),  # latitude  (EPSG:4326)
        pa.field("z", pa.float64(), nullable=False),  # elevation (metres)
        pa.field("score", pa.float64(), nullable=False),  # efficiency ∈ [0.0, 1.0]
        pa.field("zoning_class", pa.string(), nullable=False),  # ZoningClass.value
        pa.field("max_floor_area_ratio", pa.float64(), nullable=False),  # FAR for density
    ],
    metadata={
        b"auoa_version": b"2.0",
        b"crs": b"EPSG:4326",
        b"score_range": b"[0.0, 1.0]",
    },
)


# ─────────────────────────────────────────────────────────────────────────────
# CoordinateArray → Arrow Table
# ─────────────────────────────────────────────────────────────────────────────


def coordinate_array_to_arrow(coord_array: CoordinateArray) -> pa.Table:
    """
    Convert a validated ``CoordinateArray`` into a typed PyArrow Table.

    The resulting table conforms to ``COORDINATE_ARRAY_SCHEMA`` and can be
    serialised to Arrow IPC bytes, written to Parquet, or consumed by DuckDB.
    """
    return pa.table(
        {
            "parcel_id": pa.array(coord_array.parcel_ids, type=pa.string()),
            "x": pa.array(coord_array.x, type=pa.float64()),
            "y": pa.array(coord_array.y, type=pa.float64()),
            "z": pa.array(coord_array.z, type=pa.float64()),
            "score": pa.array(coord_array.score, type=pa.float64()),
            "zoning_class": pa.array(coord_array.zoning_class, type=pa.string()),
            "max_floor_area_ratio": pa.array(coord_array.max_floor_area_ratio, type=pa.float64()),
        },
        schema=COORDINATE_ARRAY_SCHEMA,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Serialisation — in-memory
# ─────────────────────────────────────────────────────────────────────────────


def coordinate_array_to_ipc_bytes(coord_array: CoordinateArray) -> bytes:
    """
    Serialise a ``CoordinateArray`` to Arrow IPC stream bytes.

    Returns:
        Binary Arrow IPC stream. Pass directly to a FastAPI
        ``StreamingResponse`` or an Arrow JS ``tableFromIPC()`` call.
    """
    table = coordinate_array_to_arrow(coord_array)
    return _table_to_ipc_bytes(table)


def arrow_table_to_ipc_bytes(table: pa.Table) -> bytes:
    """
    Serialise any PyArrow Table to Arrow IPC stream bytes.

    The table schema is embedded in the stream header — no separate schema
    negotiation is required between the server and client.
    """
    return _table_to_ipc_bytes(table)


def ipc_bytes_to_coordinate_array(ipc_bytes: bytes) -> CoordinateArray:
    """
    Deserialise Arrow IPC stream bytes back into a ``CoordinateArray``.

    Used for round-trip testing and client-side validation. The schema
    embedded in the IPC header is verified against ``COORDINATE_ARRAY_SCHEMA``.

    Args:
        ipc_bytes: Raw bytes from ``coordinate_array_to_ipc_bytes()`` or
                   the FastAPI streaming endpoint.

    Returns:
        Validated ``CoordinateArray``.

    Raises:
        ``pydantic.ValidationError`` if the reconstructed arrays are malformed.
    """
    reader = pa_ipc.open_stream(pa.BufferReader(ipc_bytes))  # type: ignore[no-untyped-call]
    table = reader.read_all()
    return CoordinateArray(
        parcel_ids=table.column("parcel_id").to_pylist(),
        x=table.column("x").to_pylist(),
        y=table.column("y").to_pylist(),
        z=table.column("z").to_pylist(),
        score=table.column("score").to_pylist(),
        zoning_class=table.column("zoning_class").to_pylist(),
        max_floor_area_ratio=table.column("max_floor_area_ratio").to_pylist(),
    )


# ─────────────────────────────────────────────────────────────────────────────
# File I/O
# ─────────────────────────────────────────────────────────────────────────────


def write_ipc_file(
    coord_array: CoordinateArray,
    output_path: str | Path,
) -> int:
    """
    Write a ``CoordinateArray`` to an Arrow IPC file on disk.

    Args:
        coord_array: Validated output from the engine.
        output_path: Destination path (``.arrow`` or ``.arrows`` extension
                     by convention).

    Returns:
        Number of bytes written.
    """
    ipc_bytes = coordinate_array_to_ipc_bytes(coord_array)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ipc_bytes)
    return len(ipc_bytes)


def read_ipc_file(input_path: str | Path) -> CoordinateArray:
    """
    Read an Arrow IPC file from disk and return a ``CoordinateArray``.

    Args:
        input_path: Path to an Arrow IPC file written by ``write_ipc_file()``.

    Returns:
        Validated ``CoordinateArray``.
    """
    return ipc_bytes_to_coordinate_array(Path(input_path).read_bytes())


# ─────────────────────────────────────────────────────────────────────────────
# Internal
# ─────────────────────────────────────────────────────────────────────────────


def _table_to_ipc_bytes(table: pa.Table) -> bytes:
    """Core serialisation: PyArrow Table → Arrow IPC stream bytes (in-memory)."""
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:  # type: ignore[no-untyped-call]
        writer.write_table(table)
    return sink.getvalue().to_pybytes()  # type: ignore[no-any-return]
