#!/usr/bin/env python3
"""Compare a simulated STL against a target STL for Snail Agent CNC verification.

PASS requires boolean overcut and undercut volumes. When trimesh and manifold3d
are unavailable, the script reports sampled distance statistics as evidence only
and returns UNKNOWN (exit code 3).

Exit codes:
  0  PASS
  1  FAIL
  2  input error
  3  UNKNOWN (boolean engine unavailable, evidence insufficient)
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any

TOOL = "compare_geometry.py"
VERSION = "0.2.0"
SCHEMA_NAME = "snail.geometry_compare.v1"
MAX_SAMPLES = 300
MAX_TRIANGLES_FOR_DISTANCE = 1200


def parse_binary_stl(path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    data = path.read_bytes()
    if len(data) < 84:
        raise ValueError("file too small to be a binary STL")
    count = struct.unpack("<I", data[80:84])[0]
    expected = 84 + 50 * count
    if expected != len(data):
        raise ValueError(f"binary STL size mismatch: header says {count} triangles")
    triangles: list[tuple[tuple[float, float, float], ...]] = []
    offset = 84
    for _ in range(count):
        values = struct.unpack("<12fH", data[offset : offset + 50])
        v0 = (values[3], values[4], values[5])
        v1 = (values[6], values[7], values[8])
        v2 = (values[9], values[10], values[11])
        triangles.append((v0, v1, v2))
        offset += 50
    return triangles


def parse_ascii_stl(path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    triangles: list[tuple[tuple[float, float, float], ...]] = []
    current: list[tuple[float, float, float]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped.lower().startswith("vertex"):
                parts = stripped.split()
                if len(parts) >= 4:
                    current.append((float(parts[1]), float(parts[2]), float(parts[3])))
                    if len(current) == 3:
                        triangles.append((current[0], current[1], current[2]))
                        current = []
    if not triangles:
        raise ValueError("ASCII STL contains no facets")
    return triangles


def parse_stl(path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    with path.open("rb") as handle:
        head = handle.read(512)
    if head.lstrip().lower().startswith(b"solid") and b"facet" in head.lower():
        try:
            return parse_ascii_stl(path)
        except ValueError:
            pass
    return parse_binary_stl(path)


def mesh_stats(triangles: list[tuple[tuple[float, float, float], ...]]) -> dict[str, Any]:
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    volume = 0.0
    area = 0.0
    for v0, v1, v2 in triangles:
        for vertex in (v0, v1, v2):
            xs.append(vertex[0])
            ys.append(vertex[1])
            zs.append(vertex[2])
        volume += (
            v0[0] * (v1[1] * v2[2] - v1[2] * v2[1])
            - v0[1] * (v1[0] * v2[2] - v1[2] * v2[0])
            + v0[2] * (v1[0] * v2[1] - v1[1] * v2[0])
        ) / 6.0
        ax, ay, az = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        bx, by, bz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        cx, cy, cz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
        area += 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)
    return {
        "triangles": len(triangles),
        "bbox_min": [min(xs), min(ys), min(zs)],
        "bbox_max": [max(xs), max(ys), max(zs)],
        "volume_mm3": round(volume, 3),
        "surface_area_mm2": round(area, 3),
    }


def _point_triangle_distance(
    p: tuple[float, float, float],
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
) -> float:
    """Distance from point p to triangle abc (Ericson, Real-Time Collision Detection)."""
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ap = (p[0] - a[0], p[1] - a[1], p[2] - a[2])

    def dot(u: tuple[float, ...], v: tuple[float, ...]) -> float:
        return sum(x * y for x, y in zip(u, v))

    d1 = dot(ab, ap)
    d2 = dot(ac, ap)
    if d1 <= 0.0 and d2 <= 0.0:
        return math.dist(p, a)
    bp = (p[0] - b[0], p[1] - b[1], p[2] - b[2])
    d3 = dot(ab, bp)
    d4 = dot(ac, bp)
    if d3 >= 0.0 and d4 <= d3:
        return math.dist(p, b)
    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        v = d1 / (d1 - d3) if (d1 - d3) != 0 else 0.0
        closest = (a[0] + v * ab[0], a[1] + v * ab[1], a[2] + v * ab[2])
        return math.dist(p, closest)
    cp = (p[0] - c[0], p[1] - c[1], p[2] - c[2])
    d5 = dot(ab, cp)
    d6 = dot(ac, cp)
    if d6 >= 0.0 and d5 <= d6:
        return math.dist(p, c)
    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        w = d2 / (d2 - d6) if (d2 - d6) != 0 else 0.0
        closest = (a[0] + w * ac[0], a[1] + w * ac[1], a[2] + w * ac[2])
        return math.dist(p, closest)
    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        denom = (d4 - d3) + (d5 - d6)
        w = (d4 - d3) / denom if denom != 0 else 0.0
        closest = (b[0] + w * (c[0] - b[0]), b[1] + w * (c[1] - b[1]), b[2] + w * (c[2] - b[2]))
        return math.dist(p, closest)
    denom = va + vb + vc
    if denom == 0:
        return math.dist(p, a)
    v = vb / denom
    w = vc / denom
    closest = (
        a[0] + ab[0] * v + ac[0] * w,
        a[1] + ab[1] * v + ac[1] * w,
        a[2] + ab[2] * v + ac[2] * w,
    )
    return math.dist(p, closest)


def sampled_distance(
    sample_triangles: list[tuple[tuple[float, float, float], ...]],
    reference_triangles: list[tuple[tuple[float, float, float], ...]],
) -> dict[str, Any]:
    points: list[tuple[float, float, float]] = []
    for tri in sample_triangles:
        points.extend(tri)
        points.append(
            (
                (tri[0][0] + tri[1][0] + tri[2][0]) / 3.0,
                (tri[0][1] + tri[1][1] + tri[2][1]) / 3.0,
                (tri[0][2] + tri[1][2] + tri[2][2]) / 3.0,
            )
        )
    if not points:
        return {"samples": 0, "max_mm": None, "mean_mm": None, "p95_mm": None}
    stride = max(1, len(points) // MAX_SAMPLES)
    sampled = points[::stride][:MAX_SAMPLES]
    ref_stride = max(1, len(reference_triangles) // MAX_TRIANGLES_FOR_DISTANCE)
    references = reference_triangles[::ref_stride][:MAX_TRIANGLES_FOR_DISTANCE]
    distances: list[float] = []
    for point in sampled:
        best = float("inf")
        for a, b, c in references:
            d = _point_triangle_distance(point, a, b, c)
            if d < best:
                best = d
                if best == 0.0:
                    break
        distances.append(best)
    distances.sort()
    count = len(distances)
    p95 = distances[min(count - 1, int(math.ceil(0.95 * count)) - 1)]
    return {
        "samples": count,
        "max_mm": round(distances[-1], 5),
        "mean_mm": round(sum(distances) / count, 5),
        "p95_mm": round(p95, 5),
    }


def try_boolean_compare(
    target_path: Path, simulated_path: Path
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        import trimesh  # type: ignore
        import manifold3d  # noqa: F401  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        return None, f"boolean engine unavailable: {exc.__class__.__name__}"

    try:  # pragma: no cover - optional dependency
        target = trimesh.load(str(target_path), force="mesh")
        simulated = trimesh.load(str(simulated_path), force="mesh")
        if not isinstance(target, trimesh.Trimesh) or not isinstance(simulated, trimesh.Trimesh):
            return None, "loaded STL is not a triangle mesh"
        overcut = trimesh.boolean.difference([simulated, target], engine="manifold")
        undercut = trimesh.boolean.difference([target, simulated], engine="manifold")
        return (
            {
                "overcut_mm3": round(float(abs(overcut.volume)), 3),
                "undercut_mm3": round(float(abs(undercut.volume)), 3),
            },
            None,
        )
    except Exception as exc:  # pragma: no cover
        return None, f"boolean comparison failed: {exc}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Compare simulated STL against target STL. PASS requires boolean volumes.",
    )
    parser.add_argument("--target", type=Path, required=True, help="Target part STL.")
    parser.add_argument("--simulated", type=Path, required=True, help="Simulated stock STL.")
    parser.add_argument("--tolerance-mm", type=float, default=0.05, help="Sampled deviation tolerance in mm (evidence only).")
    parser.add_argument("--max-volume-mm3", type=float, default=1.0, help="Max allowed overcut and undercut volume for PASS.")
    parser.add_argument("--skip-boolean", action="store_true", help="Do not attempt trimesh/manifold boolean.")
    args = parser.parse_args(argv)

    try:
        if not args.target.is_file() or not args.simulated.is_file():
            raise FileNotFoundError("target or simulated STL not found")
        target_tris = parse_stl(args.target)
        simulated_tris = parse_stl(args.simulated)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2

    target_stats = mesh_stats(target_tris)
    sim_stats = mesh_stats(simulated_tris)

    boolean_result: dict[str, Any] | None = None
    boolean_reason: str | None = None
    if args.skip_boolean:
        boolean_reason = "boolean comparison skipped by --skip-boolean"
    else:
        boolean_result, boolean_reason = try_boolean_compare(args.target, args.simulated)

    sampled = sampled_distance(simulated_tris, target_tris)
    volume_delta_mm3 = abs(target_stats["volume_mm3"] - sim_stats["volume_mm3"])
    sampled_misleading = bool(
        volume_delta_mm3 > args.max_volume_mm3
        and sampled.get("max_mm") is not None
        and float(sampled["max_mm"]) <= args.tolerance_mm
    )

    layers: dict[str, Any] = {
        "mesh_stats": {
            "target": target_stats,
            "simulated": sim_stats,
        },
        "sampled_distance": {
            "status": "EVIDENCE_ONLY",
            "tolerance_mm": args.tolerance_mm,
            "result": sampled,
            "volume_delta_mm3": round(volume_delta_mm3, 3),
            "misleading": sampled_misleading,
            "note": (
                "Sampled distance is not a substitute for boolean overcut and undercut volumes."
                + (" Volume delta exceeds max_volume_mm3 while sampled distance looks clean; treat sampling as unreliable." if sampled_misleading else "")
            ),
        },
        "boolean_volume": {
            "status": "PASS" if boolean_result and max(boolean_result["overcut_mm3"], boolean_result["undercut_mm3"]) <= args.max_volume_mm3 else ("FAIL" if boolean_result else "UNKNOWN"),
            "reason": boolean_reason,
            **(boolean_result or {}),
        },
    }

    if boolean_result is None:
        verdict = "UNKNOWN"
        exit_code = 3
    elif max(boolean_result["overcut_mm3"], boolean_result["undercut_mm3"]) <= args.max_volume_mm3:
        verdict = "PASS"
        exit_code = 0
    else:
        verdict = "FAIL"
        exit_code = 1

    report = {
        "schema": SCHEMA_NAME,
        "tool": TOOL,
        "version": VERSION,
        "target": str(args.target),
        "simulated": str(args.simulated),
        "verdict": verdict,
        "max_volume_mm3": args.max_volume_mm3,
        "layers": layers,
        "evidence": {
            "sampled_max_mm": sampled["max_mm"],
            "sampled_p95_mm": sampled["p95_mm"],
            "volume_delta_mm3": round(volume_delta_mm3, 3),
            "sampled_misleading": sampled_misleading,
        },
        "notes": [
            "PASS requires boolean overcut and undercut volumes within max_volume_mm3.",
            "Sampled distance alone is UNKNOWN evidence.",
            "Volume delta can contradict clean sampled distance; never treat sampled 0.0 as PASS.",
            "Requires independent simulation and human sign-off.",
        ],
        "not_a_certification": True,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
