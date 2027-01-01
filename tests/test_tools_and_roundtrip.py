import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import build_kit, dam, snapshot, vintelligence, vintelligence_mcp, triage

ROOT = Path(__file__).resolve().parents[1]


def minimal_jpeg_bytes(width=320, height=180):
    # Minimal valid SOI + SOF0 + EOI JPEG header for dimension parsing tests
    sof0_payload = struct.pack(">BHHB", 8, height, width, 1)
    sof0 = b"\xff\xc0" + struct.pack(">H", len(sof0_payload) + 2) + sof0_payload
    return b"\xff\xd8" + sof0 + b"\xff\xd9"


class ToolsAndRoundtripTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def test_blindspots_no_bom_and_four_stage_order(self):
        raw = (ROOT / "catalog/blindspots.json").read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "blindspots.json must not contain UTF-8 BOM")
        cat = json.loads(raw.decode("utf-8"))
        # Design areas precede L0, DIG precedes GOV
        order = cat["area_order"]
        self.assertLess(order.index("LOGO"), order.index("L0"))
        self.assertLess(order.index("L0"), order.index("DIG"))
        self.assertLess(order.index("DIG"), order.index("GOV"))
        ids = {item["id"] for item in cat["items"]}
        self.assertTrue({"BS-DIG-05", "BS-DIG-06", "BS-DIG-07"} <= ids)

    def test_strip_cjk_fonts_hex_and_extended_units(self):
        draft = self.work / "draft.md"
        draft.write_text(
            "主色#1D4ED8用于标题\n字体：思源黑体\n正文使用 霞鹜文楷\n"
            "font-family: 'Inter', sans-serif\n尺寸 1.5em, 2cm, 300dpi, 12pt\n",
            encoding="utf-8",
        )
        out = self.work / "strip_out"
        anchors = vintelligence.strip_cmd(draft, out)
        self.assertIn("#1D4ED8", anchors["hex"])
        self.assertIn("思源黑体", anchors["fonts"])
        self.assertIn("霞鹜文楷", anchors["fonts"])
        self.assertIn("Inter", anchors["fonts"])
        for unit in ("1.5em", "2cm", "300dpi", "12pt"):
            self.assertIn(unit, anchors["dimensions"])

    def test_vintelligence_state_isolation_and_contract_cli(self):
        state_file = self.work / "project_a.state.json"
        out = subprocess.check_output(
            [
                sys.executable, "-B", "-X", "utf8",
                str(ROOT / "tools/vintelligence.py"),
                "--format", "json",
                "--state", str(state_file),
                "contract", str(ROOT / "templates"), "--strict",
            ],
            encoding="utf-8",
        )
        payload = json.loads(out)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(state_file.is_file())

    def test_dam_extended_formats_and_jpeg_dimensions(self):
        assets = self.work / "assets"
        assets.mkdir()
        (assets / "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
        (assets / "manual.pdf").write_bytes(b"%PDF-1.4\n")
        (assets / "poster.jpg").write_bytes(minimal_jpeg_bytes(640, 480))
        (assets / "logo-full.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"></svg>', encoding="utf-8"
        )
        inv = dam.scan_assets(assets)
        by_path = {item["path"]: item for item in inv["items"]}
        self.assertEqual(by_path["favicon.ico"]["role"], "favicon")
        self.assertEqual(by_path["manual.pdf"]["role"], "other")
        self.assertEqual((by_path["poster.jpg"]["width"], by_path["poster.jpg"]["height"]), (640, 480))
        self.assertEqual((by_path["logo-full.svg"]["width"], by_path["logo-full.svg"]["height"]), (120.0, 40.0))

    def test_snapshot_browser_env_override(self):
        fake_browser = self.work / "fake-chrome"
        fake_browser.write_text("#!/bin/sh\n", encoding="utf-8")
        old = os.environ.get("VINTELLIGENCE_BROWSER")
        try:
            os.environ["VINTELLIGENCE_BROWSER"] = str(fake_browser)
            self.assertEqual(snapshot.find_browser(), str(fake_browser))
        finally:
            if old is None:
                os.environ.pop("VINTELLIGENCE_BROWSER", None)
            else:
                os.environ["VINTELLIGENCE_BROWSER"] = old

    def test_triage_end_to_end_stateless(self):
        brand_path = self.work / "brand.json"
        data = json.loads((ROOT / "templates/brand.json").read_text(encoding="utf-8"))
        for dom in ("LOGO", "COL", "TYP", "VOI"):
            data["identity"][dom] = [{"id": f"{dom}-01", "tier": "invariant", "rule": "保留原件", "test": "核对原件", "source": "A1"}]
        data["assets"]["contrast_pairs"] = [{"fg": "#000000", "bg": "#FFFFFF"}]
        brand_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        draft = self.work / "old.md"
        draft.write_text("# 杂项\n按钮悬停时使用 4px 圆角。\n以用户为中心极致体验。\n", encoding="utf-8")
        ledger = self.work / "residue.json"
        export_dir = self.work / "exported"

        def run_triage(*args):
            return subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/triage.py"), *args],
                capture_output=True, encoding="utf-8", check=True,
            )

        run_triage("gate", str(brand_path))
        run_triage("init", str(brand_path), str(draft), "-o", str(ledger))
        run_triage("park", str(ledger), "--bucket", "UI", "--to", "product", "--signals-checked")
        run_triage("drop", str(ledger), "--bucket", "NOISE", "--why", "noise")
        run_triage("export", str(ledger), "-o", str(export_dir))
        self.assertTrue((export_dir / "downstream-product.md").is_file())
        self.assertTrue((export_dir / "residue-report.md").is_file())

    def test_mcp_8_tools_and_contract_check(self):
        self.assertEqual(vintelligence_mcp.self_test(), "PASS: initialize, 11 tools, vintelligence_inspect")
        res = vintelligence_mcp.call("vintelligence_check_contract", {"edition": str(ROOT / "templates"), "strict": True})
        self.assertFalse(res["isError"], res)
        parsed = json.loads(res["content"][0]["text"])
        self.assertTrue(parsed["ok"])

    def test_triage_ui_kw_chinese_safe_terms(self):
        # Safe Chinese terms must not be misclassified as UI
        self.assertEqual(triage.classify("品牌标识错误示范须并排标注"), "BRAND")
        self.assertNotEqual(triage.classify("动效在静态状态下保持完整语义"), "UI")
        # Real UI fragment is still classified as UI
        self.assertEqual(triage.classify("按钮悬停态使用 4px 圆角"), "UI")

    def test_compare_inlines_local_svg_under_strict_csp(self):
        ed = self.work / "cmp_ed"
        ed.mkdir()
        (ed / "mark.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
        a = ed / "a.html"
        b = ed / "b.html"
        a.write_text('<html><body><img src="mark.svg"></body></html>', encoding="utf-8")
        b.write_text('<html><body><p>B</p></body></html>', encoding="utf-8")
        out = self.work / "compare.html"
        build_kit.compare(a, b, out)
        rendered = out.read_text(encoding="utf-8")
        self.assertIn("data:image/svg+xml;base64,", rendered)

    def test_diff_tokens_roundtrip_blocks_bare_hex_and_wcag_regression(self):
        base = ROOT / "templates/tokens.dtcg.json"
        data = json.loads(base.read_text(encoding="utf-8"))

        # 1) Clean primitive tweak with high contrast passes
        good = json.loads(json.dumps(data))
        good["primitive"]["color"]["brand-600"]["$value"] = "#1E40AF"
        good_p = self.work / "good.json"
        good_p.write_text(json.dumps(good), encoding="utf-8")
        res_good = vintelligence_mcp.call("vintelligence_diff_tokens", {"base": str(base), "incoming": str(good_p)})
        self.assertFalse(res_good["isError"], res_good)
        payload = json.loads(res_good["content"][0]["text"])
        self.assertEqual(len(payload["changed"]), 1)
        self.assertTrue(payload["ok"])

        # 2) Bare hex injected in semantic.* is blocked
        bare = json.loads(json.dumps(data))
        bare["semantic"]["brand"]["accent"]["$value"]["light"] = "#FF00FF"
        bare_p = self.work / "bare.json"
        bare_p.write_text(json.dumps(bare), encoding="utf-8")
        res_bare = vintelligence_mcp.call("vintelligence_diff_tokens", {"base": str(base), "incoming": str(bare_p)})
        self.assertTrue(res_bare["isError"])
        self.assertTrue(any("裸色值" in e for e in json.loads(res_bare["content"][0]["text"])["errors"]))

        # 3) WCAG contrast regression (light gray text on white canvas) is blocked
        low = json.loads(json.dumps(data))
        low["primitive"]["color"]["neutral-900"]["$value"] = "#CCCCCC"
        low_p = self.work / "low.json"
        low_p.write_text(json.dumps(low), encoding="utf-8")
        res_low = vintelligence_mcp.call("vintelligence_diff_tokens", {"base": str(base), "incoming": str(low_p)})
        self.assertTrue(res_low["isError"])
        self.assertTrue(any("WCAG" in e for e in json.loads(res_low["content"][0]["text"])["errors"]))

    def test_snapshot_multi_mode_browser_args(self):
        args_pdf = snapshot.build_browser_args(
            "/usr/bin/chrome", self.work / "pub.html", self.work / "pub.pdf", self.work / "prof",
            width=390, height=844, print_pdf=True, color_scheme="dark", reduced_motion=True,
        )
        self.assertIn("--window-size=390,844", args_pdf)
        self.assertIn("--force-dark-mode", args_pdf)
        self.assertIn("--force-prefers-reduced-motion", args_pdf)
        self.assertIn("--no-pdf-header-footer", args_pdf)
        self.assertTrue(any(a.startswith("--print-to-pdf=") for a in args_pdf))

    def test_dam_webp_vp8x_and_vp8l_dimensions(self):
        # VP8X header: RIFF + size + WEBP + VP8X + chunk_size(10) + flags(4) + w-1(3 LE) + h-1(3 LE)
        vp8x = b"RIFF" + struct.pack("<I", 22) + b"WEBP" + b"VP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00" + (800 - 1).to_bytes(3, "little") + (600 - 1).to_bytes(3, "little")
        p1 = self.work / "hero.webp"
        p1.write_bytes(vp8x)
        self.assertEqual(dam.webp_size(p1), (800, 600))

        # VP8L header: signature 0x2f + 14-bit (w-1) | (h-1)<<14
        bits = (320 - 1) | ((240 - 1) << 14)
        vp8l = b"RIFF" + struct.pack("<I", 17) + b"WEBP" + b"VP8L" + struct.pack("<I", 5) + b"\x2f" + bits.to_bytes(4, "little")
        p2 = self.work / "icon.webp"
        p2.write_bytes(vp8l)
        self.assertEqual(dam.webp_size(p2), (320, 240))

    def test_mcp_version_utf8_and_null_arguments(self):
        import io
        init_res = vintelligence_mcp.respond({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_res["result"]["serverInfo"]["version"], "3.0")
        null_args = vintelligence_mcp.respond({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "vintelligence_inspect", "arguments": None},
        })
        self.assertIn("result", null_args)
        self.assertFalse(null_args["result"]["isError"])
        sink = io.StringIO()
        vintelligence_mcp.serve(io.StringIO(json.dumps({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "vintelligence_guide"},
        }) + "\n"), sink)
        self.assertIn("品牌", sink.getvalue())

    def test_dam_jpeg_rejects_truncated_and_invalid_segment_length(self):
        truncated = self.work / "trunc.jpg"
        truncated.write_bytes(b"\xff\xd8\xff\xe0\x00")
        with self.assertRaises(ValueError):
            dam.jpeg_size(truncated)
        bad_len = self.work / "badlen.jpg"
        bad_len.write_bytes(b"\xff\xd8\xff\xe0\x00\x01")
        with self.assertRaises(ValueError):
            dam.jpeg_size(bad_len)

    def test_triage_die_stderr_and_split_suffix_beyond_26(self):
        self.assertEqual(triage._split_suffix(0), "a")
        self.assertEqual(triage._split_suffix(25), "z")
        self.assertEqual(triage._split_suffix(26), "aa")
        self.assertEqual(triage._split_suffix(52), "ba")
        ledger = self.work / "ledger.json"
        ledger.write_text(json.dumps({"items": []}), encoding="utf-8")
        run = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/triage.py"), "conflict", str(ledger), "F999", "--with", "A", "--note", "x"],
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("ERROR", run.stderr)

    def test_contrast_matrix_populates_errors_without_iteration(self):
        from tools import contrast
        issues = []
        rows = contrast.contrast_matrix({"assets": {"contrast_pairs": [{"fg": "#FFFFFF", "bg": "#FFFFFF"}]}}, issues)
        self.assertIsInstance(rows, list)
        self.assertEqual(len(issues), 1)

    def test_compare_skips_symlinked_local_svg(self):
        from unittest import mock
        ed = self.work / "cmp_sym"
        ed.mkdir()
        (ed / "mark.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
        html_in = '<html><body><img src="mark.svg"></body></html>'
        orig_is_symlink = Path.is_symlink

        def fake_is_symlink(self_path):
            return True if self_path.name == "mark.svg" else orig_is_symlink(self_path)

        with mock.patch.object(Path, "is_symlink", fake_is_symlink):
            rendered = build_kit._inline_local_images(html_in, ed)
        self.assertNotIn("data:image/svg+xml;base64,", rendered)
        self.assertIn('src="mark.svg"', rendered)

    def test_strip_preserves_suffixed_cjk_fonts_and_skips_prose_colon(self):
        draft = self.work / "draft_cjk.md"
        draft.write_text(
            "正文：我们的愿景是让每个开源社区都有清晰的规范。\n"
            "正文字体：思源黑体 CN\n"
            "中文字体：苹方\n"
            "标题字体：阿里巴巴普惠体 2.0\n"
            "正文使用 霞鹜文楷 GB\n",
            encoding="utf-8",
        )
        anchors = vintelligence.strip_cmd(draft, self.work / "strip_cjk")
        for expected in ("思源黑体 CN", "苹方", "阿里巴巴普惠体 2.0", "霞鹜文楷 GB"):
            self.assertIn(expected, anchors["fonts"])
        self.assertFalse(any("愿景" in f for f in anchors["fonts"]))

    def test_triage_split_guards_and_malformed_inputs_exit_cleanly(self):
        brand_path = self.work / "brand.json"
        data = json.loads((ROOT / "templates/brand.json").read_text(encoding="utf-8"))
        for dom in ("LOGO", "COL", "TYP", "VOI"):
            data["identity"][dom] = [{"id": f"{dom}-01", "tier": "invariant", "rule": "保留原件", "test": "核对原件", "source": "A1"}]
        data["assets"]["contrast_pairs"] = [{"fg": "#000000", "bg": "#FFFFFF"}]
        data["intent"]["audiences"] = [{"who": "contributors"}]  # lenient: no mandatory id on audiences
        brand_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        ledger = self.work / "ledger.json"
        ledger.write_text(json.dumps({
            "$spec": "vintelligence-residue/1.0",
            "brand": "brand.json",
            "items": [
                {"id": "F001", "section": "S", "text": "复合句", "bucket": "BRAND", "status": "open", "refs": [], "note": ""},
                {"id": "F001a", "section": "S", "text": "已存在", "bucket": "BRAND", "status": "open", "refs": [], "note": ""},
            ],
            "blindspots": {},
        }, ensure_ascii=False), encoding="utf-8")

        def run_triage(*args, expected=0):
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "tools/triage.py"), *args],
                capture_output=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            return proc

        run_triage("status", str(ledger), expected=0)
        run_triage("split", str(ledger), "F001", "子句一", "子句二", expected=0)
        loaded = json.loads(ledger.read_text(encoding="utf-8"))
        ids = [it["id"] for it in loaded["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("F001b", ids)
        self.assertIn("F001c", ids)
        # Re-splitting an already split fragment must fail cleanly
        run_triage("split", str(ledger), "F001", "再拆", expected=2)

        # Malformed ledger fails cleanly with code 2 and no traceback
        bad_ledger = self.work / "bad_ledger.json"
        bad_ledger.write_text(json.dumps({"brand": "brand.json", "items": [{"id": 123}], "blindspots": {}}), encoding="utf-8")
        run_triage("status", str(bad_ledger), expected=2)

    def test_snapshot_targets_prioritizes_motion_specimen_and_atomic_save(self):
        from tools import vintelligence_io

        ed = self.work / "ed"
        ed.mkdir()
        for name in ("compare.html", "motion-specimen.html", "brand-book.html", "deck-specimen.html"):
            (ed / name).write_text("<p>x</p>", encoding="utf-8")
        ordered = [p.name for p in snapshot.targets(ed)]
        self.assertEqual(ordered, ["deck-specimen.html", "brand-book.html", "motion-specimen.html", "compare.html"])

        target = self.work / "state.json"
        vintelligence_io.save(target, {"v": 1})
        vintelligence_io.save(target, {"v": 2})
        self.assertEqual(vintelligence_io.load(target), {"v": 2})
        self.assertEqual([p.name for p in self.work.glob("*.tmp")], [])

    def test_open_fonts_catalog_integrity_and_no_denylist_overlap(self):
        import re as _re
        from tools import validate

        raw = (ROOT / "catalog/open-fonts.json").read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "open-fonts.json must not contain UTF-8 BOM")
        cat = json.loads(raw.decode("utf-8"))
        self.assertEqual(cat["$spec"], "vintelligence-open-fonts/1.0")
        self.assertGreaterEqual(len(cat["fonts"]), 200)
        self.assertGreaterEqual(len(cat["denylist"]), 15)
        self.assertGreaterEqual(len(cat["trusted_foundries"]), 10)
        roles = set(cat["role_order"])

        def norm(s):
            return _re.sub(r"[\s_\-]+", "", s).lower()

        denied_keys = {norm(k) for item in cat["denylist"] for k in [item["family"], *item.get("aliases", [])]}
        seen = set()
        for item in cat["fonts"]:
            nk = norm(item["family"])
            self.assertNotIn(nk, seen, f"duplicate family: {item['family']}")
            seen.add(nk)
            self.assertNotIn(nk, denied_keys, f"denylist overlap: {item['family']}")
            self.assertIn(item["role"], roles, item["family"])
            self.assertTrue(validate.OPEN_FONT_SPDX_RE.fullmatch(item["spdx"]), item)
            self.assertTrue(item["upstream_url"].startswith("https://"), item)
            self.assertTrue(item["scripts"] and item["mood"], item)

    def test_dam_opentype_binary_parser_and_counterfeit_detection(self):
        import zlib

        def make_name_table(records):
            str_blob = bytearray()
            recs = bytearray()
            for nid, text in records.items():
                enc = text.encode("utf-16-be")
                recs += struct.pack(">HHHHHH", 3, 1, 0x0409, nid, len(enc), len(str_blob))
                str_blob += enc
            str_off = 6 + len(recs)
            return struct.pack(">HHH", 0, len(records), str_off) + bytes(recs) + bytes(str_blob)

        def make_os2_table(vendor_id):
            buf = bytearray(68)
            buf[58:62] = vendor_id.encode("ascii").ljust(4, b" ")[:4]
            return bytes(buf)

        def make_ttf(name_recs, vendor_id):
            tables = [(b"OS/2", make_os2_table(vendor_id)), (b"name", make_name_table(name_recs))]
            offset = 12 + len(tables) * 16
            directory = bytearray()
            body = bytearray()
            for tag, data in tables:
                directory += struct.pack(">4sIII", tag, 0, offset, len(data))
                pad = (-len(data)) % 4
                body += data + b"\x00" * pad
                offset += len(data) + pad
            return struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0) + bytes(directory) + bytes(body)

        def make_woff(name_recs, vendor_id):
            tables = [(b"OS/2", make_os2_table(vendor_id)), (b"name", make_name_table(name_recs))]
            offset = 44 + len(tables) * 20
            directory = bytearray()
            body = bytearray()
            for tag, data in tables:
                comp = zlib.compress(data)
                stored = comp if len(comp) < len(data) else data
                directory += struct.pack(">4sIIII", tag, offset, len(stored), len(data), 0)
                pad = (-len(stored)) % 4
                body += stored + b"\x00" * pad
                offset += len(stored) + pad
            hdr = struct.pack(">4s4sIHHIHHIIIII", b"wOFF", b"\x00\x01\x00\x00", offset, len(tables), 0, 0, 1, 0, 0, 0, 0, 0, 0)
            return hdr + bytes(directory) + bytes(body)

        fdir = self.work / "fonts"
        fdir.mkdir()
        # 1) Genuine OFL-1.1 TTF
        (fdir / "good-libre.ttf").write_bytes(make_ttf({
            0: "Copyright 2025 Libre Authors",
            1: "Good Libre",
            13: "This Font Software is licensed under the SIL Open Font License, Version 1.1.",
            14: "https://scripts.sil.org/OFL",
        }, "GOOG"))
        # 2) Renamed counterfeit TTF: filename looks open, binary leaks Founder vendor & proprietary copyright
        (fdir / "fake-open-sans.ttf").write_bytes(make_ttf({
            0: "Copyright 2024 Beijing Founder Electronics Co. Ltd. All Rights Reserved.",
            1: "FZHei-B01",
            13: "Proprietary commercial EULA at https://www.foundertype.com",
        }, "FZ  "))
        # 3) Tricky Arial-style proprietary font: copyright mentions MIT for one script table, license_description is MS EULA
        (fdir / "renamed-arial.woff").write_bytes(make_woff({
            0: "Monotype All Rights Reserved. Hebrew layout logic under MIT License.",
            1: "Arial",
            13: "Microsoft supplied font. You may use this font as permitted by Microsoft license terms.",
        }, "TMC "))

        brand = {"governance": {"assets_license": {"fonts": "OFL-1.1"}}}
        inv = dam.scan_assets(fdir, brand)
        by_path = {it["path"]: it for it in inv["items"]}
        self.assertEqual(by_path["good-libre.ttf"]["font_metadata"]["detected_license"], "OFL-1.1")
        self.assertEqual(by_path["fake-open-sans.ttf"]["font_metadata"]["vendor_id"], "FZ")
        self.assertEqual(by_path["fake-open-sans.ttf"]["font_metadata"]["detected_license"], "proprietary-hint")
        self.assertEqual(by_path["renamed-arial.woff"]["font_metadata"]["container"], "woff")
        self.assertEqual(by_path["renamed-arial.woff"]["font_metadata"]["detected_license"], "proprietary-hint")

        joined_warns = "\n".join(inv["warnings"])
        self.assertNotIn("good-libre.ttf", joined_warns)
        self.assertIn("fake-open-sans.ttf", joined_warns)
        self.assertIn("achVendID='FZ'", joined_warns)
        self.assertIn("renamed-arial.woff", joined_warns)
        self.assertIn("Arial", joined_warns)

    def test_dam_multilang_forensic_leaks_and_wiped_cjk_heuristics(self):
        def pack_ttf(tables):
            offset = 12 + len(tables) * 16
            directory, body = bytearray(), bytearray()
            for tag, data in tables:
                directory += struct.pack(">4sIII", tag, 0, offset, len(data))
                pad = (-len(data)) % 4
                body += data + b"\x00" * pad
                offset += len(data) + pad
            return struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0) + bytes(directory) + bytes(body)

        def pack_name(records):
            # records: list of (plat, enc, lang, nid, text)
            str_blob, recs = bytearray(), bytearray()
            for plat, enc, lang, nid, text in records:
                raw = text.encode("utf-16-be")
                recs += struct.pack(">HHHHHH", plat, enc, lang, nid, len(raw), len(str_blob))
                str_blob += raw
            return struct.pack(">HHH", 0, len(records), 6 + len(recs)) + bytes(recs) + bytes(str_blob)

        def pack_os2(vendor):
            buf = bytearray(68)
            buf[58:62] = vendor.encode("ascii").ljust(4, b" ")[:4]
            return bytes(buf)

        def pack_maxp(num_glyphs):
            return struct.pack(">IH", 0x00010000, num_glyphs)

        def pack_head(upem=1000, created_sec=3800000000, modified_sec=3820000000):
            buf = bytearray(54)
            struct.pack_into(">H", buf, 18, upem)
            struct.pack_into(">qq", buf, 20, created_sec, modified_sec)
            return bytes(buf)

        # 1) Half-wiped rename: English claims OFL-1.1, but zh-CN nameID=7/11 still leaks Tsanger/仓耳
        half_wiped = self.work / "half-wiped.ttf"
        half_wiped.write_bytes(pack_ttf([
            (b"OS/2", pack_os2("UKWN")),
            (b"head", pack_head()),
            (b"maxp", pack_maxp(7000)),
            (b"name", pack_name([
                (3, 1, 0x0409, 1, "Tinglu WenKai"),
                (3, 1, 0x0409, 13, "SIL Open Font License, Version 1.1"),
                (3, 1, 0x0804, 7, "北京仓耳文字技术有限公司商标"),
                (3, 1, 0x0804, 11, "https://www.tsanger.cn"),
            ])),
        ]))
        m_half = dam.font_info(half_wiped)
        self.assertEqual(m_half["num_glyphs"], 7000)
        self.assertTrue(m_half["created"].startswith("20"))
        self.assertTrue(any("仓耳" in lk for lk in m_half.get("forensic_leaks", [])))
        issues_half = dam.audit_font_metadata(m_half, declared_license="OFL-1.1")
        self.assertTrue(any("leftover commercial foundry strings" in s for s in issues_half), issues_half)

        # 2) Fully wiped CJK-scale binary with mimic suffix and zero upstream CJK base attribution
        wiped = self.work / "wiped-cjk.ttf"
        wiped.write_bytes(pack_ttf([
            (b"OS/2", pack_os2("UKWN")),
            (b"head", pack_head()),
            (b"maxp", pack_maxp(6800)),
            (b"name", pack_name([
                (3, 1, 0x0409, 1, "汀鹭文楷 GB"),
                (3, 1, 0x0409, 0, "Copyright 2026 Anonymous"),
                (3, 1, 0x0409, 13, "SIL Open Font License, Version 1.1"),
            ])),
        ]))
        m_wiped = dam.font_info(wiped)
        issues_wiped = dam.audit_font_metadata(m_wiped, declared_license="OFL-1.1")
        self.assertTrue(any("unlisted large glyph set" in s for s in issues_wiped), issues_wiped)
        self.assertTrue(any("open-source CJK naming suffix" in s for s in issues_wiped), issues_wiped)

        # 3) Legitimate unlisted CJK derivative citing Source Han in copyright should NOT trigger the L2 unprovenanced warning
        legit_deriv = self.work / "legit-deriv.ttf"
        legit_deriv.write_bytes(pack_ttf([
            (b"OS/2", pack_os2("UKWN")),
            (b"head", pack_head()),
            (b"maxp", pack_maxp(7000)),
            (b"name", pack_name([
                (3, 1, 0x0409, 1, "Community Kai Sans"),
                (3, 1, 0x0409, 0, "Derived from Source Han Sans. SIL Open Font License 1.1."),
                (3, 1, 0x0409, 13, "SIL Open Font License, Version 1.1"),
            ])),
        ]))
        m_legit = dam.font_info(legit_deriv)
        self.assertTrue(m_legit.get("cites_open_cjk_base"))
        self.assertEqual(dam.audit_font_metadata(m_legit, declared_license="OFL-1.1"), [])

    def test_dam_compare_fonts_stratified_sampling_and_rescaled_clone(self):
        import zlib

        def build_synthetic_font(glyph_specs, upem=1000, as_woff=False):
            # glyph_specs: list of (codepoint, adv_ratio, bbox_ratios, contour_pts_tuple)
            # gid 0 is .notdef (empty)
            num_glyphs = 1 + len(glyph_specs)
            glyf_buf = bytearray()
            loca_offs = [0, 0]  # gid 0 empty
            hmtx_buf = bytearray(struct.pack(">Hh", upem, 0))
            cmap_groups = []

            for idx, (cp, adv_r, bbox_r, pts_tuple) in enumerate(glyph_specs, 1):
                adv = int(round(adv_r * upem))
                xmin, ymin, xmax, ymax = [int(round(v * upem)) for v in bbox_r]
                hmtx_buf += struct.pack(">Hh", adv, xmin)
                cmap_groups.append((cp, cp, idx))
                n_contours = len(pts_tuple)
                rec = bytearray(struct.pack(">hhhhh", n_contours, xmin, ymin, xmax, ymax))
                end_idx = -1
                for cnt in pts_tuple:
                    end_idx += cnt
                    rec += struct.pack(">H", end_idx)
                rec += struct.pack(">H", 0)  # instructionLength = 0
                while len(rec) % 4:
                    rec += b"\x00"
                glyf_buf += rec
                loca_offs.append(len(glyf_buf))

            head = bytearray(54)
            struct.pack_into(">H", head, 18, upem)
            struct.pack_into(">h", head, 50, 1)  # indexToLocFormat = 1 (long 32-bit offsets)
            hhea = bytearray(36)
            struct.pack_into(">H", hhea, 34, num_glyphs)
            maxp = struct.pack(">IH", 0x00010000, num_glyphs)
            loca = b"".join(struct.pack(">I", o) for o in loca_offs)
            cmap_sub = struct.pack(">HHIII", 12, 0, 16 + len(cmap_groups) * 12, 0, len(cmap_groups))
            for s_cc, e_cc, gid in cmap_groups:
                cmap_sub += struct.pack(">III", s_cc, e_cc, gid)
            cmap = struct.pack(">HH", 0, 1) + struct.pack(">HHI", 3, 10, 12) + cmap_sub

            tables = [
                (b"cmap", cmap), (b"glyf", bytes(glyf_buf)), (b"head", bytes(head)),
                (b"hhea", bytes(hhea)), (b"hmtx", bytes(hmtx_buf)), (b"loca", loca), (b"maxp", maxp),
            ]
            if as_woff:
                offset = 44 + len(tables) * 20
                directory, body = bytearray(), bytearray()
                for tag, data in tables:
                    comp = zlib.compress(data)
                    stored = comp if len(comp) < len(data) else data
                    directory += struct.pack(">4sIIII", tag, offset, len(stored), len(data), 0)
                    pad = (-len(stored)) % 4
                    body += stored + b"\x00" * pad
                    offset += len(stored) + pad
                hdr = struct.pack(">4s4sIHHIHHIIIII", b"wOFF", b"\x00\x01\x00\x00", offset, len(tables), 0, 0, 1, 0, 0, 0, 0, 0, 0)
                return hdr + bytes(directory) + bytes(body)

            offset = 12 + len(tables) * 16
            directory, body = bytearray(), bytearray()
            for tag, data in tables:
                directory += struct.pack(">4sIII", tag, 0, offset, len(data))
                pad = (-len(data)) % 4
                body += data + b"\x00" * pad
                offset += len(data) + pad
            return struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0) + bytes(directory) + bytes(body)

        # 60 CJK + 30 Latin glyphs with distinct contour topologies
        base_specs = []
        for i in range(30):
            base_specs.append((0x0041 + i, 0.55 + (i % 5) * 0.04, (0.05, 0.0, 0.50, 0.72), (10 + i % 4, 6 + i % 3)))
        for i in range(60):
            base_specs.append((0x4E00 + i, 1.0, (0.06 + (i % 4) * 0.01, -0.08, 0.92, 0.84), (12 + i % 5, 18 + i % 7, 9 + i % 3)))

        distinct_specs = []
        for i in range(30):
            distinct_specs.append((0x0041 + i, 0.68, (0.12, -0.05, 0.62, 0.68), (22, 14, 8)))
        for i in range(60):
            # Identical 1.0 em CJK advance width, completely different contours & bbox
            distinct_specs.append((0x4E00 + i, 1.0, (0.15, 0.02, 0.82, 0.75), (25, 11, 16, 7)))

        hybrid_specs = [base_specs[i] if i % 2 == 0 else distinct_specs[i] for i in range(len(base_specs))]

        ref_ttf = self.work / "ref.ttf"
        clone_rescaled_ttf = self.work / "clone_2048.ttf"
        distinct_ttf = self.work / "distinct.ttf"
        hybrid_ttf = self.work / "hybrid.ttf"
        clone_woff = self.work / "clone.woff"

        ref_ttf.write_bytes(build_synthetic_font(base_specs, upem=1000))
        clone_rescaled_ttf.write_bytes(build_synthetic_font(base_specs, upem=2048))
        distinct_ttf.write_bytes(build_synthetic_font(distinct_specs, upem=1000))
        hybrid_ttf.write_bytes(build_synthetic_font(hybrid_specs, upem=1000))
        clone_woff.write_bytes(build_synthetic_font(base_specs, upem=2048, as_woff=True))

        # 1) UPM-rescaled clone detected at 100% topology match with 80/20 CJK stratified sampling
        r_clone = dam.compare_fonts(clone_rescaled_ttf, ref_ttf, sample_size=25)
        self.assertEqual(r_clone["method"], "ttf_glyf_topology_and_hmtx")
        self.assertEqual(r_clone["sampled_glyphs"], 25)
        self.assertEqual(r_clone["cjk_sampled"], 20)
        self.assertEqual(r_clone["exact_topology_match_rate"], 1.0)
        self.assertEqual(r_clone["verdict"], "high_similarity_suspected_clone")

        # 2) Distinct geometry stays distinct even when CJK advance widths are all 1.0 em
        r_dist = dam.compare_fonts(distinct_ttf, ref_ttf, sample_size=25)
        self.assertEqual(r_dist["exact_topology_match_rate"], 0.0)
        self.assertEqual(r_dist["verdict"], "distinct_geometry")

        # 3) ~50% spliced hybrid flags partial overlap
        r_hyb = dam.compare_fonts(hybrid_ttf, ref_ttf, sample_size=40)
        self.assertEqual(r_hyb["verdict"], "partial_overlap_check_derivation")

        # 4) WOFF 1.0 falls back cleanly to hmtx_metrics_only without full glyf decompression
        r_woff = dam.compare_fonts(clone_woff, ref_ttf, sample_size=25)
        self.assertEqual(r_woff["method"], "hmtx_metrics_only")
        self.assertIsNone(r_woff["exact_topology_match_rate"])
        self.assertEqual(r_woff["verdict"], "metrics_similar_verify_outlines")

    def test_dam_svg_logo_forensics(self):
        sdir = self.work / "svg_audit"
        sdir.mkdir()
        (sdir / "mark-mono.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="currentColor" d="M2 2h20v20H2z"/></svg>',
            encoding="utf-8",
        )
        (sdir / "logo-bad-mono.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="#000000" d="M2 2h20v20H2z"/></svg>',
            encoding="utf-8",
        )
        (sdir / "logo-pseudo.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            '<image href="data:image/png;base64,iVBORw0KGgo=" width="64" height="64"/>'
            '<text x="4" y="20">Brand</text>'
            '<script>alert(1)</script>'
            '<a href="https://cdn.example.com/font.css"/>'
            '</svg>',
            encoding="utf-8",
        )
        (sdir / "logo-dense.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            + "".join('<rect x="0" y="0" width="1" height="1"/>' for _ in range(130))
            + "</svg>",
            encoding="utf-8",
        )
        brand = {"governance": {"assets_license": {"marks": "restricted", "content": "CC-BY-4.0"}}}
        inv = dam.scan_assets(sdir, brand)
        by_path = {it["path"]: it for it in inv["items"]}
        self.assertTrue(by_path["mark-mono.svg"]["svg_metrics"]["uses_current_color"])
        self.assertFalse(any(w.startswith("mark-mono.svg:") for w in inv["warnings"]), inv["warnings"])

        warns = "\n".join(inv["warnings"])
        self.assertIn("logo-bad-mono.svg: monochrome mark SVG does not use currentColor", warns)
        self.assertIn("logo-pseudo.svg: SVG embeds raster <image>", warns)
        self.assertIn("logo-pseudo.svg: logo SVG contains unoutlined <text>", warns)
        self.assertIn("logo-pseudo.svg: SVG contains <script>", warns)
        self.assertIn("logo-pseudo.svg: SVG references external URL", warns)
        self.assertIn("logo-dense.svg: logo SVG has 130 vector primitives", warns)

    def test_contrast_oklch_and_cvd_advisories_never_fail_strict(self):
        from tools import contrast, validate

        L_w, C_w, _ = contrast.srgb_to_oklch("#FFFFFF")
        L_b, C_b, _ = contrast.srgb_to_oklch("#000000")
        self.assertAlmostEqual(L_w, 1.0, places=2)
        self.assertAlmostEqual(L_b, 0.0, places=2)
        self.assertLess(C_w, 0.001)
        self.assertLess(C_b, 0.001)

        # Red (#C84B31) vs Green (#5C8D3E) collapse under deuteranopia, triggering non-blocking advisory
        brand = json.loads((ROOT / "templates/brand.json").read_text(encoding="utf-8"))
        for dom in ("LOGO", "COL", "TYP", "VOI"):
            brand["identity"][dom] = [{"id": f"{dom}-01", "tier": "invariant", "rule": "保留原件", "test": "核对原件", "source": "A1"}]
        brand["assets"]["colors"] = [
            {"name": "Red Alert", "hex": "#C84B31", "dark_hex": "#C64D33"},
            {"name": "Green Leaf", "hex": "#5C8D3E"},
        ]
        brand["assets"]["contrast_pairs"] = [{"fg": "#111315", "bg": "#FFFFFF"}]
        res = validate.validate_brand(brand, strict=True)
        self.assertTrue(res["ok"], res)
        self.assertTrue(any("色觉障碍提示" in a for a in res["advisories"]), res["advisories"])
        self.assertTrue(any("OKLCH 提示" in a for a in res["advisories"]), res["advisories"])

        # Classic CVD-safe Blue (#1D4ED8) vs Orange (#EA580C) produces no CVD warning
        brand["assets"]["colors"] = [
            {"name": "Cobalt", "hex": "#1D4ED8"},
            {"name": "Amber", "hex": "#EA580C"},
        ]
        self.assertEqual(contrast.advisory_palette_checks(brand), [])

    def test_mcp_fonts_and_compare_fonts_tools(self):
        r_pairs = vintelligence_mcp.call("vintelligence_fonts", {"pairings": True})
        self.assertFalse(r_pairs["isError"], r_pairs)
        self.assertEqual(len(json.loads(r_pairs["content"][0]["text"])["pairings"]), 8)

        r_t2 = vintelligence_mcp.call("vintelligence_fonts", {"check": "汀鹭文楷"})
        self.assertFalse(r_t2["isError"], r_t2)
        self.assertEqual(json.loads(r_t2["content"][0]["text"])["tier"], "T2")

        r_t3 = vintelligence_mcp.call("vintelligence_fonts", {"check": "仓耳今楷"})
        self.assertTrue(r_t3["isError"])
        self.assertEqual(json.loads(r_t3["content"][0]["text"])["tier"], "T3")

        # Reject bool passed to integer parameter
        bad_int = vintelligence_mcp.respond({
            "jsonrpc": "2.0", "id": 9, "method": "tools/call",
            "params": {"name": "vintelligence_fonts", "arguments": {"limit": True}},
        })
        self.assertEqual(bad_int["error"]["code"], -32602)

        r_specs = vintelligence_mcp.call("vintelligence_specs", {"category": "bindings"})
        self.assertFalse(r_specs["isError"], r_specs)
        self.assertGreaterEqual(json.loads(r_specs["content"][0]["text"])["total"], 4)

    def test_dam_ttc_face_index_and_otf_cff_charstring_comparison(self):
        def pack_name(fam):
            raw = fam.encode("utf-16-be")
            rec = struct.pack(">HHHHHH", 3, 1, 0x0409, 1, len(raw), 0)
            return struct.pack(">HHH", 0, 1, 18) + rec + raw

        def make_ttf_tables(fam, contour_pts, bbox_r, upem=1000):
            # 25 CJK glyphs + .notdef
            n_g = 26
            glyf, loca_offs = bytearray(), [0, 0]
            hmtx = bytearray(struct.pack(">Hh", upem, 0))
            groups = []
            for idx in range(1, n_g):
                cp = 0x4E00 + idx
                xmin, ymin, xmax, ymax = [int(v * upem) for v in bbox_r]
                hmtx += struct.pack(">Hh", upem, xmin)
                groups.append((cp, cp, idx))
                rec = bytearray(struct.pack(">hhhhh", len(contour_pts), xmin, ymin, xmax, ymax))
                end_i = -1
                for c in contour_pts:
                    end_i += c
                    rec += struct.pack(">H", end_i)
                rec += struct.pack(">H", 0)
                while len(rec) % 4:
                    rec += b"\x00"
                glyf += rec
                loca_offs.append(len(glyf))
            head = bytearray(54)
            struct.pack_into(">H", head, 18, upem)
            struct.pack_into(">h", head, 50, 1)
            hhea = bytearray(36)
            struct.pack_into(">H", hhea, 34, n_g)
            maxp = struct.pack(">IH", 0x00010000, n_g)
            loca = b"".join(struct.pack(">I", o) for o in loca_offs)
            csub = struct.pack(">HHIII", 12, 0, 16 + len(groups) * 12, 0, len(groups)) + b"".join(struct.pack(">III", a, b, g) for a, b, g in groups)
            cmap = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + csub
            return [
                (b"cmap", cmap), (b"glyf", bytes(glyf)), (b"head", bytes(head)),
                (b"hhea", bytes(hhea)), (b"hmtx", bytes(hmtx)), (b"loca", loca),
                (b"maxp", maxp), (b"name", pack_name(fam)),
            ]

        def build_sfnt(tables, sfnt_ver=b"\x00\x01\x00\x00"):
            off = 12 + len(tables) * 16
            d, b = bytearray(), bytearray()
            for tag, blob in tables:
                d += struct.pack(">4sIII", tag, 0, off, len(blob))
                pad = (-len(blob)) % 4
                b += blob + b"\x00" * pad
                off += len(blob) + pad
            return struct.pack(">4sHHHH", sfnt_ver, len(tables), 0, 0, 0) + bytes(d) + bytes(b)

        def build_ttc(faces):
            # faces: list of table lists
            hdr_len = 12 + 4 * len(faces)
            dir_offs = []
            cur = hdr_len
            for tbls in faces:
                dir_offs.append(cur)
                cur += 12 + len(tbls) * 16
            body = bytearray()
            dirs = bytearray()
            for tbls in faces:
                dirs += struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tbls), 0, 0, 0)
                for tag, blob in tbls:
                    dirs += struct.pack(">4sIII", tag, 0, cur, len(blob))
                    pad = (-len(blob)) % 4
                    body += blob + b"\x00" * pad
                    cur += len(blob) + pad
            ttc_hdr = struct.pack(">4sHHI", b"ttcf", 1, 0, len(faces)) + b"".join(struct.pack(">I", o) for o in dir_offs)
            return ttc_hdr + bytes(dirs) + bytes(body)

        t0 = make_ttf_tables("FaceZero", (15, 9), (0.1, 0.0, 0.8, 0.7))
        t1 = make_ttf_tables("FaceOne", (12, 18, 7), (0.05, -0.05, 0.92, 0.85))
        ttc_path = self.work / "pair.ttc"
        ref_path = self.work / "ref_one.ttf"
        ttc_path.write_bytes(build_ttc([t0, t1]))
        ref_path.write_bytes(build_sfnt(t1))

        m0 = dam.font_info(ttc_path, face_index=0)
        m1 = dam.font_info(ttc_path, face_index=1)
        self.assertEqual((m0["family"], m0["face_count"], m0["face_index"]), ("FaceZero", 2, 0))
        self.assertEqual((m1["family"], m1["face_count"], m1["face_index"]), ("FaceOne", 2, 1))
        with self.assertRaises(ValueError):
            dam.font_info(ttc_path, face_index=2)

        cmp0 = dam.compare_fonts(ttc_path, ref_path, sample_size=20, suspect_face=0)
        cmp1 = dam.compare_fonts(ttc_path, ref_path, sample_size=20, suspect_face=1)
        self.assertEqual(cmp0["verdict"], "distinct_geometry")
        self.assertEqual(cmp1["verdict"], "high_similarity_suspected_clone")
        self.assertEqual(cmp1["suspect_face"], 1)
        self.assertEqual(cmp1["suspect_face_count"], 2)

        # Synthetic OTF (OTTO + CFF 1.0 CharStrings INDEX)
        def pack_cff_index(items):
            if not items:
                return struct.pack(">H", 0)
            offs, body = [1], bytearray()
            for it in items:
                body += it
                offs.append(len(body) + 1)
            return struct.pack(">HB", len(items), 2) + b"".join(struct.pack(">H", o) for o in offs) + bytes(body)

        def build_otf(charstring_lens, upem=1000):
            n_g = len(charstring_lens)
            cff_hdr = bytes([1, 0, 4, 2])
            name_idx = pack_cff_index([b"DemoOTF"])
            # Top DICT with 4-byte int (29 + int32) + operator 17 (CharStrings)
            placeholder_top = pack_cff_index([bytes([29]) + struct.pack(">i", 0) + bytes([17])])
            cs_offset = len(cff_hdr) + len(name_idx) + len(placeholder_top)
            top_idx = pack_cff_index([bytes([29]) + struct.pack(">i", cs_offset) + bytes([17])])
            cs_idx = pack_cff_index([b"\x0e" * ln for ln in charstring_lens])
            cff = cff_hdr + name_idx + top_idx + cs_idx

            head = bytearray(54)
            struct.pack_into(">H", head, 18, upem)
            hhea = bytearray(36)
            struct.pack_into(">H", hhea, 34, n_g)
            maxp = struct.pack(">IH", 0x00005000, n_g)
            hmtx = b"".join(struct.pack(">Hh", upem, int(0.05 * upem)) for _ in range(n_g))
            groups = [(0x4E00 + i, 0x4E00 + i, i) for i in range(1, n_g)]
            csub = struct.pack(">HHIII", 12, 0, 16 + len(groups) * 12, 0, len(groups)) + b"".join(struct.pack(">III", a, b, g) for a, b, g in groups)
            cmap = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + csub
            return build_sfnt([(b"CFF ", cff), (b"cmap", cmap), (b"head", bytes(head)), (b"hhea", bytes(hhea)), (b"hmtx", hmtx), (b"maxp", maxp)], sfnt_ver=b"OTTO")

        otf_a = self.work / "a.otf"
        otf_clone = self.work / "clone.otf"
        otf_diff = self.work / "diff.otf"
        lens_a = [4] + [20 + (i * 7) % 45 for i in range(1, 31)]
        lens_b = [4] + [80 + (i * 11) % 37 for i in range(1, 31)]
        otf_a.write_bytes(build_otf(lens_a))
        otf_clone.write_bytes(build_otf(lens_a))
        otf_diff.write_bytes(build_otf(lens_b))

        r_otf_clone = dam.compare_fonts(otf_clone, otf_a, sample_size=25)
        r_otf_diff = dam.compare_fonts(otf_diff, otf_a, sample_size=25)
        self.assertEqual(r_otf_clone["method"], "otf_cff_charstring_and_hmtx")
        self.assertEqual(r_otf_clone["exact_topology_match_rate"], 1.0)
        self.assertEqual(r_otf_clone["verdict"], "high_similarity_suspected_clone")
        self.assertEqual(r_otf_diff["method"], "otf_cff_charstring_and_hmtx")
        self.assertLess(r_otf_diff["exact_topology_match_rate"], 0.15)
        self.assertEqual(r_otf_diff["verdict"], "distinct_geometry")

    def test_dam_generate_reuse_toml_four_way_and_blocks_cc_on_marks(self):
        brand = {
            "meta": {"name": "Open Civic Kit"},
            "governance": {
                "assets_license": {
                    "marks": "restricted",
                    "content": "CC-BY-4.0",
                    "fonts": "OFL-1.1-no-RFN",
                    "code_tokens": "MIT",
                }
            },
            "assets": {"typefaces": [{"name": "Inter", "license": "OFL-1.1-no-RFN"}]},
        }
        inv = {"items": [{"path": "logo-full.svg", "license_slot": "marks"}, {"path": "Inter.ttf", "license_slot": "fonts"}]}
        toml_out = dam.generate_reuse_toml(brand, assets_inventory=inv)
        self.assertIn("version = 1", toml_out)
        self.assertIn('SPDX-License-Identifier = "LicenseRef-Brand-Trademark"', toml_out)
        self.assertIn('SPDX-License-Identifier = "OFL-1.1"', toml_out)
        self.assertIn('path = ["logo-full.svg"]', toml_out)
        self.assertIn('path = ["Inter.ttf"]', toml_out)

        bad_brand = {"governance": {"assets_license": {"marks": "CC-BY-4.0"}}}
        with self.assertRaises(ValueError):
            dam.generate_reuse_toml(bad_brand)

    def test_audit_open_fonts_offline_and_media_specs_catalog_integrity(self):
        from tools import audit_open_fonts

        res = audit_open_fonts.audit_offline()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])

        raw = (ROOT / "catalog/media-specs.json").read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        specs = json.loads(raw.decode("utf-8"))
        self.assertEqual(specs["$spec"], "vintelligence-media-specs/1.0")
        for key in ("print", "bindings", "publishing", "digital", "docs"):
            self.assertTrue(specs.get(key), key)
