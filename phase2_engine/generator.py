"""
AUOA Phase 2 — Procedural City Grid Generator (generator.py)
=============================================================
Generates synthetic urban parcel data as a PyArrow Table for the
abstract / grid-mode optimization pipeline.

This module was extracted from ``phase3_api/router.py`` to separate
procedural geometry generation from HTTP route handling.

Design choices
--------------
- ``random`` is re-seeded per call so the same parameters always produce
  the same geometry (deterministic reproducibility).
- The prompt string is hashed and mixed into the seed so that semantically
  different prompts produce visually different cities even when numeric
  parameters are identical.
- Coordinate system: EPSG:4326 (WGS84).
"""

from __future__ import annotations

import hashlib
import math
import random
import struct
from typing import Any, Final

import pyarrow as pa

# ─────────────────────────────────────────────────────────────────────────────
# WKB helper
# ─────────────────────────────────────────────────────────────────────────────


def make_point_wkb(lon: float, lat: float) -> bytes:
    """
    Encode a 2-D Point as standard WKB (Well-Known Binary).

    Format: little-endian byte order, geometry type 1 (Point), then X/Y.
    """
    return struct.pack("<BIdd", 1, 1, lon, lat)


# ─────────────────────────────────────────────────────────────────────────────
# Prompt parsing
# ─────────────────────────────────────────────────────────────────────────────

_DOWNTOWN_KEYWORDS: Final[dict[str, tuple[str, ...]]] = {
    "polycentric": ("scattered", "polycentric", "multiple", "decentralized"),
    "edge_clusters": ("separate", "seperate", "edge", "corner"),
    "linear_corridor": ("linear", "follow", "along"),
}

_HIGHWAY_KEYWORDS: Final[dict[str, tuple[str, ...]]] = {
    "outer_ring": ("outer", "outside", "ring", "border"),
    "curved_wave": ("curved", "curve", "wave", "sine"),
    "diagonal_cross": ("diagonal", "cross", "x"),
    "middle_vertical": ("vertical", "north-south"),
    "middle_horizontal": ("horizontal", "east-west"),
}


def _extract_style(prompt_lower: str, keyword_map: dict[str, tuple[str, ...]]) -> str | None:
    """
    Scan *prompt_lower* for the first matching keyword group.

    Returns the group key (e.g. 'polycentric') or ``None`` if no match.
    """
    for style, keywords in keyword_map.items():
        if any(kw in prompt_lower for kw in keywords):
            return style
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Core generator
# ─────────────────────────────────────────────────────────────────────────────


