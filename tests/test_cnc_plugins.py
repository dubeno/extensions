import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = {
    "ir": REPO_ROOT / "plugins" / "cnc-ir" / "scripts" / "mfg_ir.py",
    "feeds": REPO_ROOT / "plugins" / "cnc-feeds" / "scripts" / "feeds.py",
    "verify": REPO_ROOT / "plugins" / "cnc-verify" / "scripts" / "verify_gcode.py",
    "compare": REPO_ROOT / "plugins" / "cnc-verify" / "scripts" / "compare_geometry.py",
    "quote": REPO_ROOT / "plugins" / "cnc-quote" / "scripts" / "quote.py",
}
PROFILE = REPO_ROOT / "plugins" / "cnc-verify" / "data" / "machine_profile.example.json"


def run(script_key, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS[script_key]), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def ready_ir():
    return {
        "ir_version": "0.1.0",
        "case_id": "case_test",
        "sources": [
            {
                "role": "step",
                "file": "input/part.step",
                "sha256": "a" * 64,
                "format": "step",
                "status": "parsed",
            }
        ],
        "units": {"length": "mm", "source": "declared"},
        "coordinate_system": {"name": "WCS", "origin": None, "axes": None, "source": "unknown"},
        "material": {"spec": "Al6061-T6", "source": "process_sheet"},
        "stock": {"x": 102.0, "y": 82.0, "z": 22.0, "source": "geometry"},
        "geometry": {
            "bbox": {"min": [0.0, 0.0, 0.0], "max": [100.0, 80.0, 20.0]},
            "volume_mm3": 60000.0,
            "surface_area_mm2": 30000.0,
            "face_count": 26,
            "solid_count": 1,
            "min_wall_mm": 3.0,
            "min_internal_radius_mm": 4.0,
            "source": "cad-mcp-server",
        },
        "features": [
            {
                "id": "F-001",
                "type": "through_hole",
                "parameters": {"diameter_mm": 6.0, "depth_mm": 20.0, "edge_distance_mm": 4.0},
                "faces": ["F17"],
                "status": "confirmed",
                "source": "geometry",
            }
        ],
        "requirements": [],
        "unknowns": [],
        "conflicts": [],
        "machine": None,
        "tools": [],
        "provenance": {
            "parser": "test",
            "parser_version": "0.1.0",
            "source_sha256": {"input/part.step": "a" * 64},
        },
    }


