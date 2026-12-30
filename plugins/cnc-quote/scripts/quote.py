#!/usr/bin/env python3
"""Local DFM check and transparent indicative CNC cost range for Snail Agent.

Zero runtime dependencies: Python 3.9+ standard library only.
Reads a Manufacturing IR JSON, runs local DFM rules, and computes a
checkable cost range using editable rates in data/shop_rates.json.

This is not a quote. Calibrate rates before showing numbers to customers.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

TOOL = "quote.py"
VERSION = "0.1.0"
SCHEMA_NAME = "snail.dfm_quote.v1"
RATES_PATH = Path(__file__).resolve().parent.parent / "data" / "shop_rates.json"

DEFAULT_QTY_BREAKS = [1, 5, 10, 50, 100, 500]


def load_rates() -> dict[str, Any]:
    return json.loads(RATES_PATH.read_text(encoding="utf-8"))


def resolve_material(rates: dict[str, Any], spec: str | None) -> tuple[str | None, dict[str, Any] | None]:
    if not spec:
        return None, None
    key = spec.strip().lower()
    materials = rates.get("materials", {})
    if key in materials:
        return key, materials[key]
    for mat_key, mat in materials.items():
        aliases = [alias.lower() for alias in mat.get("aliases", [])]
        if key in aliases or key == mat.get("display_name", "").lower():
            return mat_key, mat
    return None, None


def _round(value: float, digits: int = 2) -> float:
    return round(float(value), digits)


def _feature_issue(feature: dict[str, Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    ftype = str(feature.get("type", "")).lower()
    params = feature.get("parameters", {}) or {}
    fid = feature.get("id", "?")
    position = feature.get("position")

    if ftype in {"through_hole", "blind_hole", "threaded_hole", "counterbore", "countersink"}:
        diameter = params.get("diameter_mm") or params.get("diameter")
        depth = params.get("depth_mm") or params.get("depth")
        edge_distance = params.get("edge_distance_mm") or params.get("edge_distance")
        if isinstance(diameter, (int, float)) and isinstance(depth, (int, float)) and diameter > 0:
            ratio = float(depth) / float(diameter)
            if ratio > 10:
                issues.append(
                    {
                        "id": f"DFM-{fid}-DEEP",
                        "severity": "risk",
                        "rule": "DEEP_HOLE",
                        "message": f"孔 {fid} 深径比 {ratio:.1f}，需要啄钻、枪钻或更短悬伸方案。",
                        "location": {"feature_id": fid, **({"position": position} if position else {})},
                        "evidence": {"depth": depth, "diameter": diameter, "ratio": _round(ratio, 2)},
                    }
                )
            elif ratio > 5:
                issues.append(
                    {
                        "id": f"DFM-{fid}-DEEP",
                        "severity": "warning",
                        "rule": "DEEP_HOLE",
                        "message": f"孔 {fid} 深径比 {ratio:.1f}，建议检查排屑和钻头悬伸。",
                        "location": {"feature_id": fid},
                        "evidence": {"depth": depth, "diameter": diameter, "ratio": _round(ratio, 2)},
                    }
                )
        if isinstance(diameter, (int, float)) and isinstance(edge_distance, (int, float)) and diameter > 0:
            if edge_distance < diameter:
                issues.append(
                    {
                        "id": f"DFM-{fid}-EDGE",
                        "severity": "warning",
                        "rule": "HOLE_NEAR_EDGE",
                        "message": f"孔 {fid} 到边缘距离 {edge_distance:g} 小于 1 倍孔径 {diameter:g}，有破边风险。",
                        "location": {"feature_id": fid},
                        "evidence": {"edge_distance": edge_distance, "diameter": diameter},
                    }
                )
    if ftype == "undercut" or params.get("undercut") is True:
        issues.append(
            {
                "id": f"DFM-{fid}-UNDERCUT",
                "severity": "warning",
                "rule": "UNDERCUT",
                "message": f"特征 {fid} 存在倒扣，需要侧向加工或五轴复核。",
                "location": {"feature_id": fid},
                "evidence": {"type": ftype},
            }
        )
    tol = feature.get("tolerance")
    if isinstance(tol, dict) and isinstance(tol.get("value"), (int, float)):
        if abs(float(tol["value"])) < 0.05:
            issues.append(
                {
                    "id": f"DFM-{fid}-TIGHT_TOL",
                    "severity": "warning",
                    "rule": "TIGHT_TOLERANCE",
                    "message": f"特征 {fid} 公差 {tol.get('value'):g} 紧于正负 0.05 mm，需要复核车间能力与成本。",
                    "location": {"feature_id": fid},
                    "evidence": {"tolerance": tol},
                }
            )
    return issues


def analyze(ir: dict[str, Any], rates: dict[str, Any], material_override: str | None, quantity: int, qty_breaks: list[int]) -> dict[str, Any]:
    dfm_issues: list[dict[str, Any]] = []
    blocking_unknowns: list[dict[str, Any]] = []
    assumptions: list[str] = []
    warnings: list[str] = []

    units = (ir.get("units") or {}).get("length")
    geometry = ir.get("geometry") or {}
    material_declared = (ir.get("material") or {}).get("spec")
    material_spec = material_override or material_declared
    material_key, material = resolve_material(rates, str(material_spec) if material_spec else None)

    if units not in {"mm", "inch"}:
        blocking_unknowns.append({"field": "units.length", "reason": "长度单位未声明。"})
    if not material_spec:
        blocking_unknowns.append({"field": "material.spec", "reason": "材料牌号未声明。"})
    elif material_key is None:
        blocking_unknowns.append(
            {"field": "material.spec", "reason": f"材料 {material_spec} 不在费率表材料库中，需要补充密度和单价。"}
        )
    if not isinstance(geometry.get("bbox"), dict):
        blocking_unknowns.append({"field": "geometry.bbox", "reason": "缺少确定性几何包围盒。"})

    for unknown in ir.get("unknowns", []) or []:
        if isinstance(unknown, dict) and unknown.get("blocking"):
            blocking_unknowns.append(
                {"field": unknown.get("field", "?"), "reason": unknown.get("reason", "未知阻塞项"), "id": unknown.get("id")}
            )

    # Geometry-based DFM rules.
    min_wall = geometry.get("min_wall_mm")
    if isinstance(min_wall, (int, float)):
        if min_wall < 0.8:
            dfm_issues.append(
                {
                    "id": "DFM-WALL",
                    "severity": "risk",
                    "rule": "THIN_WALL",
                    "message": f"最小壁厚 {min_wall:g} mm 小于 0.8 mm，变形和振纹风险高。",
                    "evidence": {"min_wall_mm": min_wall},
                }
            )
        elif min_wall < 1.2:
            dfm_issues.append(
                {
                    "id": "DFM-WALL",
                    "severity": "warning",
                    "rule": "THIN_WALL",
                    "message": f"最小壁厚 {min_wall:g} mm 小于 1.2 mm，需要评估装夹变形。",
                    "evidence": {"min_wall_mm": min_wall},
                }
            )
    min_radius = geometry.get("min_internal_radius_mm")
    if isinstance(min_radius, (int, float)):
        if min_radius < 1.0:
            dfm_issues.append(
                {
                    "id": "DFM-RADIUS",
                    "severity": "risk",
                    "rule": "SMALL_INTERNAL_RADIUS",
                    "message": f"最小内角半径 {min_radius:g} mm 小于 1 mm，需要小直径刀具或电火花评估。",
                    "evidence": {"min_internal_radius_mm": min_radius},
                }
            )
        elif min_radius < 2.0:
            dfm_issues.append(
                {
                    "id": "DFM-RADIUS",
                    "severity": "warning",
                    "rule": "SMALL_INTERNAL_RADIUS",
                    "message": f"最小内角半径 {min_radius:g} mm 小于 2 mm，需要小刀精加工，注意挠度。",
                    "evidence": {"min_internal_radius_mm": min_radius},
                }
            )

    for feature in ir.get("features", []) or []:
        if isinstance(feature, dict):
            dfm_issues.extend(_feature_issue(feature))

    for requirement in ir.get("requirements", []) or []:
        if isinstance(requirement, dict) and requirement.get("status") in {"unreadable", "needs_review"}:
            dfm_issues.append(
                {
                    "id": f"DFM-REQ-{requirement.get('id', '?')}",
                    "severity": "warning",
                    "rule": "DRAWING_REQUIREMENT_UNCONFIRMED",
                    "message": f"图纸要求 {requirement.get('id', '?')} 状态为 {requirement.get('status')}，需要人工确认。",
                    "evidence": {"text": requirement.get("text")},
                }
            )

    # Blocked case: no cost calculation.
    if blocking_unknowns:
        return {
            "schema": SCHEMA_NAME,
            "tool": TOOL,
            "version": VERSION,
            "case_id": ir.get("case_id", "unknown"),
            "verdict": "blocked",
            "not_a_quote": True,
            "currency": rates.get("currency", "CNY"),
            "calibrated": rates.get("calibration") == "calibrated",
            "quantity": quantity,
            "dfm_issues": dfm_issues,
            "cost": None,
            "assumptions": assumptions,
            "warnings": warnings,
            "blocking_unknowns": blocking_unknowns,
            "calibration_required": rates.get("calibration") != "calibrated",
        }

    r = rates["rates"]

    bbox = geometry["bbox"]
    bbox_dims = [abs(float(bbox["max"][i]) - float(bbox["min"][i])) for i in range(3)]
    stock = ir.get("stock")
    if isinstance(stock, dict) and all(isinstance(stock.get(a), (int, float)) and stock[a] > 0 for a in ("x", "y", "z")):
        stock_x, stock_y, stock_z = float(stock["x"]), float(stock["y"]), float(stock["z"])
        stock_source = stock.get("source", "declared")
        if stock_source != "geometry":
            assumptions.append(f"毛坯按 IR 记录尺寸 {stock_x:g} x {stock_y:g} x {stock_z:g} mm，来源 {stock_source}。")
    else:
        stock_x, stock_y, stock_z = (dim + 2.0 for dim in bbox_dims)
        assumptions.append(
            f"毛坯按包围盒每边加 1 mm 余量估算为 {stock_x:.1f} x {stock_y:.1f} x {stock_z:.1f} mm，需要客户或工艺确认。"
        )

    stock_volume_cm3 = stock_x * stock_y * stock_z / 1000.0
    density = float(material["density_g_cm3"])
    price_per_kg = float(material["price_cny_per_kg"])
    material_cost = stock_volume_cm3 * density / 1000.0 * price_per_kg * float(r["material_waste_factor"])

    volume_mm3 = geometry.get("volume_mm3")
    if isinstance(volume_mm3, (int, float)) and volume_mm3 > 0:
        part_volume_cm3 = float(volume_mm3) / 1000.0
    else:
        part_volume_cm3 = stock_volume_cm3 * 0.5
        assumptions.append("IR 没有零件体积，按毛坯体积 50% 估算去除量，报价偏差可能较大。")

    removed_volume_cm3 = max(stock_volume_cm3 - part_volume_cm3, 0.0)
    removal_rate = float(r["removal_rate_cm3_per_min"])
    machining_minutes = removed_volume_cm3 / removal_rate
    surface_area_mm2 = geometry.get("surface_area_mm2")
    if isinstance(surface_area_mm2, (int, float)) and surface_area_mm2 > 0:
        finish_minutes = float(surface_area_mm2) / 1000.0 * float(r["finishing_minutes_per_1000mm2"])
    else:
        finish_minutes = 0.0
        assumptions.append("IR 没有零件表面积，未计入表面精加工时间。")

    machine_rate_min = float(r["machine_rate_per_hour"]) / 60.0
    machining_cost = (machining_minutes + finish_minutes) * machine_rate_min
    setup_count = int(r["default_setup_count"])
    setup_cost_order = setup_count * float(r["setup_minutes_per_setup"]) * float(r["setup_rate_per_hour"]) / 60.0
    programming_cost_order = float(r["programming_minutes_per_order"]) * float(r["programming_rate_per_hour"]) / 60.0
    if "default_setup_count" in r:
        assumptions.append(f"装夹次数按默认 {setup_count} 次估算，实际以工艺方案为准。")

    overhead_per_part = float(r["handling_per_part"]) + float(r["packaging_per_part"])

    def unit_cost(qty: int) -> float:
        order_amortised = (setup_cost_order + programming_cost_order) / qty
        base = material_cost + machining_cost + order_amortised + overhead_per_part
        return base * (1.0 + float(r["margin_pct"]) / 100.0)

    def unit_range(qty: int) -> tuple[float, float]:
        center = unit_cost(qty)
        spread = float(r["range_spread_pct"]) / 100.0
        return (center * (1.0 - spread), center * (1.0 + spread))

    center_qty = unit_range(quantity)
    low_q, high_q = center_qty

    price_breaks = []
    for qty in sorted(set(qty_breaks + [quantity])):
        if qty <= 0:
            continue
        lo, hi = unit_range(qty)
        price_breaks.append({"quantity": qty, "unit_low": _round(lo), "unit_high": _round(hi)})

    drivers = [
        {
            "name": "材料",
            "amount": _round(material_cost),
            "formula": f"{stock_volume_cm3:.1f} cm3 x {density:g} g/cm3 / 1000 x {price_per_kg:g} 元/kg x {r['material_waste_factor']} 损耗",
        },
        {
            "name": "加工",
            "amount": _round(machining_cost),
            "formula": f"去除量 {removed_volume_cm3:.1f} cm3 / {removal_rate:g} cm3/min = {machining_minutes:.1f} min，精加工 {finish_minutes:.1f} min，机床费率 {r['machine_rate_per_hour']:g} 元/小时",
        },
        {
            "name": "装夹摊销",
            "amount": _round(setup_cost_order / quantity),
            "formula": f"{setup_count} 次 x {r['setup_minutes_per_setup']:g} min x {r['setup_rate_per_hour']:g} 元/小时 / {quantity} 件",
        },
        {
            "name": "编程摊销",
            "amount": _round(programming_cost_order / quantity),
            "formula": f"{r['programming_minutes_per_order']:g} min x {r['programming_rate_per_hour']:g} 元/小时 / {quantity} 件",
        },
        {
            "name": "搬运包装",
            "amount": _round(overhead_per_part),
            "formula": f"{r['handling_per_part']:g} + {r['packaging_per_part']:g} 元/件",
        },
    ]

    has_risk = any(issue["severity"] == "risk" for issue in dfm_issues)
    verdict = "needs_review" if has_risk else "preliminary_range"

    warnings.append("结果为参考区间，不是有约束力的报价。")
    if rates.get("calibration") != "calibrated":
        warnings.append("费率为示例值，尚未按真实车间校准。")
    if assumptions:
        warnings.append("估价包含假设项，请查看 assumptions 列表。")

    return {
        "schema": SCHEMA_NAME,
        "tool": TOOL,
        "version": VERSION,
        "case_id": ir.get("case_id", "unknown"),
        "verdict": verdict,
        "not_a_quote": True,
        "calibrated": rates.get("calibration") == "calibrated",
        "currency": rates.get("currency", "CNY"),
        "quantity": quantity,
        "material": {"key": material_key, "name": material["display_name"]},
        "dfm_issues": dfm_issues,
        "cost": {
            "unit_low": _round(low_q),
            "unit_high": _round(high_q),
            "unit_center": _round(unit_cost(quantity)),
            "drivers": drivers,
            "price_breaks": price_breaks,
        },
        "assumptions": assumptions,
        "warnings": warnings,
        "blocking_unknowns": [],
        "calibration_required": rates.get("calibration") != "calibrated",
        "disclaimer": "Indicative range from a transparent local model. Not a binding quote. Requires human estimator review.",
    }


def _parse_breaks(value: str) -> list[int]:
    result: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        qty = int(part)
        if qty <= 0:
            raise argparse.ArgumentTypeError("quantity breaks must be positive integers")
        result.append(qty)
    if not result:
        raise argparse.ArgumentTypeError("at least one quantity break is required")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Local DFM check and transparent indicative CNC cost range.",
    )
    parser.add_argument("--ir", type=Path, required=True, help="Manufacturing IR JSON file.")
    parser.add_argument("--material", default=None, help="Override material key or alias.")
    parser.add_argument("--quantity", type=int, default=1, help="Target order quantity.")
    parser.add_argument("--qty-breaks", type=_parse_breaks, default=DEFAULT_QTY_BREAKS, help="Comma separated quantity breaks.")
    parser.add_argument("--json", action="store_true", help="Emit JSON (default).")
    args = parser.parse_args(argv)

    if args.quantity <= 0:
        parser.error("--quantity must be positive")

    try:
        ir = json.loads(args.ir.read_text(encoding="utf-8"))
        rates = load_rates()
        if not isinstance(ir, dict):
            raise ValueError("IR root must be a JSON object")
        report = analyze(ir, rates, args.material, args.quantity, args.qty_breaks)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["verdict"] != "blocked" else 2


if __name__ == "__main__":
    sys.exit(main())
