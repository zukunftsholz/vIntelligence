import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import build_kit


ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-B", "-X", "utf8"]


class CliIntegrityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.state = self.work / "project.json"

    def cli(self, *args, expected=0, stdin=None):
        run = subprocess.run([*PYTHON, "-m", "tools.vintelligence", *map(str, args), "--state", str(self.state)],
                             cwd=ROOT, capture_output=True, encoding="utf-8", input=stdin)
        self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        return run.stdout

    def test_inspect_is_read_only_even_for_bad_state(self):
        self.assertEqual(json.loads(self.cli("inspect", "--format=json"))["status"], "empty")
        self.assertFalse(self.state.exists())
        for raw in (b"[", b"[]", b"{}"):
            self.state.write_bytes(raw)
            response = json.loads(self.cli("inspect", "--format=json", expected=1))
            self.assertTrue(response["errors"])
            self.assertEqual(self.state.read_bytes(), raw)

    def test_large_contract_errors_have_bounded_utf8_and_full_state(self):
        ed = shutil.copytree(ROOT / "templates", self.work / "edition")
        with (ed / "DESIGN.md").open("a", encoding="utf-8") as stream:
            for i in range(150):
                stream.write("\n{missing.token%d}" % i)
        out = self.cli("contract", ed, "--format", "json", expected=1)
        self.assertLess(len(out.encode("utf-8")), 2048)
        result = json.loads(out)
        self.assertEqual(result["error_count"], 150)
        self.assertIn("missing.token", result["errors"][0])
        self.assertEqual(len(json.loads(self.state.read_text(encoding="utf-8"))["errors"]), 150)
        self.assertIn("missing.token", self.cli("inspect"))

    def test_diff_preserves_changes_and_missing_file_diagnostics(self):
        base = ROOT / "templates/tokens.dtcg.json"
        incoming = self.work / "incoming.json"
        incoming.write_text(base.read_text(encoding="utf-8").replace("16px", "20px"), encoding="utf-8-sig")
        result = json.loads(self.cli("diff-tokens", base, incoming, "--format=json"))
        self.assertEqual(result["diff"]["changed"][0]["new"], "20px")
        data = json.loads(incoming.read_text(encoding="utf-8-sig"))
        data["numbers"] = {str(i): {"$type": "number", "$value": i} for i in range(500)}
        incoming.write_text(json.dumps(data), encoding="utf-8")
        out = self.cli("diff-tokens", base, incoming, "--format=json")
        self.assertLess(len(out.encode("utf-8")), 2048)
        self.assertEqual(json.loads(out)["diff"]["added_count"], 500)
        incoming.unlink()
        failed = json.loads(self.cli("diff-tokens", base, incoming, "--format=json", expected=1))
        self.assertIn(incoming.name, " ".join(failed["errors"]))

    def test_mcp_subprocess_returns_one_json_document_and_uses_project_state(self):
        request = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(
            name="vintelligence_strip_draft", arguments=dict(draft=str(self.work / "absent.md"), out=str(self.work / "out"))))
        inspect = dict(request, id=2, params=dict(name="vintelligence_inspect"))
        output = self.cli("mcp", stdin=json.dumps(request) + "\n" + json.dumps(inspect) + "\n")
        first, second = [json.loads(line)["result"] for line in output.splitlines()]
        self.assertTrue(first["isError"])
        error = json.loads(first["content"][0]["text"])
        self.assertIn("absent.md", error["errors"][0])
        self.assertEqual(json.loads(second["content"][0]["text"]), error)
        self.assertTrue(self.state.is_file())

    def test_invalid_draft_and_state_collision_preserve_input(self):
        draft = self.work / "draft.md"
        draft.write_bytes(b"\xff")
        dest = self.work / "isolation"
        self.cli("strip", draft, "-o", dest, expected=1)
        self.assertFalse(dest.exists())
        self.state = draft
        draft.write_bytes(b"paper #ffffff")
        self.cli("strip", draft, "-o", dest, expected=1)
        self.assertEqual(draft.read_bytes(), b"paper #ffffff")
        self.assertFalse(dest.exists())

    def test_state_cannot_overwrite_a_directory_input(self):
        folder = self.work / "source"
        folder.mkdir()
        out = self.work / "out"
        for name, args in (("logo.svg", ("assets", "scan")), ("deck.html", ("snapshot",))):
            self.state = folder / name
            self.state.write_bytes(b"original")
            error = json.loads(self.cli(*args, folder, "-o", out, "--format=json", expected=1))
            self.assertIn("--state", error["errors"][0])
            self.assertEqual(self.state.read_bytes(), b"original")
            self.assertFalse(out.exists())
        self.state = folder / "project.json"
        self.cli("assets", "scan", folder, "-o", out)
        self.assertTrue(self.state.is_file())

    def test_malformed_inputs_fail_before_writing_outputs(self):
        src, out = self.work / "source.json", self.work / "out"
        for data in ([], {"hex": "#111315"}, {"fonts": [None]}):
            src.write_text(json.dumps(data), encoding="utf-8")
            error = json.loads(self.cli("reanchor", "--anchors", src, "-o", out, "--format=json", expected=1))
            self.assertIn("anchor", error["errors"][0])
            self.assertFalse(out.exists())
        for key, value in (("meta", []), ("assets", None), ("assets", {"colors": [None]}),
                           ("assets", {"logos": {}}), ("assets", {"logos": [{"file": 1}]})):
            src.write_text(json.dumps({"$spec": "vintelligence/3.0", key: value}), encoding="utf-8")
            error = json.loads(self.cli("assets", "scan", self.work, "--brand", src, "-o", out,
                                        "--format=json", expected=1))
            self.assertIn(key, error["errors"][0])
            self.assertFalse(out.exists())

    def test_private_anchors_and_ledgers_do_not_ship(self):
        src = self.work / "edition"
        src.mkdir()
        for name in build_kit.CORE:
            (src / name).write_bytes(b"ok")
        (src / "nested").mkdir()
        for name in ("visual-anchors.json", "residue.json"):
            path = src / "nested" / name
            path.touch()
            with self.assertRaises(ValueError):
                build_kit.package(src, self.work / "public")
            path.unlink()

    def test_zero_viewport_is_rejected_before_capture(self):
        page = self.work / "specimen.html"
        page.write_text("<p>proof</p>", encoding="utf-8")
        out = self.work / "screens"
        response = self.cli("snapshot", page, "--viewport", "0x600", "-o", out, "--format=json", expected=1)
        self.assertIn("viewport", json.loads(response)["errors"][0].lower())
        self.assertFalse(out.exists())

    def test_mcp_stdio_survives_malformed_inputs(self):
        import io
        from tools import vintelligence_mcp

        raw = (
            b"\xff\xfe\n"
            b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":NaN}}\n'
            b'{"jsonrpc":"2.0","id":2,"method":"ping"}\n'
        )
        sink = io.StringIO()
        vintelligence_mcp.serve(io.BytesIO(raw), sink, state_path=self.state)
        lines = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["error"]["code"], -32700)
        self.assertEqual(lines[1]["error"]["code"], -32700)
        self.assertEqual(lines[2]["result"], {})

    def test_inspect_telemetry_stays_bounded_for_oversized_status_and_stage(self):
        self.state.write_text(json.dumps({
            "status": "x" * 3000,
            "stage": "y" * 3000,
            "artifacts": [],
            "errors": ["e" * 3000],
        }), encoding="utf-8")
        out = self.cli("inspect", "--format=json")
        self.assertLess(len(out.encode("utf-8")), 2048)
        payload = json.loads(out)
        self.assertLessEqual(len(payload["status"]), 32)
        self.assertLessEqual(len(payload["stage"]), 32)

    def test_invalid_state_path_rejected_before_command(self):
        draft = self.work / "draft.md"
        draft.write_text("主色 #1D4ED8", encoding="utf-8")
        out = self.work / "strip_out"
        self.state = self.work / "state_is_dir"
        self.state.mkdir()
        res = json.loads(self.cli("strip", draft, "-o", out, "--format=json", expected=1))
        self.assertIn("--state", res["errors"][0])
        self.assertFalse(out.exists())

    def test_snapshot_failure_leaves_no_output_directory(self):
        from unittest import mock
        from tools import snapshot

        page = self.work / "specimen.html"
        page.write_text("<!doctype html><p>proof</p>", encoding="utf-8")
        out = self.work / "screens"
        with mock.patch.object(snapshot, "find_browser", return_value="/fake/chrome"), \
             mock.patch.object(snapshot.subprocess, "run", side_effect=subprocess.CalledProcessError(1, ["chrome"])):
            with self.assertRaises(ValueError):
                snapshot.capture_snapshots(page, out)
        self.assertFalse(out.exists())
        self.assertEqual([p.name for p in self.work.iterdir() if p.is_dir()], [])

    def test_fonts_and_compare_fonts_cli_are_read_only_and_bounded(self):
        import struct

        out_list = self.cli("fonts", "--script", "Hans", "--limit", "100", "--format=json")
        self.assertLess(len(out_list.encode("utf-8")), 2048)
        listed = json.loads(out_list)
        self.assertEqual(listed["status"], "ok")
        self.assertGreaterEqual(listed["total_matches"], 20)
        self.assertFalse(self.state.exists())

        out_pairs = self.cli("fonts", "--pairings", "--format=json")
        self.assertLess(len(out_pairs.encode("utf-8")), 2048)
        self.assertEqual(len(json.loads(out_pairs)["pairings"]), 8)

        t0 = json.loads(self.cli("fonts", "--check", "LXGW WenKai", "--format=json"))
        self.assertEqual(t0["tier"], "T0")
        self.assertEqual(t0["spdx"], "OFL-1.1-RFN")

        t2 = json.loads(self.cli("fonts", "--check", "汀鹭文楷", "--format=json"))
        self.assertEqual(t2["tier"], "T2")
        self.assertEqual(t2["status"], "warn")
        self.assertTrue(any("改名套壳" in w for w in t2["warnings"]))
        self.assertIn("LXGW WenKai", t2["suggestions"])

        t3 = json.loads(self.cli("fonts", "--check", "仓耳今楷", "--format=json", expected=1))
        self.assertEqual(t3["tier"], "T3")
        self.assertEqual(t3["status"], "error")

        self.cli("fonts", "--check", str(self.work / "missing.ttf"), "--format=json", expected=1)

        # Minimal valid 2-glyph TTF for CLI compare-fonts smoke check
        def mini_ttf(upem=1000):
            head = bytearray(54)
            struct.pack_into(">H", head, 18, upem)
            struct.pack_into(">h", head, 50, 1)
            hhea = bytearray(36)
            struct.pack_into(">H", hhea, 34, 2)
            maxp = struct.pack(">IH", 0x00010000, 2)
            hmtx = struct.pack(">HhHh", upem, 0, int(0.6 * upem), int(0.05 * upem))
            glyf = struct.pack(">hhhhhHH", 1, int(0.05 * upem), 0, int(0.55 * upem), int(0.7 * upem), 7, 0)
            loca = struct.pack(">III", 0, 0, len(glyf))
            cmap = struct.pack(">HHHHI", 0, 1, 3, 10, 12) + struct.pack(">HHIIIIII", 12, 0, 28, 0, 1, 0x41, 0x41, 1)
            tables = [(b"cmap", cmap), (b"glyf", glyf), (b"head", bytes(head)), (b"hhea", bytes(hhea)), (b"hmtx", hmtx), (b"loca", loca), (b"maxp", maxp)]
            off = 12 + len(tables) * 16
            d, b = bytearray(), bytearray()
            for tag, blob in tables:
                d += struct.pack(">4sIII", tag, 0, off, len(blob))
                pad = (-len(blob)) % 4
                b += blob + b"\x00" * pad
                off += len(blob) + pad
            return struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0) + bytes(d) + bytes(b)

        fa, fb = self.work / "a.ttf", self.work / "b.ttf"
        fa.write_bytes(mini_ttf(1000))
        fb.write_bytes(mini_ttf(2048))
        out_cmp = self.cli("compare-fonts", fa, fb, "--samples", "32", "--format=json")
        self.assertLess(len(out_cmp.encode("utf-8")), 2048)
        cmp_res = json.loads(out_cmp)
        self.assertEqual(cmp_res["verdict"], "high_similarity_suspected_clone")
        self.assertEqual(cmp_res["exact_topology_match_rate"], 1.0)
        self.assertFalse(self.state.exists())

    def test_compile_tokens_cli_stdout_and_file_write(self):
        css_stdout = self.cli("compile-tokens", ROOT / "templates/tokens.dtcg.json")
        self.assertIn("--semantic-ink-primary: var(--primitive-color-neutral-900);", css_stdout)
        self.assertFalse(self.state.exists())

        out_json = self.cli("compile-tokens", ROOT / "templates/tokens.dtcg.json", "--tailwind", "--format=json")
        self.assertLess(len(out_json.encode("utf-8")), 2048)
        self.assertTrue(json.loads(out_json)["tailwind"])
        self.assertFalse(self.state.exists())

        dest = self.work / "compiled.css"
        self.cli("compile-tokens", ROOT / "templates/tokens.dtcg.json", "--tailwind", "-o", dest)
        self.assertTrue(dest.is_file())
        self.assertIn("@theme {", dest.read_text(encoding="utf-8"))
        self.assertTrue(self.state.is_file())

    def test_figma_bridge_reuse_toml_and_specs_cli_commands(self):
        # Read-only specs CLI stays bounded (< 2 KB) and never creates --state
        specs_out = self.cli("specs", "--category", "print", "--format=json")
        self.assertLess(len(specs_out.encode("utf-8")), 2048)
        self.assertGreaterEqual(json.loads(specs_out)["total"], 4)
        self.assertFalse(self.state.exists())

        # Compile-tokens supports docusaurus / vitepress targets
        vp_css = self.cli("compile-tokens", ROOT / "templates/tokens.dtcg.json", "--target", "vitepress")
        self.assertIn("--vp-c-brand-1: var(--semantic-brand-accent);", vp_css)
        self.assertFalse(self.state.exists())

        # Figma export -> import -> diff-tokens round-trip via CLI
        figma_out = self.work / "figma.json"
        imported_out = self.work / "imported.dtcg.json"
        self.cli("tokens-to-figma", ROOT / "templates/tokens.dtcg.json", "-o", figma_out)
        self.cli("tokens-from-figma", figma_out, "-o", imported_out)
        diff_res = json.loads(self.cli("diff-tokens", ROOT / "templates/tokens.dtcg.json", imported_out, "--format=json"))
        self.assertEqual(diff_res["status"], "ok")

        # REUSE.toml stdout stays read-only when -o is omitted
        reuse_brand = self.work / "brand_reuse.json"
        reuse_brand.write_text(json.dumps({
            "$spec": "vintelligence/3.0",
            "meta": {"name": "Civic Kit"},
            "governance": {"assets_license": {"marks": "restricted", "content": "CC-BY-4.0", "fonts": "OFL-1.1", "code_tokens": "MIT"}},
        }), encoding="utf-8")
        toml_stdout = self.cli("reuse-toml", reuse_brand)
        self.assertIn("LicenseRef-Brand-Trademark", toml_stdout)
        reuse_file = self.work / "REUSE.toml"
        self.cli("reuse-toml", reuse_brand, "-o", reuse_file)
        self.assertTrue(reuse_file.is_file())

    def test_fonts_check_alias_clarity_and_snapshot_file_output_guard(self):
        res_cal = json.loads(self.cli("fonts", "--check", "Calibri", "--format=json", expected=1))
        self.assertEqual(res_cal["tier"], "T3")
        self.assertIn("Calibri", res_cal["errors"][0])
        self.assertIn("Segoe UI", res_cal["errors"][0])

        page = self.work / "specimen.html"
        page.write_text("<!doctype html><p>proof</p>", encoding="utf-8")
        bad_out = self.work / "shot.png"
        res_snap = json.loads(self.cli("snapshot", page, "-o", bad_out, "--format=json", expected=1))
        self.assertIn("directory", res_snap["errors"][0].lower())
        self.assertFalse(bad_out.exists())
