#!/usr/bin/env python3
"""Zero-dependency Fanuc-style G-code static verifier for Snail Agent CNC workflows.

Checks travel limits including G17 arc extrema, feed and spindle state, tool
changes while the spindle runs, rapid moves into stock or below clearance,
and unknown G-codes. Static checks only: no holder, fixture, or acceleration
model.

Exit codes:
  0  static checks PASS
  1  static checks FAIL
  2  input or profile error
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

TOOL = "verify_gcode.py"
VERSION = "0.2.0"
SCHEMA_NAME = "snail.gcode_static_check.v1"

WORD_RE = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
COMMENT_GROUP_RE = re.compile(r"\([^()]*\)")
SUPPORTED_ADDRESS = set("GMXYZIJKRSFTNOHDPL")
MACRO_MARKERS = ("#", "=", "[", "]", "*", "/")

SUPPORTED_G = {
    0, 1, 2, 3, 4, 17, 18, 19, 20, 21, 28, 40, 43, 49, 54, 55, 56, 57, 58, 59,
    70, 80, 90, 91, 94, 98, 99,
}
UNSUPPORTED_G_HINTS = {
    28: "G28 回零需人工确认坐标系",
    43: "G43 刀具长度补偿未计入本静态检查的 Z 坐标",
    53: "G53 机床坐标系移动未建模",
}
SUPPORTED_M = {0, 1, 2, 3, 4, 5, 6, 8, 9, 30}
CUTTING_G = {1, 2, 3}


def _strip_comments(line: str) -> tuple[str, str | None]:
    """Strip semicolon and parenthesized comments, preserving code on the same line.

    Returns (code, error_rule). Unbalanced parentheses are fail-closed instead of
    silently truncating the rest of the line.
    """
    semi = line.find(";")
    if semi != -1:
        line = line[:semi]
    while "(" in line or ")" in line:
        if "(" not in line or ")" not in line:
            return "", "UNBALANCED_COMMENT"
        stripped = COMMENT_GROUP_RE.sub(" ", line)
        if stripped == line:
            return "", "UNBALANCED_COMMENT"
        line = stripped
    return line.strip(), None


def _parse_line(code: str) -> tuple[list[tuple[str, float]] | None, str | None]:
    """Strictly tokenize a comment-free line.

    Returns (words, error_rule). Any leftover character, unsupported address
    letter, macro variable, or expression is rejected instead of being ignored.
    """
    upper = code.upper()
    for marker in MACRO_MARKERS:
        if marker in upper:
            return None, "MACRO_OR_EXPRESSION_UNSUPPORTED"
    words: list[tuple[str, float]] = []
    pos = 0
    length = len(upper)
    while pos < length:
        if upper[pos].isspace():
            pos += 1
            continue
        match = WORD_RE.match(upper, pos)
        if match is None:
            return None, "UNPARSED_TOKEN"
        letter = match.group(1)
        if letter not in SUPPORTED_ADDRESS:
            return None, "UNSUPPORTED_ADDRESS"
        words.append((letter, float(match.group(2))))
        pos = match.end()
    return words, None


def _load_profile(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("travel", "max_feed_mm_min", "max_spindle_rpm", "safe_z_mm"):
        if key not in data:
            raise ValueError(f"profile missing required field: {key}")
    travel = data["travel"]
    for key in ("x_min", "x_max", "y_min", "y_max", "z_min", "z_max"):
        if key not in travel:
            raise ValueError(f"profile.travel missing required field: {key}")
    return data


def _arc_extrema(
    plane: str,
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    center: tuple[float, float, float],
    clockwise: bool,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    if plane != "G17":
        return (
            tuple(min(a, b) for a, b in zip(start, end)),
            tuple(max(a, b) for a, b in zip(start, end)),
        )
    sx, sy = start[0], start[1]
    ex, ey = end[0], end[1]
    cx, cy = center[0], center[1]
    radius = math.hypot(sx - cx, sy - cy)
    start_angle = math.atan2(sy - cy, sx - cx)
    end_angle = math.atan2(ey - cy, ex - cx)

    if math.isclose(sx, ex, abs_tol=1e-9) and math.isclose(sy, ey, abs_tol=1e-9):
        sweep = 2.0 * math.pi if not clockwise else -2.0 * math.pi
    elif clockwise:
        sweep = end_angle - start_angle
        while sweep >= 0:
            sweep -= 2.0 * math.pi
    else:
        sweep = end_angle - start_angle
        while sweep <= 0:
            sweep += 2.0 * math.pi

    candidates = [start, end]
    for angle in (0.0, math.pi / 2.0, math.pi, 3.0 * math.pi / 2.0):
        if sweep > 0:
            forward = (angle - start_angle) % (2.0 * math.pi)
            inside = forward <= sweep + 1e-9
        else:
            forward = (start_angle - angle) % (2.0 * math.pi)
            inside = forward <= (-sweep) + 1e-9
        if inside:
            candidates.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle), start[2]))

    xs = [p[0] for p in candidates]
    ys = [p[1] for p in candidates]
    zs = [p[2] for p in candidates]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def verify(gcode_path: Path, profile: dict[str, Any]) -> dict[str, Any]:
    lines = gcode_path.read_text(encoding="utf-8", errors="replace").splitlines()
    travel = profile["travel"]
    stock = profile.get("stock")
    clearance = float(profile.get("rapid_clearance_mm", 5.0))
    safe_z = float(profile.get("safe_z_mm", 20.0))
    disabled = set(profile.get("disabled_checks", []))
    max_feed = float(profile["max_feed_mm_min"])
    min_feed = float(profile.get("min_cutting_feed_mm_min", 0.0))
    max_spindle = float(profile["max_spindle_rpm"])

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    disabled_notes: list[str] = []

    settings = {
        "motion": None,
        "plane": "G17",
        "absolute": True,
        "feed": None,
        "spindle": 0.0,
        "spindle_on": False,
        "tool": None,
    }
    pos = (0.0, 0.0, 0.0)
    cutting_moves = 0
    rapid_moves = 0

    def error(rule: str, line_no: int, message: str, **extra: Any) -> None:
        entry = {"rule": rule, "line": line_no, "message": message}
        entry.update(extra)
        errors.append(entry)

    def warn(rule: str, line_no: int, message: str, **extra: Any) -> None:
        entry = {"rule": rule, "line": line_no, "message": message}
        entry.update(extra)
        warnings.append(entry)

    def in_stock(point: tuple[float, float, float]) -> bool:
        if not stock:
            return False
        return (
            stock["x_min"] <= point[0] <= stock["x_max"]
            and stock["y_min"] <= point[1] <= stock["y_max"]
            and stock["z_min"] <= point[2] <= stock["z_max"]
        )

    def check_bounds(line_no: int, low: tuple[float, float, float], high: tuple[float, float, float]) -> None:
        names = ["X", "Y", "Z"]
        for idx, axis in enumerate(names):
            lo = travel[f"{axis.lower()}_min"]
            hi = travel[f"{axis.lower()}_max"]
            if low[idx] < lo - 1e-9 or high[idx] > hi + 1e-9:
                if "travel" in disabled:
                    disabled_notes.append(f"line {line_no}: travel check disabled")
                else:
                    error(
                        "TRAVEL_LIMIT",
                        line_no,
                        f"{axis} 轴超出行程：当前范围 {low[idx]:.3f} 到 {high[idx]:.3f}，机床允许 {lo} 到 {hi}",
                        axis=axis,
                        low=low[idx],
                        high=high[idx],
                    )

    for line_no, raw in enumerate(lines, start=1):
        code, comment_error = _strip_comments(raw)
        if comment_error is not None:
            error(comment_error, line_no, "括号注释未闭合或嵌套，拒绝解析该行")
            continue
        if not code or code.startswith("%"):
            continue
        words, token_error = _parse_line(code)
        if token_error is not None:
            message = {
                "MACRO_OR_EXPRESSION_UNSUPPORTED": "检测到宏变量或表达式，静态检查器无法安全计算该行坐标，必须拦截",
                "UNPARSED_TOKEN": "检测到无法解析的字符，静态检查器拒绝静默忽略该行",
                "UNSUPPORTED_ADDRESS": "检测到不支持的地址字，静态检查器拒绝忽略该行",
            }[token_error]
            error(token_error, line_no, f"{message}: {code.strip()[:80]}")
            continue
        if not words:
            continue

        for letter, value in words:
            if letter in {"G", "M"} and abs(value - round(value)) > 1e-9:
                error(
                    "INVALID_CODE_FORMAT",
                    line_no,
                    f"非整数 {letter}{value:g} 代码无法安全映射，拒绝对该行求值",
                )
                words = None
                break
        if words is None:
            continue

        g_values = [int(round(v)) for k, v in words if k == "G"]
        m_values = [int(round(v)) for k, v in words if k == "M"]
        axis = {k: v for k, v in words if k in {"X", "Y", "Z", "I", "J", "K"}}

        unknown_g = [g for g in g_values if g not in SUPPORTED_G]
        for g in unknown_g:
            if g in UNSUPPORTED_G_HINTS:
                warn("UNSUPPORTED_GCODE", line_no, f"G{g}: {UNSUPPORTED_G_HINTS[g]}，该行坐标可能未准确计算")
            else:
                error("UNKNOWN_GCODE", line_no, f"未知或未支持的 G 代码 G{g}，可能改变模态状态")
        if any(g in (20, 21) for g in g_values):
            warn("UNIT_MODE", line_no, "程序包含单位切换 G20/G21，本检查按毫米配置文件计算")

        for g in g_values:
            if g in (0, 1, 2, 3):
                settings["motion"] = g
            elif g in (17, 18, 19):
                settings["plane"] = f"G{g}"
            elif g == 90:
                settings["absolute"] = True
            elif g == 91:
                settings["absolute"] = False

        for m in m_values:
            if m not in SUPPORTED_M:
                error("UNKNOWN_MCODE", line_no, f"未支持的 M 代码 M{m}，可能改变机床状态")
            if m in (3, 4):
                settings["spindle_on"] = True
            elif m == 5:
                settings["spindle_on"] = False
            elif m == 6:
                if settings["spindle_on"]:
                    error("TOOL_CHANGE_SPINDLE_RUNNING", line_no, "主轴仍在旋转时执行换刀 M6")
                settings["tool"] = None
                settings["spindle_on"] = False
            elif m in (0, 1, 2, 30):
                settings["spindle_on"] = False

        if "S" in dict(words):
            spindle = dict(words)["S"]
            settings["spindle"] = spindle
            if spindle > max_spindle:
                error(
                    "SPINDLE_LIMIT",
                    line_no,
                    f"主轴转速 S{spindle:g} 超过上限 {max_spindle:g}",
                    requested=spindle,
                    limit=max_spindle,
                )
        if "F" in dict(words):
            settings["feed"] = dict(words)["F"]
            if settings["feed"] > max_feed:
                error(
                    "FEED_LIMIT",
                    line_no,
                    f"进给 F{settings['feed']:g} 超过上限 {max_feed:g}",
                    requested=settings["feed"],
                    limit=max_feed,
                )

        if "T" in dict(words):
            if settings["spindle_on"]:
                error("TOOL_SELECT_SPINDLE_RUNNING", line_no, "主轴旋转时选择刀具 T")
            settings["tool"] = dict(words)["T"]

        if "G" not in {k for k, _ in words} and not any(k in axis for k in ("X", "Y", "Z")):
            # Non-motion commands such as F, S, T, M only.
            continue
        if settings["motion"] is None:
            continue
        if not any(k in axis for k in ("X", "Y", "Z")) and settings["motion"] != 0:
            continue

        start = pos
        if settings["absolute"]:
            end = (
                axis.get("X", start[0]),
                axis.get("Y", start[1]),
                axis.get("Z", start[2]),
            )
        else:
            end = (
                start[0] + axis.get("X", 0.0),
                start[1] + axis.get("Y", 0.0),
                start[2] + axis.get("Z", 0.0),
            )

        motion = settings["motion"]
        if motion == 0:
            rapid_moves += 1
            if "rapid_clearance" not in disabled:
                if stock and in_stock(end):
                    error(
                        "RAPID_INTO_STOCK",
                        line_no,
                        f"快移终点 ({end[0]:.3f}, {end[1]:.3f}, {end[2]:.3f}) 落在毛坯内部",
                        point=list(end),
                    )
                elif stock:
                    stock_top = stock["z_max"]
                    in_xy = (
                        stock["x_min"] - clearance <= end[0] <= stock["x_max"] + clearance
                        and stock["y_min"] - clearance <= end[1] <= stock["y_max"] + clearance
                    )
                    if in_xy and end[2] < stock_top + clearance:
                        error(
                            "RAPID_BELOW_CLEARANCE",
                            line_no,
                            f"快移位于毛坯 XY 区域上方但 Z={end[2]:.3f} 低于安全高度 {stock_top + clearance:.3f}",
                            point=list(end),
                        )
            check_bounds(line_no, tuple(min(a, b) for a, b in zip(start, end)), tuple(max(a, b) for a, b in zip(start, end)))
            pos = end
            continue

        cutting_moves += 1
        if settings["feed"] is None:
            error("MISSING_FEED", line_no, "切削移动前没有设置进给率 F")
        elif settings["feed"] < min_feed:
            error(
                "FEED_TOO_LOW",
                line_no,
                f"进给 F{settings['feed']:g} 低于最小值 {min_feed:g}",
            )
        if not settings["spindle_on"]:
            error("SPINDLE_OFF_WHILE_CUTTING", line_no, "切削移动时主轴未开启")
        elif settings["spindle"] <= 0:
            error("SPINDLE_SPEED_MISSING", line_no, "主轴已开启但未设置正的 S 转速")

        if motion in (2, 3):
            clockwise = motion == 2
            plane = settings["plane"]
            if plane == "G17":
                center = (
                    start[0] + axis.get("I", 0.0),
                    start[1] + axis.get("J", 0.0),
                    start[2],
                )
                r_start = math.hypot(start[0] - center[0], start[1] - center[1])
                r_end = math.hypot(end[0] - center[0], end[1] - center[1])
                if r_start <= 1e-9:
                    error("ARC_ZERO_RADIUS", line_no, "圆弧半径为 0")
                elif abs(r_start - r_end) > 0.02:
                    error(
                        "ARC_RADIUS_MISMATCH",
                        line_no,
                        f"圆弧起点半径 {r_start:.4f} 与终点半径 {r_end:.4f} 不一致",
                    )
                low, high = _arc_extrema(plane, start, end, center, clockwise)
            else:
                warn("ARC_PLANE_ENDPOINTS_ONLY", line_no, f"{plane} 圆弧只检查起终点，未计算极值")
                low = tuple(min(a, b) for a, b in zip(start, end))
                high = tuple(max(a, b) for a, b in zip(start, end))
            check_bounds(line_no, low, high)
        else:
            check_bounds(line_no, tuple(min(a, b) for a, b in zip(start, end)), tuple(max(a, b) for a, b in zip(start, end)))

        if stock and in_stock(end) is False:
            pass
        pos = end

    if cutting_moves == 0:
        warnings.append({"rule": "NO_CUTTING_MOVES", "line": 0, "message": "程序中没有检测到切削移动"})
    if settings["spindle_on"]:
        warnings.append({"rule": "SPINDLE_STILL_ON", "line": len(lines), "message": "程序结束但主轴仍处于开启状态"})
    for note in disabled_notes:
        warnings.append({"rule": "CHECK_DISABLED", "line": 0, "message": note})

    verdict = "FAIL" if errors else "PASS"
    return {
        "schema": SCHEMA_NAME,
        "tool": TOOL,
        "version": VERSION,
        "file": str(gcode_path),
        "lines": len(lines),
        "profile": profile.get("name", "unknown"),
        "checks_disabled": sorted(disabled),
        "strict_lexical_guard": True,
        "verdict": verdict,
        "errors": errors,
        "warnings": warnings,
        "stats": {
            "cutting_moves": cutting_moves,
            "rapid_moves": rapid_moves,
            "final_position": list(pos),
        },
        "not_a_certification": True,
        "human_approval_required": True,
        "limits": [
            "Fanuc-style subset only; zero work offset assumed.",
            "Macro variables, expressions, arithmetic, and unsupported address words are rejected fail-closed.",
            "Parenthesized comments are stripped anywhere on the line without discarding trailing code.",
            "No holder, fixture, or acceleration collision model; rapid paths are checked at endpoints only.",
            "Static checks only; run stock simulation, cncgate cross-check, and geometry comparison separately.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Zero-dependency Fanuc-style G-code static verifier.",
    )
    parser.add_argument("gcode", type=Path, help="Path to .nc / .tap / .gcode file.")
    parser.add_argument(
        "--profile",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "data" / "machine_profile.example.json",
        help="Path to machine profile JSON.",
    )
    parser.add_argument("--format", choices=["json"], default="json")
    parser.add_argument("--output", type=Path, default=None, help="Write JSON report to a file.")
    args = parser.parse_args(argv)

    try:
        if not args.gcode.is_file():
            raise FileNotFoundError(f"G-code file not found: {args.gcode}")
        profile = _load_profile(args.profile)
        report = verify(args.gcode, profile)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2

    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
