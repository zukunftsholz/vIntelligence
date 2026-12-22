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