def generate_grid_table(
    width_km: float = 9.0,
    height_km: float = 4.0,
    res_m: float = 50.0,
    target_population: int = 100_000,
    target_density: float = 0.5,
    w_green_coverage: float = 0.08,
    prompt: str = "",
    center_lon: float = -74.0060,
    center_lat: float = 40.7128,
) -> pa.Table:
    """
    Procedurally generate a grid of synthetic urban parcels.

    Parameters
    ----------
    width_km, height_km:
        Grid extents in kilometres.
    res_m:
        Cell resolution in metres.
    target_population:
        Desired total population (influences FAR distribution).
    target_density:
        Density factor 0.0-1.0 (influences downtown spread).
    w_green_coverage:
        Green-space weight (triggers central park when > 0.12).
    prompt:
        Natural-language layout hint (e.g. "polycentric with outer ring highway").
    center_lon, center_lat:
        Grid centroid in WGS84 decimal degrees. Defaults to Manhattan so
        existing tests and demos keep the same visual output.

    Returns
    -------
    pa.Table with the full ``urban_parcels`` column schema.
    """
    cols = int(width_km * 1000 / res_m)
    rows = int(height_km * 1000 / res_m)

    lat_step = (res_m / 1000.0) / 111.32
    lon_step = (res_m / 1000.0) / (111.32 * math.cos(math.radians(center_lat)))

    start_lon = center_lon - (cols / 2) * lon_step
    start_lat = center_lat - (rows / 2) * lat_step
    max_dist = ((cols / 2 * lon_step) ** 2 + (rows / 2 * lat_step) ** 2) ** 0.5

    # ── Deterministic seeding ────────────────────────────────────────────────
    # Mix numeric params *and* a hash of the prompt so different text produces
    # different cities even when population / density are identical.
    prompt_hash = int(hashlib.sha256(prompt.encode()).hexdigest()[:8], 16)
    seed = (
        target_population
        + int(target_density * 10_000)
        + int(w_green_coverage * 10_000)
        + prompt_hash
    )
    random.seed(seed)

    prompt_lower = prompt.lower()

    # ── Layout decisions ───────────────────────────────────────────────────
    has_central_park = w_green_coverage > 0.12 or "park" in prompt_lower or "green" in prompt_lower

    downtown_style = _extract_style(prompt_lower, _DOWNTOWN_KEYWORDS)
    if downtown_style is None:
        downtown_style = random.choice(
            ["monocentric", "polycentric", "edge_clusters", "linear_corridor"]
        )

    highway_style = _extract_style(prompt_lower, _HIGHWAY_KEYWORDS)
    if highway_style is None:
        if downtown_style == "edge_clusters":
            highway_style = "outer_ring"
        elif has_central_park:
            highway_style = random.choice(
                ["outer_ring", "top_edge", "bottom_edge", "left_edge", "right_edge", "curved_wave"]
            )
        else:
            highway_style = random.choice(
                [
                    "middle_horizontal",
                    "middle_vertical",
                    "outer_ring",
                    "top_edge",
                    "bottom_edge",
                    "left_edge",
                    "right_edge",
                    "curved_wave",
                    "diagonal_cross",
                ]
            )

    # ── Pre-computed bounds ─────────────────────────────────────────────────
    park_min_r = int(rows * 0.3)
    park_max_r = int(rows * 0.65)
    park_min_c = int(cols * 0.3)
    park_max_c = int(cols * 0.65)

    # ── Downtown centers ─────────────────────────────────────────────────────
    centers: list[tuple[float, float, float]] = []

    if downtown_style == "monocentric":
        centers.append((center_lon, center_lat, (0.05 + 0.3 * target_density) * max_dist))

    elif downtown_style == "polycentric":
        for _ in range(random.randint(3, 5)):
            cr = random.randint(int(rows * 0.15), int(rows * 0.85))
            cc = random.randint(int(cols * 0.15), int(cols * 0.85))
            clon = start_lon + cc * lon_step
            clat = start_lat + cr * lat_step
            centers.append((clon, clat, (0.04 + 0.1 * target_density) * max_dist))

    elif downtown_style == "edge_clusters":
        corner_offsets = [
            (0.15, 0.85),  # top-left
            (0.85, 0.85),  # top-right
            (0.15, 0.15),  # bottom-left
            (0.85, 0.15),  # bottom-right
        ]
        selected = random.sample(corner_offsets, random.randint(2, 4))
        for cx, cy in selected:
            clon = start_lon + cols * cx * lon_step
            clat = start_lat + rows * cy * lat_step
            centers.append((clon, clat, (0.08 + 0.12 * target_density) * max_dist))

    # linear_corridor: handled per-cell via highway geometry

    # ── Pass 1: Cell generation ────────────────────────────────────────────
    cells: list[list[dict[str, Any]]] = [[{} for _ in range(cols)] for _ in range(rows)]

    for r in range(rows):
        lat = start_lat + r * lat_step
        for c in range(cols):
            lon = start_lon + c * lon_step
            is_mega = False
            is_road = False
            zone = "green_space"
            far = 0.0

            is_in_park = False
            if has_central_park:
                is_in_park = park_min_r <= r <= park_max_r and park_min_c <= c <= park_max_c

            if is_in_park:
                # Transversal connector road through park centre
                if r == (park_min_r + park_max_r) // 2:
                    zone = "road_connector"
                    far = 0.0
                    is_road = True
                else:
                    zone = "green_space"
                    far = 0.5
                    is_mega = True
            else:
                # Highway detection
                is_highway = False
                if highway_style == "middle_horizontal":
                    is_highway = abs(r - rows // 2) <= 1
                elif highway_style == "middle_vertical":
                    is_highway = abs(c - cols // 2) <= 1
                elif highway_style == "outer_ring":
                    is_highway = r <= 1 or r >= rows - 2 or c <= 1 or c >= cols - 2
                elif highway_style == "top_edge":
                    is_highway = r <= 1
                elif highway_style == "bottom_edge":
                    is_highway = r >= rows - 2
                elif highway_style == "left_edge":
                    is_highway = c <= 1
                elif highway_style == "right_edge":
                    is_highway = c >= cols - 2
                elif highway_style == "curved_wave":
                    wave_r = int(rows // 2 + math.sin(c / 12.0) * (rows * 0.25))
                    is_highway = abs(r - wave_r) <= 1
                elif highway_style == "diagonal_cross":
                    diag1 = abs((r / rows) - (c / cols)) <= 0.02
                    diag2 = abs((r / rows) + (c / cols) - 1.0) <= 0.02
                    is_highway = diag1 or diag2

                if is_highway:
                    zone = "road_highway"
                    far = 0.0
                    is_road = True
                elif r % 30 == 0 or c % 30 == 0:
                    zone = "road_arterial"
                    far = 0.0
                    is_road = True
                elif (r % 15 == 0 or c % 15 == 0) and (c % 50 < 30):
                    zone = "road_connector"
                    far = 0.0
                    is_road = True
                elif ((r + c) % 20 == 0 or (r - c) % 20 == 0) and (c % 50 >= 30):
                    zone = "road_connector"
                    far = 0.0
                    is_road = True
                elif (r % 6 == 0 or c % 6 == 0) and (c % 40 < 24):
                    zone = "road_veinal"
                    far = 0.0
                    is_road = True
                elif ((r + c) % 10 == 0 or (r - c) % 10 == 0) and (c % 40 >= 24):
                    zone = "road_veinal"
                    far = 0.0
                    is_road = True

                # Roundabouts at major intersections
                if is_road and (
                    (r % 30 in (0, 1, 29) or abs(r - rows // 2) <= 2)
                    and (c % 30 in (0, 1, 29) or abs(c - cols // 2) <= 2)
                ):
                    zone = "roundabout"
                    far = 0.0

                if not is_road:
                    is_downtown = False
                    if downtown_style == "linear_corridor":
                        if highway_style == "middle_horizontal":
                            is_downtown = abs(r - rows // 2) <= 4
                        elif highway_style == "middle_vertical":
                            is_downtown = abs(c - cols // 2) <= 4
                        elif highway_style == "outer_ring":
                            is_downtown = r <= 4 or r >= rows - 5 or c <= 4 or c >= cols - 5
                        elif highway_style == "top_edge":
                            is_downtown = r <= 4
                        elif highway_style == "bottom_edge":
                            is_downtown = r >= rows - 5
                        elif highway_style == "left_edge":
                            is_downtown = c <= 4
                        elif highway_style == "right_edge":
                            is_downtown = c >= cols - 5
                    else:
                        for clon, clat, rad in centers:
                            dist = ((lon - clon) ** 2 + (lat - clat) ** 2) ** 0.5
                            if dist < rad:
                                is_downtown = True
                                break

                    base_far_multiplier = 0.2 + (1.8 * target_density)

                    if not is_downtown:
                        # Megastructures at fixed relative positions
                        if (
                            int(rows * 0.2) <= r <= int(rows * 0.2) + 5
                            and int(cols * 0.2) <= c <= int(cols * 0.2) + 5
                        ):
                            zone = "zoo"
                            far = 0.5
                            is_mega = True
                        elif (
                            int(rows * 0.8) - 5 <= r <= int(rows * 0.8)
                            and int(cols * 0.2) <= c <= int(cols * 0.2) + 5
                        ):
                            zone = "water_park"
                            far = 0.5
                            is_mega = True
                        elif (
                            int(rows * 0.5) - 3 <= r <= int(rows * 0.5) + 3
                            and int(cols * 0.7) - 3 <= c <= int(cols * 0.7) + 3
                        ):
                            zone = "mall"
                            far = 1.5
                            is_mega = True
                        elif (
                            int(rows * 0.5) - 3 <= r <= int(rows * 0.5) + 3
                            and int(cols * 0.7) + 4 <= c <= int(cols * 0.7) + 8
                        ):
                            zone = "parking"
                            far = 0.1
                            is_mega = True

                    if not is_mega:
                        if is_downtown:
                            zone = random.choices(
                                ["commercial", "institutional"], weights=[0.8, 0.2]
                            )[0]
                            far = random.uniform(
                                8.0 * base_far_multiplier, 15.0 * base_far_multiplier
                            )
                        else:
                            if downtown_style == "linear_corridor":
                                eff_dist = 0.5
                            else:
                                min_dist = (
                                    min(
                                        ((lon - clon) ** 2 + (lat - clat) ** 2) ** 0.5
                                        for clon, clat, _ in centers
                                    )
                                    if centers
                                    else max_dist
                                )
                                eff_dist = min(min_dist / max_dist, 1.0)

                            if eff_dist < 0.25:
                                zone = random.choices(
                                    ["commercial", "mixed_use", "residential", "school"],
                                    weights=[0.1, 0.35, 0.5, 0.05],
                                )[0]
                                far = random.uniform(
                                    3.0 * base_far_multiplier, 7.9 * base_far_multiplier
                                )
                            else:
                                zone = random.choices(
                                    ["residential", "green_space", "school"],
                                    weights=[0.75, 0.2, 0.05],
                                )[0]
                                far = random.uniform(
                                    0.5 * base_far_multiplier, 2.9 * base_far_multiplier
                                )

            cells[r][c] = {
                "lon": lon,
                "lat": lat,
                "zone": zone,
                "far": far,
                "wind_speed_ms": random.uniform(0, 15),
                "wind_direction_deg": random.uniform(0, 359),
                "flood_risk_level": random.randint(0, 3),
                "air_quality_index": random.randint(10, 300),
                "solar_irradiance_kwh_m2_day": random.uniform(2, 8),
                "sewage_capacity_liters_day": random.uniform(100, 10000),
                "water_pressure_bar": random.uniform(1, 10),
                "electricity_grid_load_pct": random.uniform(10, 110),
                "telecom_coverage_pct": random.uniform(0, 100),
                "hospital_access_minutes": random.uniform(1, 120),
                "fire_station_access_minutes": random.uniform(1, 60),
                "seismic_zone": random.randint(1, 4),
                "noise_db": random.uniform(30, 90),
                "walkability_score": random.uniform(0, 100),
                "transit_score": random.uniform(0, 100),
                "road_density_km_km2": random.uniform(1, 30),
                "green_coverage_pct": random.uniform(0, 100),
            }

    # ── Pass 2: Merge adjacent rectangles of identical zoning ────────────────
    visited = [[False for _ in range(cols)] for _ in range(rows)]
    layout = [
        [
            {
                "is_anchor": False,
                "is_merged": False,
                "w": 1,
                "h": 1,
                "lon": cells[r][c]["lon"],
                "lat": cells[r][c]["lat"],
                "far": cells[r][c]["far"],
            }
            for c in range(cols)
        ]
        for r in range(rows)
    ]

    for r in range(rows):
        for c in range(cols):
            if visited[r][c]:
                continue

            z = cells[r][c]["zone"]
            if z not in (
                "mall",
                "zoo",
                "water_park",
                "parking",
                "green_space",
                "commercial",
                "mixed_use",
            ):
                visited[r][c] = True
                continue

            if z in ("commercial", "mixed_use"):
                # Try 3x3, then 2x2, then 1x1
                can_3x3 = True
                for dh in range(3):
                    for dw in range(3):
                        nr, nc = r + dh, c + dw
                        if (
                            nr >= rows
                            or nc >= cols
                            or visited[nr][nc]
                            or cells[nr][nc]["zone"] != z
                        ):
                            can_3x3 = False
                            break
                    if not can_3x3:
                        break

                if can_3x3:
                    W, H = 3, 3
                else:
                    can_2x2 = True
                    for dh in range(2):
                        for dw in range(2):
                            nr, nc = r + dh, c + dw
                            if (
                                nr >= rows
                                or nc >= cols
                                or visited[nr][nc]
                                or cells[nr][nc]["zone"] != z
                            ):
                                can_2x2 = False
                                break
                        if not can_2x2:
                            break
                    W, H = (2, 2) if can_2x2 else (1, 1)
            else:
                # Merge as large a rectangle as possible
                W = 0
                while c + W < cols and not visited[r][c + W] and cells[r][c + W]["zone"] == z:
                    W += 1
                H = 0
                while r + H < rows:
                    all_match = all(
                        not visited[r + H][c + dw] and cells[r + H][c + dw]["zone"] == z
                        for dw in range(W)
                    )
                    if not all_match:
                        break
                    H += 1

            if W > 1 or H > 1:
                block_center_lon = start_lon + (c + (W - 1) / 2) * lon_step
                block_center_lat = start_lat + (r + (H - 1) / 2) * lat_step
                avg_far = sum(
                    cells[r + dh][c + dw]["far"] for dh in range(H) for dw in range(W)
                ) / (W * H)

                layout[r][c].update(
                    is_anchor=True,
                    w=W,
                    h=H,
                    lon=block_center_lon,
                    lat=block_center_lat,
                    far=avg_far,
                )
                for dh in range(H):
                    for dw in range(W):
                        nr, nc = r + dh, c + dw
                        visited[nr][nc] = True
                        if dh > 0 or dw > 0:
                            layout[nr][nc]["is_merged"] = True
                            layout[nr][nc]["far"] = 0.0
            else:
                visited[r][c] = True

    # ── Pass 3: Build PyArrow columns ────────────────────────────────────────
    data: dict[str, list[Any]] = {
        "parcel_id": [],
        "longitude": [],
        "latitude": [],
        "elevation_m": [],
        "geometry": [],
        "wind_speed_ms": [],
        "wind_direction_deg": [],
        "flood_risk_level": [],
        "air_quality_index": [],
        "solar_irradiance_kwh_m2_day": [],
        "sewage_capacity_liters_day": [],
        "water_pressure_bar": [],
        "electricity_grid_load_pct": [],
        "telecom_coverage_pct": [],
        "hospital_access_minutes": [],
        "fire_station_access_minutes": [],
        "seismic_zone": [],
        "noise_db": [],
        "walkability_score": [],
        "transit_score": [],
        "road_density_km_km2": [],
        "parcel_area_m2": [],
        "max_floor_area_ratio": [],
        "zoning_class": [],
        "heritage_protection": [],
        "green_coverage_pct": [],
    }

    for r in range(rows):
        for c in range(cols):
            cell = cells[r][c]
            lay = layout[r][c]

            if lay["is_anchor"]:
                pid = f"G-{r}-{c}-w{lay['w']}-h{lay['h']}"
            elif lay["is_merged"]:
                pid = f"G-{r}-{c}-merged"
            else:
                pid = f"G-{r}-{c}"

            data["parcel_id"].append(pid)
            data["longitude"].append(lay["lon"])
            data["latitude"].append(lay["lat"])
            data["elevation_m"].append(10.0)
            data["geometry"].append(make_point_wkb(lay["lon"], lay["lat"]))
            data["wind_speed_ms"].append(cell["wind_speed_ms"])
            data["wind_direction_deg"].append(cell["wind_direction_deg"])
            data["flood_risk_level"].append(cell["flood_risk_level"])
            data["air_quality_index"].append(cell["air_quality_index"])
            data["solar_irradiance_kwh_m2_day"].append(cell["solar_irradiance_kwh_m2_day"])
            data["sewage_capacity_liters_day"].append(cell["sewage_capacity_liters_day"])
            data["water_pressure_bar"].append(cell["water_pressure_bar"])
            data["electricity_grid_load_pct"].append(cell["electricity_grid_load_pct"])
            data["telecom_coverage_pct"].append(cell["telecom_coverage_pct"])
            data["hospital_access_minutes"].append(cell["hospital_access_minutes"])
            data["fire_station_access_minutes"].append(cell["fire_station_access_minutes"])
            data["seismic_zone"].append(cell["seismic_zone"])
            data["noise_db"].append(cell["noise_db"])
            data["walkability_score"].append(cell["walkability_score"])
            data["transit_score"].append(cell["transit_score"])
            data["road_density_km_km2"].append(cell["road_density_km_km2"])
            data["parcel_area_m2"].append(res_m * res_m * lay["w"] * lay["h"])
            data["max_floor_area_ratio"].append(lay["far"])
            data["zoning_class"].append(cell["zone"])
            data["heritage_protection"].append(False)
            data["green_coverage_pct"].append(cell["green_coverage_pct"])

    return pa.Table.from_pydict(data)
