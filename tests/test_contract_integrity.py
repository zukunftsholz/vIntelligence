import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools import vintelligence_mcp, validate


STARTER = Path(__file__).resolve().parents[1] / "templates"
BASE = STARTER / "tokens.dtcg.json"


class ContractIntegrityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.edition = shutil.copytree(STARTER, Path(temp.name) / "edition")
        self.incoming = self.edition / BASE.name
        self.data = json.loads(BASE.read_text(encoding="utf-8"))
        self.ink = self.data["semantic"]["ink"]["primary"]

    def check_both(self, expected):
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8-sig")
        for result in (validate.validate_contract(self.edition), validate.diff_tokens(BASE, self.incoming)):
            self.assertFalse(result["ok"], result)
            self.assertIn(expected, " ".join(result["errors"]))

    def test_mode_specific_cycle_and_mismatched_alias_type(self):
        self.ink["$value"]["dark"] = "{semantic.ink.primary}"
        self.check_both("循环")
        self.ink["$value"]["dark"] = "{primitive.space.md}"
        self.check_both("$type")

    def test_invalid_semantic_values_do_not_skip_contrast(self):
        for value in ("#ffffff", 0, None, "{missing}"):
            with self.subTest(value=value):
                self.ink["$value"]["dark"] = value
                self.check_both("semantic.ink.primary")
        del self.ink["$value"]["dark"]
        self.check_both("dark")

    def test_dangling_contrast_pair_and_nonopaque_text(self):
        self.data["primitive"]["color"]["neutral-900"]["$value"] = "#00000000"
        self.check_both("WCAG")
        del self.data["semantic"]["ink"]["primary"]
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8")
        result = validate.diff_tokens(BASE, self.incoming)
        self.assertIn("semantic.ink.primary", result["removed"])
        self.assertFalse(result["ok"])

    def test_long_chain_and_opposite_mode_edges_are_not_cycles(self):
        colors = self.data["primitive"]["color"]
        for i in range(15):
            colors[str(i)] = {"$value": "{primitive.color.%s}" % (i + 1)}
        colors["15"] = {"$value": {"light": "#111315", "dark": "{primitive.color.16}"}}
        colors["16"] = {"$value": {"light": "{primitive.color.15}", "dark": "#FFFFFFFF"}}
        self.ink["$value"] = "{primitive.color.0}"
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8-sig")
        result = validate.diff_tokens(BASE, self.incoming)
        self.assertTrue(result["ok"], result)
        self.assertEqual([c["mode"] for c in result["contrast_checks"]], ["light", "dark"])
        colors["15"]["$value"]["light"] = "#cccccc"
        self.check_both("WCAG")

    def test_empty_or_malformed_tokens_and_css_name_collision(self):
        for data in ({}, [], {"x": False}, {"x": {"$value": 1, "$type": []}},
                     {"x": {"$type": "color", "$value": "#GGGGGG"}}):
            with self.subTest(data=data):
                self.data = data
                self.check_both("tokens.dtcg.json")
        self.data = {"$type": "number", "a-b": {"$value": 1}, "a": {"b": {"$value": 2}}}
        self.check_both("--a-b")

    def test_explicit_brand_must_be_readable_and_valid(self):
        path = self.edition / "brand.json"
        for data in ({}, {"$spec": validate.SPEC, "assets": {"contrast_pairs": [{"fg": "#abc"}]}}, None):
            if data is None:
                path.unlink()
            else:
                path.write_text(json.dumps(data), encoding="utf-8")
            result = validate.diff_tokens(BASE, BASE, brand_path=path)
            self.assertFalse(result["ok"], result)
            self.assertIn("brand.json", " ".join(result["errors"]))

    def test_parse_failure_is_not_a_bulk_change(self):
        self.incoming.write_text('{"x":1,"x":2}', encoding="utf-8")
        for before, after in ((BASE, self.incoming), (self.incoming, BASE)):
            result = validate.diff_tokens(before, after)
            self.assertFalse(result["ok"])
            self.assertEqual(result["removed"], [])
            self.assertEqual(result["added"], [])

    def test_dimension_and_numeric_values_match_their_types(self):
        for kind, value in (("dimension", "30ms"), ("duration", "30px"), ("number", "{broken"),
                            ("number", True), ("dimension", {"value": "bad", "unit": "px"})):
            with self.subTest(kind=kind, value=value):
                self.data["example"] = {"$type": kind, "$value": value}
                self.check_both("example")
        self.data.pop("example")
        self.data["primitive"]["space"]["md"]["$value"] = {"value": 16, "unit": "px"}
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8")
        self.assertTrue(validate.validate_contract(self.edition, strict=True)["ok"])
        self.data["primitive"]["space"]["bleed"] = {"$value": {"value": 3, "unit": "mm"}}
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8")
        self.assertTrue(validate.validate_contract(self.edition)["ok"])
        self.data["primitive"]["space"].pop("bleed")
        self.data["primitive"]["space"]["md"]["$value"]["value"] = 17
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8")
        self.assertFalse(validate.validate_contract(self.edition)["ok"])

    def test_inherited_type_and_figma_changes_appear_in_diff(self):
        self.data["primitive"]["space"]["$type"] = "duration"
        self.ink["$extensions"]["com.figma"]["collection"] = "Text"
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8")
        changes = {row["token"]: row for row in validate.diff_tokens(BASE, self.incoming)["changed"]}
        self.assertEqual(changes["primitive.space.md"]["old_type"], "dimension")
        self.assertIn("semantic.ink.primary", changes)

    def test_css_modes_comments_case_and_overrides(self):
        path = self.edition / "tokens.css"
        css = path.read_text(encoding="utf-8")
        light = "var(--primitive-color-brand-600)"
        dark = "var(--primitive-color-brand-300)"
        swapped = css.replace(light, "TEMP").replace(dark, light).replace("TEMP", dark)
        for bad in (swapped, css.replace(dark, light, 1),
                    css.replace(light, light.upper()), css + "\n:root { --primitive-space-md: 1px }",
                    "/* " + css[css.index(":root"):] + " */", ""):
            with self.subTest(css=bad[-80:]):
                path.write_text(bad, encoding="utf-8")
                self.assertFalse(validate.validate_contract(self.edition, strict=True)["ok"])
        # Expanded matching alias value is accepted with a warning (fails only under --strict)
        path.write_text(css.replace(light, "#1D4ED8"), encoding="utf-8")
        res_exp = validate.validate_contract(self.edition, strict=False)
        self.assertTrue(res_exp["ok"], res_exp)
        self.assertTrue(any("展开了别名值" in w for w in res_exp["warnings"]))
        self.assertFalse(validate.validate_contract(self.edition, strict=True)["ok"])
        path.write_text(css.replace("#1D4ED8;", "#1d4ed8;").replace(dark, "var( --primitive-color-brand-300 )"),
                        encoding="utf-8-sig")
        self.assertTrue(validate.validate_contract(self.edition, strict=True)["ok"])
        path.unlink()
        self.assertFalse(validate.validate_contract(self.edition, strict=True)["ok"])

    def test_design_pointers_and_undeclared_color(self):
        path = self.edition / "DESIGN.md"
        design = path.read_text(encoding="utf-8")
        for bad in (design.replace("tokens: ./", "tokens: ../"),):
            path.write_text(bad, encoding="utf-8")
            self.assertFalse(validate.validate_contract(self.edition)["ok"])
        for note in ("\n辅助色#abcdef用于副标题", "\n透明色#abcdef80用于边框"):
            path.write_text(design + note, encoding="utf-8")
            res_note = validate.validate_contract(self.edition, strict=False)
            self.assertTrue(res_note["ok"], res_note)
            self.assertTrue(any("未在 tokens.dtcg.json 声明" in w for w in res_note["warnings"]))
            self.assertFalse(validate.validate_contract(self.edition, strict=True)["ok"])
        (self.edition / "components.manifest.json").unlink()
        path.write_text(design, encoding="utf-8")
        self.assertFalse(validate.validate_contract(self.edition)["ok"])
        path.write_text(design.replace("components_manifest: ./components.manifest.json\n", ""), encoding="utf-8")
        self.assertTrue(validate.validate_contract(self.edition, strict=True)["ok"])

    def test_component_layout_variants_and_semantic_bindings(self):
        path = self.edition / "components.manifest.json"
        original = path.read_text(encoding="utf-8")
        for old, new in (("./tokens.dtcg.json", "./wrong.json"), ("vertical", "diagonal"),
                         ("{primitive.space.sm}", "{primitive.missing}"),
                         ("{primitive.space.md}", "{semantic.ink.primary}"),
                         ("{semantic.ink.primary}", "{primitive.color.neutral-0}"),
                         ("{semantic.ink.primary}", "semantic.ink.primary"),
                         ('"{primitive.radius.md}"', '42'), ('"outlined"', '"default"')):
            with self.subTest(new=new):
                path.write_text(original.replace(old, new), encoding="utf-8")
                result = validate.validate_contract(self.edition)
                self.assertFalse(result["ok"], result)
                self.assertIn(path.name, " ".join(result["errors"]))
        # Omitted tokens_ref, omitted layout, and literal dimension padding warn rather than block
        relaxed = json.loads(original)
        relaxed.pop("tokens_ref", None)
        relaxed["components"][0]["layout"] = {"mode": "grid", "padding": "16px"}
        path.write_text(json.dumps(relaxed), encoding="utf-8")
        res_rel = validate.validate_contract(self.edition, strict=False)
        self.assertTrue(res_rel["ok"], res_rel)
        self.assertTrue(any("tokens_ref" in w for w in res_rel["warnings"]))
        self.assertTrue(any("字面量尺寸" in w for w in res_rel["warnings"]))
        self.assertFalse(validate.validate_contract(self.edition, strict=True)["ok"])
        # Asymmetric non-contrast mode token warns instead of failing non-strict
        self.data["semantic"]["brand"]["accent"]["$value"] = {"light": "{primitive.color.brand-600}"}
        self.incoming.write_text(json.dumps(self.data), encoding="utf-8")
        res_asym = validate.diff_tokens(BASE, self.incoming)
        self.assertTrue(res_asym["ok"], res_asym)
        self.assertTrue(any("模式键不对称" in w for w in res_asym["warnings"]))

    def test_bad_manifest_and_encoding_return_mcp_diagnostics(self):
        path = self.edition / "components.manifest.json"
        for content in (b'[]', b'{"components": null}', b'{"components": [1]}', b'{"components":[{"tokens":1}]}'):
            path.write_bytes(content)
            response = vintelligence_mcp.call("vintelligence_check_contract", {"edition": str(self.edition)})
            self.assertTrue(response["isError"])
            self.assertIn(path.name, json.loads(response["content"][0]["text"])["errors"][0])
        (self.edition / "DESIGN.md").write_bytes(b'\xff')
        self.assertIn("DESIGN.md", " ".join(validate.validate_contract(self.edition)["errors"]))
