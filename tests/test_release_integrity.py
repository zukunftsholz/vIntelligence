import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import dam, vintelligence_mcp, triage, validate
from test_validate_and_gates import minimal_design_brand


ROOT = Path(__file__).resolve().parents[1]


class ReleaseIntegrityTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "brand.json"
        self.data = minimal_design_brand("pilot")
        self.meta = self.data["meta"]
        self.meta["steward"] = "Reviewer"
        self.licenses = dict(marks="restricted", content="CC-BY-4.0 + TASL", fonts="OFL-1.1", code_tokens="MIT")
        self.data["governance"] = dict(assets_license=self.licenses, trademark="restricted", accessibility_floor="WCAG 2.2 AA")

    def gate(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8-sig")
        return triage.gate_problems(self.path)

    def test_release_requires_marks_and_warns_on_partial_or_string_license(self):
        self.assertTrue(validate.validate_brand(self.data, strict=True)["ok"])
        # Missing/blank marks is still a hard error without --strict
        self.data["governance"]["assets_license"] = dict(self.licenses, marks="  ")
        self.assertIn("assets_license.marks", " ".join(self.gate()))
        # Missing content/fonts/code_tokens warn (pass non-strict, fail --strict)
        for slot in ("content", "fonts", "code_tokens"):
            with self.subTest(slot=slot):
                self.data["governance"]["assets_license"] = dict(self.licenses, **{slot: "  "})
                res = validate.validate_brand(self.data, strict=False)
                self.assertTrue(res["ok"], res)
                self.assertTrue(any("assets_license." + slot in w for w in res["warnings"]))
                self.assertFalse(validate.validate_brand(self.data, strict=True)["ok"])
        # String summary is accepted with warning unless it mislicenses restricted marks
        self.data["governance"]["assets_license"] = "all rights reserved"
        res_str = validate.validate_brand(self.data, strict=False)
        self.assertTrue(res_str["ok"], res_str)
        self.assertTrue(res_str["warnings"])
        self.assertFalse(validate.validate_brand(self.data, strict=True)["ok"])
        self.data["governance"]["assets_license"] = "商标适用 CC BY 4.0"
        self.assertFalse(validate.validate_brand(self.data, strict=False)["ok"])
        # Invalid container type and missing license under --strict still fail
        for invalid in ([], 123):
            self.data["governance"]["assets_license"] = invalid
            self.assertFalse(validate.validate_brand(self.data)["ok"])
        self.data["governance"]["assets_license"] = None
        self.assertTrue(validate.validate_brand(self.data, strict=False)["ok"])
        self.assertFalse(validate.validate_brand(self.data, strict=True)["ok"])
        # Empty/null optional dark_hex is tolerated; invalid non-empty dark_hex still errors
        self.data["governance"]["assets_license"] = self.licenses
        self.data["assets"]["colors"][0]["dark_hex"] = ""
        self.assertTrue(validate.validate_brand(self.data, strict=True)["ok"])
        self.data["assets"]["colors"][0]["dark_hex"] = None
        self.assertTrue(validate.validate_brand(self.data, strict=True)["ok"])
        self.data["assets"]["colors"][0]["dark_hex"] = "not-a-hex"
        self.assertFalse(validate.validate_brand(self.data)["ok"])
        self.data["assets"]["colors"][0].pop("dark_hex", None)
        self.meta["lifecycle_state"] = "candidate"
        self.data["governance"]["assets_license"] = {"marks": ""}
        self.assertFalse(validate.validate_brand(self.data, release_check=True)["ok"])

    def test_signatures_by_scale_ignore_blank_and_date_only(self):
        self.meta.update(steward=" ", signed_by={"designer": " ", "date": "2026-01-01"})
        self.assertFalse(validate.validate_brand(self.data)["ok"])
        self.meta["signed_by"] = "Reviewer"
        self.assertEqual(self.gate(), [])
        self.data["architecture"]["entities"] = [dict(id="main", relation="master", inherits="full",
                                                      type="root", naming="X", approval="steward")]
        for scale in ("club", "community", "org"):
            self.meta.update(org_scale=scale, lifecycle_state="active", signed_by={"designer": "D"})
            self.assertEqual(not self.gate(), scale == "club")
            self.meta["signed_by"]["brand_owner"] = "O"
            self.assertEqual(self.gate(), [])
        self.meta.update(lifecycle_state="pilot", signed_by={}, steward="Reviewer")
        self.assertEqual(self.gate(), [])

    def test_draft_architecture_does_not_block_design_or_triage(self):
        for stage in ("candidate", "seed"):
            self.meta.update(lifecycle_state=stage, org_scale="community", steward="")
            self.data["architecture"]["entities"] = [{"id": "guest", "relation": "affiliated"}]
            self.assertTrue(validate.validate_brand(self.data, strict=True)["ok"])
            self.assertEqual(self.gate(), [])
            self.data["architecture"].clear()
            self.assertEqual(self.gate(), [])
            self.assertFalse(validate.validate_brand(self.data, release_check=True)["ok"])

    def test_release_rejects_invalid_entity_inheritance_and_blank_review(self):
        root = dict(id="main", relation="master", inherits="full", type="root", naming="X", approval="steward")
        self.data["architecture"]["entities"] = [root, dict(root, id="a", relation="cobrand", lockup="side"),
                                                 dict(root, id="b", relation="community-open", open_asset="other")]
        self.data["assets"]["logos"] = [dict(origin="ai_svg", file="mark.svg", reviewed_by=" ")]
        errors = " ".join(validate.validate_brand(self.data)["errors"])
        for field in ("cobrand", "community-open", "mark.svg"):
            self.assertIn(field, errors)

    def test_invalid_contrast_inputs_report_errors_not_false_pass(self):
        for pair in (None, {"fg": 100, "bg": "#000000"}, *(
                dict(fg="#FFFFFF", bg="#FFFFFF", min_ratio=value)
                for value in ("nan", None, "", [], -1, True, 22))):
            with self.subTest(pair=pair):
                self.data["assets"]["contrast_pairs"] = [pair]
                result = validate.validate_brand(self.data)
                self.assertIn("contrast_pairs[1]", " ".join(result["errors"]))
                self.assertEqual(result["contrast_matrix"], [])

    def test_design_does_not_hide_duplicate_ids_or_unregistered_palette(self):
        self.data["principles"] = [dict(id="P1", source="A1", statement="a", so_that="b", not_that="c")] * 2
        self.data["identity"]["LOGO"][0]["test"] = " "
        self.data["assets"]["colors"] = []
        self.data["media_profiles"] = [dict(id="poster", ink="#FF0000")]
        errors = " ".join(validate.validate_brand(self.data)["errors"])
        for field in ("P1", "test", "#FF0000"):
            self.assertIn(field, errors)

    def test_invalid_brand_returns_matching_cli_and_mcp_errors(self):
        for text in ('{"meta": null}', '{"identity":{"COL":[null]}}', '{"assets":[]}',
                     '{"meta":{},"meta":{}}', '{"value":NaN}', '{"value":1e500}', '{'):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8-sig")
                reply = vintelligence_mcp.call("vintelligence_validate", {"brand": str(self.path)})
                self.assertTrue(reply["isError"])
                run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/validate.py"),
                                      str(self.path), "--format", "json"], encoding="utf-8", capture_output=True)
                self.assertEqual(run.returncode, 1)
                self.assertEqual(json.loads(run.stdout), json.loads(reply["content"][0]["text"]))
                self.assertEqual(run.stderr, "")

    def test_release_flag_must_be_explicit_and_spelled_correctly(self):
        self.meta.update(lifecycle_state="candidate", steward="")
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        for flag, code in (("--strict", 0), ("--release-check", 1), ("--release-chec", 2)):
            run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/validate.py"),
                                  flag, str(self.path)], capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, code, run.stdout + run.stderr)

    def test_contract_cannot_silently_skip_release_check(self):
        run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/validate.py"),
                              "--contract", str(ROOT / "templates"), "--release-check"],
                             capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 2)
        self.assertIn("--release-check", run.stderr)

    def test_triage_init_preserves_originals_and_previous_ledger(self):
        self.assertEqual(self.gate(), [])
        draft = self.path.with_name("draft.md")
        draft.write_text("# Palette\n#112233", encoding="utf-8")
        ledger = self.path.with_name("residue.json")
        ledger.write_bytes(b"prior review")
        for dest in (self.path, draft, ledger):
            original = dest.read_bytes()
            run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/triage.py"),
                                  "init", str(self.path), str(draft), "-o", str(dest), "--force"],
                                 capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertEqual(dest.read_bytes(), original)

    def test_font_license_and_embeddability_are_separate_gates(self):
        face = {"name": "Example"}
        self.data["assets"]["typefaces"] = [face]
        self.assertFalse(validate.validate_brand(self.data)["ok"])
        face["license"] = "unverified"
        self.assertFalse(validate.validate_brand(self.data)["ok"])
        face["license"] = "OFL-1.1-RFN"
        self.assertTrue(validate.validate_brand(self.data)["ok"])
        self.meta["lifecycle_state"] = "candidate"
        del face["license"]
        self.assertTrue(validate.validate_brand(self.data, strict=True)["ok"])
        face["embeddable"] = False
        self.assertFalse(validate.validate_brand(self.data)["ok"])

    def test_asset_inventory_does_not_assign_unstructured_license(self):
        self.data["governance"]["assets_license"] = "restricted"
        (self.path.parent / "mark.svg").write_text('<svg viewBox="0 0 8 8"/>', encoding="utf-8")
        result = dam.scan_assets(self.path.parent, self.data)
        self.assertEqual(result["items"][0]["license"], "")
        self.assertTrue(result["warnings"])

    def test_solo_catalog_and_leading_hex(self):
        self.assertEqual(len(triage.applicable_blindspots(self.data, {})), 12)
        self.assertEqual(triage.fragments("# Palette\n#1D4ED8用于标题"), [("Palette", "#1D4ED8用于标题")])