class FeedsTests(unittest.TestCase):
    def test_material_list(self):
        result = run("feeds", "--list-materials")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        keys = {item["key"] for item in payload["materials"]}
        self.assertIn("al6061-t6", keys)

    def test_clamps_are_reported(self):
        result = run(
            "feeds",
            "--material", "al6061-t6",
            "--diameter", "10",
            "--flutes", "3",
            "--ae", "2",
            "--ap", "2",
            "--stickout", "40",
            "--rpm-max", "4000",
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        limits = {item["limit"] for item in payload["limits_applied"]}
        self.assertIn("spindle_rpm", limits)
        self.assertGreater(payload["results"]["feed_mm_min"], 0)
        self.assertGreater(payload["results"]["tool_deflection_um"], 0)

    def test_unknown_material_fails(self):
        result = run("feeds", "--material", "unobtainium", "--diameter", "10", "--flutes", "3")
        self.assertEqual(result.returncode, 2)


class IrAndQuoteTests(unittest.TestCase):
    def test_validate_ready_ir(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ir.json"
            path.write_text(json.dumps(ready_ir()), encoding="utf-8")
            result = run("ir", "validate", path)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertTrue(json.loads(result.stdout)["ready"])

    def test_validate_missing_material_not_ready(self):
        ir = ready_ir()
        ir["material"] = {"spec": None, "source": "unknown"}
        ir["unknowns"] = [
            {"id": "U-001", "field": "material.spec", "reason": "missing", "blocking": True}
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ir.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run("ir", "validate", path)
            self.assertEqual(result.returncode, 2, result.stdout)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["valid"])
            self.assertFalse(payload["ready"])

    def test_validate_detects_hash_mismatch(self):
        ir = ready_ir()
        ir["provenance"]["source_sha256"]["input/part.step"] = "b" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ir.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run("ir", "validate", path)
            self.assertEqual(result.returncode, 1)

    def test_quote_produces_range_and_dfm(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ir.json"
            path.write_text(json.dumps(ready_ir()), encoding="utf-8")
            result = run("quote", "--ir", path, "--material", "al6061-t6", "--quantity", "10")
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["verdict"], "preliminary_range")
            self.assertTrue(payload["not_a_quote"])
            self.assertLess(payload["cost"]["unit_low"], payload["cost"]["unit_high"])
            rules = {issue["rule"] for issue in payload["dfm_issues"]}
            self.assertIn("HOLE_NEAR_EDGE", rules)
            breaks = {item["quantity"] for item in payload["cost"]["price_breaks"]}
            self.assertIn(10, breaks)

    def test_quote_blocked_without_material(self):
        ir = ready_ir()
        ir["material"] = {"spec": None, "source": "unknown"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ir.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            result = run("quote", "--ir", path)
            self.assertEqual(result.returncode, 2)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["verdict"], "blocked")
            self.assertIsNone(payload["cost"])


class GcodeVerificationTests(unittest.TestCase):
    def _verify(self, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "part.nc"
            path.write_text(text, encoding="utf-8")
            result = run("verify", path, "--profile", PROFILE)
            return result.returncode, json.loads(result.stdout)

    def test_clean_program_passes(self):
        code = "\n".join(
            [
                "G21 G90 G17",
                "G0 Z20.0",
                "S8000 M3",
                "G0 X10.0 Y10.0 Z5.0",
                "G1 Z-1.0 F200",
                "G1 X60.0 Y10.0 F800",
                "G1 X60.0 Y40.0",
                "G0 Z20.0",
                "M5",
                "M30",
            ]
        )
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 0, payload)
        self.assertEqual(payload["verdict"], "PASS")

    def test_arc_extrema_overtravel_detected(self):
        code = "\n".join(
            [
                "G21 G90 G17",
                "G0 Z20.0",
                "S8000 M3",
                "G0 X100.0 Y400.0 Z5.0",
                "G1 Z-1.0 F200",
                "G3 X80.0 Y400.0 I-10.0 J0.0 F500",
                "G0 Z20.0",
                "M5",
                "M30",
            ]
        )
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("TRAVEL_LIMIT", rules)

    def test_hazard_batch_fails(self):
        cases = {
            "RAPID_INTO_STOCK": "G21 G90 G0 Z20\nG0 X10 Y10\nG0 Z-5\nM30\n",
            "MISSING_FEED": "G21 G90 G0 Z20\nS8000 M3\nG1 X10 Y10 Z0\nM30\n",
            "SPINDLE_OFF_WHILE_CUTTING": "G21 G90 G0 Z20\nG1 X10 Y10 Z0 F200\nM30\n",
            "TOOL_CHANGE_SPINDLE_RUNNING": "G21 G90 G0 Z20\nS8000 M3\nM6 T2\nM5\nM30\n",
            "FEED_LIMIT": "G21 G90 G0 Z20\nS8000 M3\nG1 X10 Y10 Z0 F99999\nM5\nM30\n",
            "SPINDLE_LIMIT": "G21 G90 G0 Z20\nS99999 M3\nM5\nM30\n",
            "UNKNOWN_GCODE": "G21 G90 G0 Z20\nG77 X10\nM30\n",
            "UNKNOWN_MCODE": "G21 G90 G0 Z20\nM99\nM30\n",
        }
        for expected_rule, code in cases.items():
            with self.subTest(rule=expected_rule):
                code_result, payload = self._verify(code)
                self.assertEqual(code_result, 1, payload)
                rules = {item["rule"] for item in payload["errors"]}
                self.assertIn(expected_rule, rules)

    def test_macro_variable_fails_closed(self):
        code = "\n".join(
            [
                "G21 G90 G0 Z20",
                "#1=50",
                "G0 X#1 Y20",
                "M30",
            ]
        )
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        self.assertEqual(payload["verdict"], "FAIL")
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("MACRO_OR_EXPRESSION_UNSUPPORTED", rules)
        self.assertTrue(payload["strict_lexical_guard"])

    def test_macro_inline_expression_fails_closed(self):
        code = "\n".join(
            [
                "G21 G91 G0 Z20",
                "G0 X[#1+#2] Y20",
                "M30",
            ]
        )
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("MACRO_OR_EXPRESSION_UNSUPPORTED", rules)

    def test_inline_comment_preserves_trailing_code(self):
        code = "\n".join(
            [
                "G21 G90 G0 Z20",
                "(move) G0 X40. Y40. Z-2.",
                "M30",
            ]
        )
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("RAPID_INTO_STOCK", rules)
        points = [item.get("point") for item in payload["errors"] if item["rule"] == "RAPID_INTO_STOCK"]
        self.assertTrue(any(p and abs(p[0] - 40.0) < 1e-6 and abs(p[1] - 40.0) < 1e-6 for p in points), points)

    def test_comments_between_words_still_parse(self):
        code = "\n".join(
            [
                "(setup) G21 G90 G0 Z20",
                "G0 X10 (travel) Y10 Z5",
                "S8000 M3",
                "G1 Z-1.0 F200",
                "G1 X60.0 Y10.0 F800",
                "G0 Z20.0",
                "M5",
                "M30",
            ]
        )
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 0, payload)
        self.assertEqual(payload["verdict"], "PASS")
        self.assertFalse(any(item["rule"] == "UNPARSED_TOKEN" for item in payload["errors"]))

    def test_unknown_address_fails_closed(self):
        code = "G21 G90 G0 Z20\nG1 X10 Q5 F200\nM30\n"
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("UNSUPPORTED_ADDRESS", rules)

    def test_non_integer_gcode_fails_closed(self):
        code = "G21 G90.1 G0 Z20\nM30\n"
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("INVALID_CODE_FORMAT", rules)

    def test_unbalanced_comment_fails_closed(self):
        code = "G21 G90 G0 Z20\nG0 X10 (oops Y10\nM30\n"
        code_result, payload = self._verify(code)
        self.assertEqual(code_result, 1, payload)
        rules = {item["rule"] for item in payload["errors"]}
        self.assertIn("UNBALANCED_COMMENT", rules)

    def test_compare_without_boolean_is_unknown(self):
        def tetra(path: Path, dx: float = 0.0) -> None:
            verts = [
                (0.0, 0.0, 0.0),
                (10.0, 0.0, 0.0),
                (0.0, 10.0, 0.0),
                (0.0, 0.0, 10.0),
            ]
            faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
            lines = ["solid t"]
            for a, b, c in faces:
                lines.append("facet normal 0 0 0")
                lines.append("outer loop")
                for idx in (a, b, c):
                    x, y, z = verts[idx]
                    lines.append(f"vertex {x + dx} {y} {z}")
                lines.append("endloop")
                lines.append("endfacet")
            lines.append("endsolid t")
            path.write_text("\n".join(lines), encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.stl"
            simulated = Path(tmp) / "sim.stl"
            tetra(target)
            tetra(simulated, dx=0.01)
            result = run("compare", "--target", target, "--simulated", simulated, "--skip-boolean")
            self.assertEqual(result.returncode, 3, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["verdict"], "UNKNOWN")
            self.assertEqual(payload["layers"]["boolean_volume"]["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
