#!/usr/bin/env python3
"""Snail Agent CNC feeds and speeds calculator.

Zero runtime dependencies: Python 3.9+ standard library only.

Outputs handbook starting values and flags every machine, feed, power, or
deflection clamp applied. Values are planning aids, not approved shop settings.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

TOOL = "feeds.py"
VERSION = "0.1.0"
SCHEMA_NAME = "snail.feeds_speeds.v1"

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "cutting_data.json"

SFM_TO_M_MIN = 0.3048
STD_PI = math.pi


def load_data() -> dict[str, Any]:
    with DATA_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve_material(data: dict[str, Any], name: str) -> tuple[str, dict[str, Any]]:
    key = name.strip().lower()
    materials = data.get("materials", {})
    if key in materials:
        return key, materials[key]
    for mat_key, mat in materials.items():
        aliases = [alias.lower() for alias in mat.get("aliases", [])]
        if key in aliases or key == mat.get("display_name", "").lower():
            return mat_key, mat
    supported = ", ".join(sorted(materials.keys()))
    raise ValueError(f"Unsupported material {name!r}. Supported: {supported}")


def _round(value: float, digits: int) -> float:
    return round(float(value), digits)


def compute(
    data: dict[str, Any],
    *,
    material_key: str,
    material: dict[str, Any],
    tool_type: str,
    diameter_mm: float,
    flutes: int,
    ae_mm: float | None,
    ap_mm: float | None,
    stickout_mm: float | None,
    sfm: float | None,
    rpm_max: float,
    feed_max: float,
    power_max_kw: float,
    deflection_max_um: float,
    feed_override: float | None,
) -> dict[str, Any]:
    tool = data["tools"][tool_type]
    defaults = data["machine_defaults"]

    if diameter_mm <= 0:
        raise ValueError("diameter must be positive")
    if flutes < 1:
        raise ValueError("flutes must be at least 1")
    if ae_mm is None:
        ae_mm = tool["default_ae_pct_d"] * diameter_mm
    if ap_mm is None:
        ap_mm = tool["default_ap_pct_d"] * diameter_mm
    if stickout_mm is None:
        stickout_mm = max(2.5 * diameter_mm, 10.0)
    if ae_mm <= 0 or ap_mm <= 0:
        raise ValueError("ae and ap must be positive")
    if ae_mm > diameter_mm:
        raise ValueError("ae cannot exceed tool diameter")
    if stickout_mm <= 0:
        raise ValueError("stickout must be positive")

    limits: list[dict[str, str]] = []
    notes: list[str] = []

    sfm_value = sfm if sfm is not None else float(material["sfm_default"])
    if sfm is not None:
        if sfm < float(material["sfm_low"]):
            notes.append(
                f"Requested SFM {sfm:g} is below the handbook low value {material['sfm_low']} for {material['display_name']}."
            )
        elif sfm > float(material["sfm_high"]):
            notes.append(
                f"Requested SFM {sfm:g} is above the handbook high value {material['sfm_high']} for {material['display_name']}."
            )

    vc_m_min = sfm_value * SFM_TO_M_MIN
    rpm_ideal = vc_m_min * 1000.0 / (STD_PI * diameter_mm)
    rpm = rpm_ideal
    if rpm > rpm_max:
        rpm = rpm_max
        limits.append(
            {
                "limit": "spindle_rpm",
                "requested": _round(rpm_ideal, 1),
                "applied": _round(rpm, 1),
                "reason": f"clamped to machine max {rpm_max:g} rpm",
            }
        )

    fz_base = float(material["feed_per_tooth_pct_d"]) * diameter_mm
    if feed_override is not None:
        if feed_override <= 0:
            raise ValueError("feed-per-tooth override must be positive")
        fz_base = feed_override
        notes.append("Feed per tooth was overridden explicitly by the operator.")

    thinning_factor = 1.0
    if tool["uses_chip_thinning"] and ae_mm < 0.5 * diameter_mm:
        thinning_factor = min(
            float(tool["chip_thinning_cap"]),
            math.sqrt(diameter_mm / (2.0 * ae_mm)),
        )
        notes.append(
            f"Radial chip thinning applied: factor {thinning_factor:.3f} for ae/D {ae_mm / diameter_mm:.3f}."
        )
    fz = fz_base * thinning_factor

    # Effective chip thickness used by the Kienzle force model.
    hm = fz * math.sqrt(ae_mm / diameter_mm) if ae_mm < diameter_mm else fz
    hm = max(hm, 0.001)
    kc = float(material["kc1_1_mpa"]) * (hm ** (-float(material["mc"])))

    E_mpa = float(data["machine_defaults"].get("tool_modulus_gpa", 200)) * 1000.0
    inertia = STD_PI * diameter_mm**4 / 64.0

    def evaluate(fz_value: float) -> dict[str, float]:
        feed = rpm * flutes * fz_value
        mrr = feed * ap_mm * ae_mm
        cut_power_kw = kc * mrr / 6.0e7
        spindle_power_kw = (
            cut_power_kw
            * float(defaults["power_safety_factor"])
            / float(defaults["spindle_efficiency"])
        )
        if tool["deflection_model"] == "cantilever":
            force_n = kc * ap_mm * fz_value * math.sqrt(ae_mm / diameter_mm) if ae_mm < diameter_mm else kc * ap_mm * fz_value
            deflection_mm = force_n * stickout_mm**3 / (3.0 * E_mpa * inertia)
            deflection_um = deflection_mm * 1000.0
        else:
            force_n = 0.0
            deflection_um = 0.0
        return {
            "feed_mm_min": feed,
            "mrr_mm3_min": mrr,
            "cut_power_kw": cut_power_kw,
            "spindle_power_kw": spindle_power_kw,
            "force_n": force_n,
            "deflection_um": deflection_um,
        }

    # Clamp feed rate by machine maximum.
    feed_requested = rpm * flutes * fz
    if feed_requested > feed_max:
        scale = feed_max / feed_requested
        fz *= scale
        limits.append(
            {
                "limit": "feed_rate",
                "requested": _round(feed_requested, 1),
                "applied": _round(feed_max, 1),
                "reason": f"clamped to machine max {feed_max:g} mm/min",
            }
        )

    # Clamp spindle power by scaling feed per tooth (linear in chip load).
    result = evaluate(fz)
    if result["spindle_power_kw"] > power_max_kw:
        scale = power_max_kw / result["spindle_power_kw"]
        fz *= scale
        limits.append(
            {
                "limit": "spindle_power",
                "requested": _round(result["spindle_power_kw"], 3),
                "applied": _round(power_max_kw, 3),
                "reason": f"feed per tooth scaled by {scale:.3f} to fit {power_max_kw:g} kW spindle power",
            }
        )
        result = evaluate(fz)

    # Clamp tool deflection by scaling feed per tooth when using the cantilever model.
    if tool["deflection_model"] == "cantilever" and result["deflection_um"] > deflection_max_um:
        scale = deflection_max_um / result["deflection_um"]
        fz *= scale
        limits.append(
            {
                "limit": "tool_deflection",
                "requested": _round(result["deflection_um"], 2),
                "applied": _round(deflection_max_um, 2),
                "reason": f"feed per tooth scaled by {scale:.3f} to keep deflection under {deflection_max_um:g} um at {stickout_mm:g} mm stick-out",
            }
        )
        result = evaluate(fz)

    result = evaluate(fz)
    if result["feed_mm_min"] <= 0:
        raise ValueError("computed feed rate is not positive")

    return {
        "schema": SCHEMA_NAME,
        "tool": TOOL,
        "version": VERSION,
        "inputs": {
            "material": material_key,
            "material_display_name": material["display_name"],
            "tool_type": tool_type,
            "diameter_mm": diameter_mm,
            "flutes": flutes,
            "ae_mm": ae_mm,
            "ap_mm": ap_mm,
            "stickout_mm": stickout_mm,
            "surface_speed_sfm": sfm_value,
            "limits": {
                "rpm_max": rpm_max,
                "feed_max_mm_min": feed_max,
                "spindle_power_max_kw": power_max_kw,
                "max_deflection_um": deflection_max_um,
                "spindle_efficiency": defaults["spindle_efficiency"],
                "power_safety_factor": defaults["power_safety_factor"],
                "tool_modulus_gpa": defaults.get("tool_modulus_gpa", 200),
            },
        },
        "results": {
            "rpm": _round(rpm, 1),
            "surface_speed_m_min": _round(vc_m_min, 2),
            "chip_thinning_factor": _round(thinning_factor, 3),
            "feed_per_tooth_mm": _round(fz, 5),
            "feed_mm_min": _round(result["feed_mm_min"], 1),
            "mrr_mm3_min": _round(result["mrr_mm3_min"], 1),
            "mrr_cm3_min": _round(result["mrr_mm3_min"] / 1000.0, 3),
            "cutting_power_kw": _round(result["cut_power_kw"], 3),
            "spindle_power_kw": _round(result["spindle_power_kw"], 3),
            "cutting_force_n": _round(result["force_n"], 1),
            "tool_deflection_um": _round(result["deflection_um"], 2),
        },
        "limits_applied": limits,
        "notes": notes,
        "disclaimer": "Handbook starting values for planning only. Verify against tool supplier data, machine capability, and a qualified machinist before cutting metal.",
    }


def _positive_float(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Snail Agent CNC feeds and speeds calculator.",
    )
    parser.add_argument("--version", action="version", version=f"{TOOL} {VERSION}")
    parser.add_argument("--list-materials", action="store_true", help="List supported materials and exit.")
    parser.add_argument("--material", help="Material key or alias, for example al6061-t6.")
    parser.add_argument("--diameter", type=_positive_float, help="Tool diameter in mm.")
    parser.add_argument("--flutes", type=int, help="Number of flutes or drill lips.")
    parser.add_argument(
        "--tool-type",
        choices=["flat_endmill", "ball_endmill", "chamfer", "drill"],
        default="flat_endmill",
        help="Tool type (default: flat_endmill).",
    )
    parser.add_argument("--ae", type=_positive_float, default=None, help="Radial depth of cut in mm.")
    parser.add_argument("--ap", type=_positive_float, default=None, help="Axial depth of cut in mm.")
    parser.add_argument("--stickout", type=_positive_float, default=None, help="Tool stick-out in mm.")
    parser.add_argument("--sfm", type=_positive_float, default=None, help="Surface speed override in SFM.")
    parser.add_argument("--feed-per-tooth", type=_positive_float, default=None, help="Override feed per tooth in mm.")
    parser.add_argument("--rpm-max", type=_positive_float, default=None, help="Machine max spindle rpm.")
    parser.add_argument("--feed-max", type=_positive_float, default=None, help="Machine max feed in mm/min.")
    parser.add_argument("--power-max", type=_positive_float, default=None, help="Machine max spindle power in kW.")
    parser.add_argument("--deflection-max", type=_positive_float, default=None, help="Max tool deflection in um.")
    parser.add_argument("--json", action="store_true", help="Emit JSON (default).")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        data = load_data()
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": f"Cannot load cutting data: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 1

    if args.list_materials:
        listing = [
            {
                "key": key,
                "name": mat["display_name"],
                "aliases": mat.get("aliases", []),
                "sfm_default": mat["sfm_default"],
                "feed_per_tooth_pct_d": mat["feed_per_tooth_pct_d"],
            }
            for key, mat in sorted(data["materials"].items())
        ]
        print(json.dumps({"materials": listing}, ensure_ascii=False, indent=2))
        return 0

    missing = [
        flag
        for flag, value in (
            ("--material", args.material),
            ("--diameter", args.diameter),
            ("--flutes", args.flutes),
        )
        if value is None
    ]
    if missing:
        parser.error("missing required arguments: " + ", ".join(missing))

    defaults = data["machine_defaults"]
    try:
        material_key, material = resolve_material(data, args.material)
        payload = compute(
            data,
            material_key=material_key,
            material=material,
            tool_type=args.tool_type,
            diameter_mm=args.diameter,
            flutes=args.flutes,
            ae_mm=args.ae,
            ap_mm=args.ap,
            stickout_mm=args.stickout,
            sfm=args.sfm,
            rpm_max=args.rpm_max if args.rpm_max is not None else float(defaults["max_spindle_rpm"]),
            feed_max=args.feed_max if args.feed_max is not None else float(defaults["max_feed_mm_min"]),
            power_max_kw=args.power_max if args.power_max is not None else float(defaults["max_spindle_power_kw"]),
            deflection_max_um=args.deflection_max if args.deflection_max is not None else float(defaults["max_deflection_um"]),
            feed_override=args.feed_per_tooth,
        )
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
