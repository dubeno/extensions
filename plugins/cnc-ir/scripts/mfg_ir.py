#!/usr/bin/env python3
"""Deterministic Manufacturing IR helper for Snail Agent CNC workflows.

Zero runtime dependencies: Python 3.9+ standard library only.

Commands:
  inspect <file> [--json]          Fingerprint and classify one input file.
  plan <case_dir> [options]        Build a deterministic Manufacturing IR skeleton.
  validate <ir.json>               Validate structure, provenance, and readiness.

Exit codes for validate:
  0  structurally valid and ready for downstream steps
  2  structurally valid but not ready (blocking unknown or missing field)
  1  invalid JSON or structural validation errors
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

TOOL = "mfg_ir.py"
VERSION = "0.1.0"
IR_VERSION = "0.1.0"
SCHEMA_NAME = "snail.manufacturing_ir.v0.1.0"

STATUS_VALUES = {"parsed", "pending", "unsupported"}
ROLE_VALUES = {
    "step",
    "iges",
    "stl",
    "drawing",
    "process_sheet",
    "machine",
    "tools",
    "reference_nc",
    "fixture",
    "other",
}
SOURCE_VALUES = {"geometry", "drawing", "manual", "unknown"}
UNIT_SOURCE_VALUES = {"declared", "assumed", "manual", "unknown"}
FEATURE_STATUS = {"confirmed", "candidate", "refused"}
FEATURE_SOURCE = {"geometry", "drawing", "manual"}
CONFLICT_STATUS = {"open", "resolved", "accepted"}
UNIT_LENGTH = {"mm", "inch", None}

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

REQUIRED_TOP_LEVEL = [
    "ir_version",
    "case_id",
    "sources",
    "units",
    "coordinate_system",
    "material",
    "stock",
    "geometry",
    "features",
    "requirements",
    "unknowns",
    "conflicts",
    "provenance",
]

ROLE_HINTS = {
    "step": "step",
    "stp": "step",
    "iges": "iges",
    "igs": "iges",
    "stl": "stl",
    "pdf": "drawing",
    "dxf": "drawing",
    "dwg": "drawing",
    "xlsx": "process_sheet",
    "xls": "process_sheet",
    "csv": "process_sheet",
    "nc": "reference_nc",
    "tap": "reference_nc",
    "gcode": "reference_nc",
    "ngc": "reference_nc",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stl_details(path: Path) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    size = path.stat().st_size
    with path.open("rb") as handle:
        head = handle.read(512)
        handle.seek(0)
        if b"facet" in head or head.lstrip().lower().startswith(b"solid"):
            data = handle.read()
            count = len(re.findall(rb"facet\s+normal", data, flags=re.IGNORECASE))
            if count == 0:
                warnings.append("ASCII STL has no facet normal records.")
            return {"stl_encoding": "ascii", "triangle_count": count}, warnings
        if size >= 84:
            handle.seek(80)
            triangles = struct.unpack("<I", handle.read(4))[0]
            if 84 + 50 * triangles == size:
                return {"stl_encoding": "binary", "triangle_count": triangles}, warnings
            warnings.append(
                f"Binary STL header declares {triangles} triangles but file size does not match."
            )
            return {"stl_encoding": "binary", "triangle_count": triangles}, warnings
    warnings.append("File is too small to be a valid STL.")
    return {"stl_encoding": "unknown", "triangle_count": 0}, warnings


def inspect_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    ext = path.suffix.lower().lstrip(".")
    with path.open("rb") as handle:
        head = handle.read(4096)
    head_text = head.decode("utf-8", errors="ignore")
    warnings: list[str] = []
    details: dict[str, Any] = {}
    file_format = ext or "unknown"
    supported = False

    if ext in {"step", "stp"}:
        file_format = "step"
        if "ISO-10303-21" in head_text.upper():
            supported = True
        else:
            warnings.append("Missing ISO-10303-21 header; file may not be a valid STEP exchange file.")
    elif ext in {"iges", "igs"}:
        file_format = "iges"
        supported = True
    elif ext == "stl":
        file_format = "stl"
        supported = True
        details, stl_warnings = _stl_details(path)
        warnings.extend(stl_warnings)
    elif ext == "dxf":
        file_format = "dxf"
        if "SECTION" in head_text.upper():
            supported = True
        else:
            warnings.append("DXF header does not contain a SECTION marker.")
    elif ext == "dwg":
        file_format = "dwg"
        warnings.append("DWG is not parsed natively; convert to DXF with ODA File Converter.")
    elif ext == "pdf":
        file_format = "pdf"
        if head.startswith(b"%PDF-"):
            supported = True
            warnings.append(
                "PDF text layer was not inspected; run native text extraction before OCR fallback."
            )
        else:
            warnings.append("Missing %PDF- header.")
    elif ext in {"xlsx", "xls", "csv"}:
        file_format = ext
        supported = True
    elif ext in {"nc", "tap", "gcode", "ngc"}:
        file_format = "nc"
        supported = True
    elif ext == "json":
        file_format = "json"
        supported = True
    elif ext in {"png", "jpg", "jpeg", "tif", "tiff"}:
        file_format = ext
        supported = False
        warnings.append("Image input requires an OCR or vision pipeline before structured extraction.")
    else:
        warnings.append(f"Unsupported or unknown extension: .{ext or '(none)'}")

    role_hint = ROLE_HINTS.get(ext, "other")
    return {
        "file": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": _sha256(path),
        "format": file_format,
        "role_hint": role_hint,
        "supported": supported,
        "status": "parsed" if supported else "unsupported",
        "details": details,
        "warnings": warnings,
    }


def _parse_stock(value: str) -> dict[str, Any]:
    parts = value.lower().replace("×", "x").split("x")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("stock must look like 100x80x20")
    try:
        dims = [float(part) for part in parts]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("stock dimensions must be numbers") from exc
    if any(dim <= 0 for dim in dims):
        raise argparse.ArgumentTypeError("stock dimensions must be positive")
    return {"x": dims[0], "y": dims[1], "z": dims[2], "source": "manual"}


def plan_case(
    case_dir: Path,
    *,
    case_id: str | None = None,
    units: str | None = None,
    material: str | None = None,
    stock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_dir}")
    input_dir = case_dir / "input"
    scan_dir = input_dir if input_dir.is_dir() else case_dir

    files = sorted(
        path
        for path in scan_dir.rglob("*")
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(case_dir).parts)
        and path.name != "ir.json"
    )

    sources: list[dict[str, Any]] = []
    source_sha: dict[str, str] = {}
    for path in files:
        info = inspect_file(path)
        rel = path.relative_to(case_dir).as_posix()
        status = "pending" if info["supported"] else "unsupported"
        sources.append(
            {
                "role": info["role_hint"],
                "file": rel,
                "sha256": info["sha256"],
                "format": info["format"],
                "status": status,
            }
        )
        source_sha[rel] = info["sha256"]

    geometry_roles = {"step", "iges", "stl"}
    has_geometry = any(src["role"] in geometry_roles for src in sources)
    has_sha_file = any(src["role"] == "drawing" for src in sources)

    unknowns: list[dict[str, Any]] = []

    def add_unknown(field: str, reason: str, blocking: bool) -> None:
        unknowns.append(
            {
                "id": f"U-{len(unknowns) + 1:03d}",
                "field": field,
                "reason": reason,
                "blocking": blocking,
            }
        )

    if units is None:
        add_unknown(
            "units.length",
            "No length unit declared by customer; do not infer from magnitude.",
            True,
        )
    if material is None:
        add_unknown("material.spec", "Material grade and condition not supplied.", True)
    if not has_geometry:
        add_unknown("sources.geometry", "No STEP, IGES, or STL geometry file found in inputs.", True)
    else:
        add_unknown(
            "geometry.bbox",
            "Geometry source found but not parsed; run cad-mcp-server or build123d-mcp inspect.",
            True,
        )
    if stock is None:
        add_unknown(
            "stock",
            "Stock dimensions not declared; derive during process planning and confirm.",
            True,
        )
    add_unknown(
        "features",
        "Feature recognition not run; features list is empty.",
        False,
    )
    if not has_sha_file:
        add_unknown(
            "sources.drawing",
            "No 2D drawing supplied; tolerances and GD&T may be incomplete.",
            False,
        )

    return {
        "ir_version": IR_VERSION,
        "case_id": case_id or case_dir.resolve().name,
        "sources": sources,
        "units": {
            "length": units,
            "source": "manual" if units else "unknown",
        },
        "coordinate_system": {
            "name": "WCS",
            "origin": None,
            "axes": None,
            "source": "unknown",
        },
        "material": {
            "spec": material if material else None,
            "source": "manual" if material else "unknown",
        },
        "stock": stock,
        "geometry": {
            "bbox": None,
            "volume_mm3": None,
            "surface_area_mm2": None,
            "face_count": None,
            "solid_count": None,
            "min_wall_mm": None,
            "min_internal_radius_mm": None,
            "source": "pending",
        },
        "features": [],
        "requirements": [],
        "unknowns": unknowns,
        "conflicts": [],
        "machine": None,
        "tools": [],
        "provenance": {
            "parser": TOOL,
            "parser_version": VERSION,
            "source_sha256": source_sha,
            "tools": [],
        },
    }


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_ir(ir: Any) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(ir, dict):
        return {
            "schema": SCHEMA_NAME,
            "valid": False,
            "ready": False,
            "errors": ["IR root must be a JSON object."],
            "warnings": [],
            "readiness_blockers": ["IR is not an object."],
            "blocking_unknowns": [],
        }

    for key in REQUIRED_TOP_LEVEL:
        if key not in ir:
            errors.append(f"Missing required top-level field: {key}")

    if ir.get("ir_version") != IR_VERSION:
        errors.append(f"ir_version must be {IR_VERSION!r}.")
    if not isinstance(ir.get("case_id"), str) or not ir.get("case_id", "").strip():
        errors.append("case_id must be a non-empty string.")

    sources = ir.get("sources")
    source_files: dict[str, str] = {}
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty list.")
    elif isinstance(sources, list):
        for index, src in enumerate(sources):
            prefix = f"sources[{index}]"
            if not isinstance(src, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            for field in ("role", "file", "sha256", "format", "status"):
                if field not in src:
                    errors.append(f"{prefix} missing field {field}.")
            if src.get("role") not in ROLE_VALUES:
                errors.append(f"{prefix}.role is invalid: {src.get('role')!r}.")
            if not isinstance(src.get("file"), str) or not src.get("file"):
                errors.append(f"{prefix}.file must be a non-empty string.")
            sha = src.get("sha256")
            if not isinstance(sha, str) or not SHA256_RE.match(sha):
                errors.append(f"{prefix}.sha256 must be 64 lowercase hex characters.")
            if not isinstance(src.get("format"), str) or not src.get("format"):
                errors.append(f"{prefix}.format must be a non-empty string.")
            if src.get("status") not in STATUS_VALUES:
                errors.append(f"{prefix}.status is invalid: {src.get('status')!r}.")
            if isinstance(src.get("file"), str) and isinstance(sha, str):
                previous = source_files.get(src["file"])
                if previous is not None and previous != sha:
                    errors.append(f"Duplicate source file with conflicting hashes: {src['file']}.")
                source_files[src["file"]] = sha

    units = ir.get("units")
    if not isinstance(units, dict):
        errors.append("units must be an object.")
    else:
        if units.get("length") not in UNIT_LENGTH:
            errors.append(f"units.length must be mm, inch, or null (got {units.get('length')!r}).")
        if units.get("source") not in UNIT_SOURCE_VALUES:
            errors.append(f"units.source is invalid: {units.get('source')!r}.")

    coordinate_system = ir.get("coordinate_system")
    if not isinstance(coordinate_system, dict):
        errors.append("coordinate_system must be an object.")
    else:
        if not isinstance(coordinate_system.get("name"), str) or not coordinate_system.get("name"):
            errors.append("coordinate_system.name must be a non-empty string.")
        origin = coordinate_system.get("origin")
        if origin is not None and (
            not isinstance(origin, list)
            or len(origin) != 3
            or not all(_is_number(v) for v in origin)
        ):
            errors.append("coordinate_system.origin must be [x, y, z] or null.")
        if coordinate_system.get("source") not in SOURCE_VALUES:
            errors.append(
                f"coordinate_system.source is invalid: {coordinate_system.get('source')!r}."
            )

    material = ir.get("material")
    if not isinstance(material, dict):
        errors.append("material must be an object.")
    else:
        spec = material.get("spec")
        if spec is not None and not isinstance(spec, str):
            errors.append("material.spec must be a string or null.")
        if material.get("source") not in {
            "process_sheet",
            "drawing",
            "manual",
            "unknown",
        }:
            errors.append(f"material.source is invalid: {material.get('source')!r}.")

    stock = ir.get("stock")
    if stock is not None:
        if not isinstance(stock, dict):
            errors.append("stock must be an object or null.")
        else:
            for axis in ("x", "y", "z"):
                if not _is_number(stock.get(axis)) or stock.get(axis, 0) <= 0:
                    errors.append(f"stock.{axis} must be a positive number.")
            if stock.get("source") not in {"geometry", "process_sheet", "manual"}:
                errors.append(f"stock.source is invalid: {stock.get('source')!r}.")

    geometry = ir.get("geometry")
    if not isinstance(geometry, dict):
        errors.append("geometry must be an object.")
    else:
        bbox = geometry.get("bbox")
        if bbox is not None:
            if not isinstance(bbox, dict):
                errors.append("geometry.bbox must be an object or null.")
            else:
                for corner in ("min", "max"):
                    value = bbox.get(corner)
                    if not isinstance(value, list) or len(value) != 3 or not all(
                        _is_number(v) for v in value
                    ):
                        errors.append(f"geometry.bbox.{corner} must be [x, y, z] numbers.")
        for numeric_key in ("volume_mm3", "surface_area_mm2", "min_wall_mm", "min_internal_radius_mm"):
            value = geometry.get(numeric_key)
            if value is not None and not _is_number(value):
                errors.append(f"geometry.{numeric_key} must be a number or null.")
        for integer_key in ("face_count", "solid_count"):
            value = geometry.get(integer_key)
            if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                errors.append(f"geometry.{integer_key} must be a non-negative integer or null.")
        if not isinstance(geometry.get("source"), str) or not geometry.get("source"):
            errors.append("geometry.source must be a non-empty string.")

    features = ir.get("features")
    if not isinstance(features, list):
        errors.append("features must be a list.")
    else:
        seen_ids: set[str] = set()
        for index, feature in enumerate(features):
            prefix = f"features[{index}]"
            if not isinstance(feature, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            fid = feature.get("id")
            if not isinstance(fid, str) or not fid:
                errors.append(f"{prefix}.id must be a non-empty string.")
            elif fid in seen_ids:
                errors.append(f"Duplicate feature id: {fid}.")
            else:
                seen_ids.add(fid)
            if not isinstance(feature.get("type"), str) or not feature.get("type"):
                errors.append(f"{prefix}.type must be a non-empty string.")
            params = feature.get("parameters")
            if not isinstance(params, dict):
                errors.append(f"{prefix}.parameters must be an object.")
            else:
                for key, value in params.items():
                    valid = (
                        _is_number(value)
                        or isinstance(value, (str, bool))
                        or (
                            isinstance(value, list)
                            and len(value) > 0
                            and all(_is_number(v) for v in value)
                        )
                    )
                    if not valid:
                        errors.append(f"{prefix}.parameters.{key} has unsupported value type.")
            status = feature.get("status")
            if status not in FEATURE_STATUS:
                errors.append(f"{prefix}.status is invalid: {status!r}.")
            source = feature.get("source")
            if source not in FEATURE_SOURCE:
                errors.append(f"{prefix}.source is invalid: {source!r}.")
            faces = feature.get("faces")
            if not isinstance(faces, list) or not all(isinstance(face, str) for face in faces):
                errors.append(f"{prefix}.faces must be a list of strings.")
            elif status == "confirmed" and source == "geometry" and not faces:
                errors.append(f"{prefix}: confirmed geometry feature must list B-rep face IDs.")
            if status == "candidate":
                warnings.append(f"{prefix} ({fid}) is only a candidate feature.")
            if status == "refused":
                warnings.append(f"{prefix} ({fid}) is a refused feature record; keep it visible.")

    requirements = ir.get("requirements")
    if not isinstance(requirements, list):
        errors.append("requirements must be a list.")
    else:
        for index, req in enumerate(requirements):
            prefix = f"requirements[{index}]"
            if not isinstance(req, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            for field in ("id", "text", "source"):
                if not isinstance(req.get(field), str) or not req.get(field):
                    errors.append(f"{prefix}.{field} must be a non-empty string.")
            if req.get("status") not in {"confirmed", "needs_review", "unreadable"}:
                errors.append(f"{prefix}.status is invalid: {req.get('status')!r}.")

    unknowns = ir.get("unknowns")
    blocking_unknowns: list[dict[str, Any]] = []
    if not isinstance(unknowns, list):
        errors.append("unknowns must be a list.")
    else:
        for index, unknown in enumerate(unknowns):
            prefix = f"unknowns[{index}]"
            if not isinstance(unknown, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            for field in ("id", "field", "reason"):
                if not isinstance(unknown.get(field), str) or not unknown.get(field):
                    errors.append(f"{prefix}.{field} must be a non-empty string.")
            if not isinstance(unknown.get("blocking"), bool):
                errors.append(f"{prefix}.blocking must be a boolean.")
            elif unknown.get("blocking"):
                blocking_unknowns.append(unknown)

    conflicts = ir.get("conflicts")
    open_conflicts: list[dict[str, Any]] = []
    if not isinstance(conflicts, list):
        errors.append("conflicts must be a list.")
    else:
        for index, conflict in enumerate(conflicts):
            prefix = f"conflicts[{index}]"
            if not isinstance(conflict, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            for field in ("id", "field", "description"):
                if not isinstance(conflict.get(field), str) or not conflict.get(field):
                    errors.append(f"{prefix}.{field} must be a non-empty string.")
            if conflict.get("status") not in CONFLICT_STATUS:
                errors.append(f"{prefix}.status is invalid: {conflict.get('status')!r}.")
            elif conflict.get("status") == "open":
                open_conflicts.append(conflict)

    provenance = ir.get("provenance")
    if not isinstance(provenance, dict):
        errors.append("provenance must be an object.")
    else:
        if not isinstance(provenance.get("parser"), str) or not provenance.get("parser"):
            errors.append("provenance.parser must be a non-empty string.")
        if not isinstance(provenance.get("parser_version"), str) or not provenance.get("parser_version"):
            errors.append("provenance.parser_version must be a non-empty string.")
        source_sha = provenance.get("source_sha256")
        if not isinstance(source_sha, dict):
            errors.append("provenance.source_sha256 must be an object.")
        else:
            for file_name, expected in source_files.items():
                actual = source_sha.get(file_name)
                if not isinstance(actual, str) or not SHA256_RE.match(actual):
                    errors.append(
                        f"provenance.source_sha256 missing or invalid hash for source: {file_name}."
                    )
                elif actual != expected:
                    errors.append(
                        f"provenance.source_sha256 hash mismatch for source: {file_name}."
                    )

    # Readiness gate (cross-field rules beyond structural validity)
    readiness_blockers: list[str] = []
    if isinstance(units, dict) and units.get("length") not in {"mm", "inch"}:
        readiness_blockers.append("units.length must be declared as mm or inch.")
    if isinstance(material, dict):
        spec = material.get("spec")
        if not isinstance(spec, str) or not spec.strip() or spec.strip().lower() == "unknown":
            readiness_blockers.append("material.spec must be declared.")
    if not isinstance(stock, dict) or not all(
        _is_number(stock.get(axis)) and stock.get(axis, 0) > 0 for axis in ("x", "y", "z")
    ):
        readiness_blockers.append("stock dimensions must be declared before readiness.")
    if not isinstance(geometry, dict) or not isinstance(geometry.get("bbox"), dict):
        readiness_blockers.append("geometry.bbox must be populated from deterministic geometry parsing.")
    for unknown in blocking_unknowns:
        readiness_blockers.append(
            f"blocking unknown {unknown.get('id', '?')}: {unknown.get('field', '?')} - {unknown.get('reason', '')}"
        )
    for conflict in open_conflicts:
        readiness_blockers.append(
            f"open conflict {conflict.get('id', '?')}: {conflict.get('field', '?')} - {conflict.get('description', '')}"
        )

    valid = len(errors) == 0
    ready = valid and len(readiness_blockers) == 0
    return {
        "schema": SCHEMA_NAME,
        "valid": valid,
        "ready": ready,
        "errors": errors,
        "warnings": warnings,
        "readiness_blockers": readiness_blockers,
        "blocking_unknowns": blocking_unknowns,
    }


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Deterministic Manufacturing IR helper for CNC cases.",
    )
    parser.add_argument("--version", action="version", version=f"{TOOL} {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect_cmd = sub.add_parser("inspect", help="Fingerprint and classify one input file.")
    inspect_cmd.add_argument("file", type=Path)
    inspect_cmd.add_argument("--json", action="store_true", help="Emit JSON (default).")

    plan_cmd = sub.add_parser("plan", help="Build a Manufacturing IR skeleton from a case directory.")
    plan_cmd.add_argument("case_dir", type=Path)
    plan_cmd.add_argument("--case-id", default=None)
    plan_cmd.add_argument("--units", choices=["mm", "inch"], default=None)
    plan_cmd.add_argument("--material", default=None)
    plan_cmd.add_argument("--stock", type=_parse_stock, default=None, help="Stock as XxYxZ in mm.")
    plan_cmd.add_argument("--out", type=Path, default=None)
    plan_cmd.add_argument("--json", action="store_true", help="Emit JSON (default).")

    validate_cmd = sub.add_parser("validate", help="Validate a Manufacturing IR JSON file.")
    validate_cmd.add_argument("ir_file", type=Path)
    validate_cmd.add_argument("--json", action="store_true", help="Emit JSON (default).")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "inspect":
            _print_json(inspect_file(args.file))
            return 0

        if args.command == "plan":
            ir = plan_case(
                args.case_dir,
                case_id=args.case_id,
                units=args.units,
                material=args.material,
                stock=args.stock,
            )
            if args.out is not None:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(
                    json.dumps(ir, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
            _print_json(ir)
            return 0

        if args.command == "validate":
            try:
                ir = json.loads(args.ir_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                _print_json(
                    {
                        "schema": SCHEMA_NAME,
                        "valid": False,
                        "ready": False,
                        "errors": [f"Cannot read IR JSON: {exc}"],
                        "warnings": [],
                        "readiness_blockers": [],
                        "blocking_unknowns": [],
                    }
                )
                return 1
            result = validate_ir(ir)
            _print_json(result)
            if not result["valid"]:
                return 1
            return 0 if result["ready"] else 2

    except FileNotFoundError as exc:
        _print_json({"error": str(exc)})
        return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
