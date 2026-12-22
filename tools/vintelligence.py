#!/usr/bin/env python3
"""Optional local instruments. Start with skills/vintelligence/SKILL.md."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

if __package__:
    from . import build_kit, dam, snapshot, vintelligence_mcp, validate
    from .vintelligence_io import load, load_brand, save
else:
    import build_kit, dam, snapshot, vintelligence_mcp, validate
    from vintelligence_io import load, load_brand, save

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".vintelligence" / "state.json"
GUIDE = ROOT / "skills" / "vintelligence" / "SKILL.md"


def _check_state_path(args, state_path):
    state = state_path.resolve()
    suffix = state.suffix.lower()
    for key in ("draft", "anchors", "brand", "a", "b", "base", "incoming", "source", "target", "edition", "o"):
        value = getattr(args, key, None)
        if not value:
            continue
        path = Path(value).resolve()
        protected = (key in ("edition", "o") or (key == "source" and suffix in dam.EXTENSIONS)
                     or (key == "target" and suffix == ".html"))
        if path == state or (protected and path in state.parents):
            raise ValueError("Keep --state separate from input and delivery files: " + str(state))


def state_update(status, stage, brand=None, artifacts=(), inputs=(), artifact_root=None, state_path=None, extra=None):
    brand = brand or {}
    meta = brand.get("meta", {})
    matrix = list(validate.contrast_matrix(brand))
    counts = {grade: sum(row[3] == grade for row in matrix)
              for grade in ("PASS AAA", "PASS AA", "PASS LARGE", "PASS", "FAIL")}
    digest = hashlib.sha256()
    for path in inputs:
        path = Path(path)
        if len(inputs) > 1:
            digest.update(path.stat().st_size.to_bytes(8, "big"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1048576), b""):
                digest.update(chunk)
    result = {
        "status": status, "stage": stage,
        "org_scale": meta.get("org_scale"),
        "lifecycle_state": meta.get("lifecycle_state"),
        "contrast_summary": counts,
        "artifacts": [{"name": p.relative_to(artifact_root).as_posix() if artifact_root else p.name,
                       "bytes": p.stat().st_size} for p in map(Path, artifacts)],
        "input_sha256": digest.hexdigest() if inputs else "",
        "swatches": sorted({c[k] for c in brand.get("assets", {}).get("colors", [])
                            for k in ("hex", "dark_hex") if validate.is_hex(c.get(k))}),
        "contrast_matrix": matrix,
    }
    if extra:
        result.update(extra)
    return save(state_path or STATE, result)


def strip_cmd(src, out):
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Use a fresh directory for draft isolation")
    text = Path(src).read_text(encoding="utf-8-sig")
    fonts = re.findall(
        r"(?:\bfont(?:-family)?\b|\btypeface\b|字体|正文)\s*(?:[:：]|使用)\s*"
        r"['\"「『]?([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 ._-]*)",
        text, re.I,
    )
    anchors = {
        "hex": sorted({c.upper() for c in validate.HEX_RE.findall(text)}),
        "fonts": sorted({f.strip(" '\"\t\r\n」』,，。；;") for f in fonts if f.strip(" '\"\t\r\n」』,，。；;")}),
        "dimensions": sorted(set(re.findall(
            r"\d+(?:\.\d+)?(?:px|rem|em|pt|mm|cm|in|dpi|ppi|vw|vh|%|x|字|ch)(?![a-z])",
            text, re.I,
        ))),
    }
    save(out / "visual-anchors.json", anchors)
    (out / "quarantined-ai-prose.md").write_text(
        "# QUARANTINED AI PROSE\n\nDo not copy into L0 or L1.\n\n" + text, encoding="utf-8")
    return anchors


def reanchor_cmd(anchors, out):
    tpl = (ROOT / "templates" / "intent-reanchor-sheet.md").read_text(encoding="utf-8")
    if anchors:
        a = load(anchors)
        if not isinstance(a, dict):
            raise ValueError("Expected an anchor object")
        for key in ("hex", "fonts"):
            values = a.get(key, [])
            if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
                raise ValueError(f"Expected a list of strings in anchors.{key}")
        extra = [f"- [ ] `{x}` — {kind}" for kind, values in
                 (("color", a.get("hex", [])), ("font", a.get("fonts", [])))
                 for x in values if f"`{x}`" not in tpl]
        tpl = tpl.replace("\n## 2.", "\n" + "\n".join(extra) + "\n\n## 2.", 1)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        stream.write(tpl)


def _telemetry(result):
    def encode(data):
        return json.dumps(data, separators=(",", ":"), ensure_ascii=False)

    compact = {k: v for k, v in result.items() if k not in ("swatches", "contrast_matrix")}
    text = encode(compact)
    if len(text.encode("utf-8")) < 2046:
        return text
    compact["truncated"] = True
    compact["artifact_count"] = len(result["artifacts"])
    compact["artifacts"] = []
    for key in ("errors", "warnings"):
        details = result.get(key, [])
        compact[key[:-1] + "_count"] = len(details)
        compact[key] = [str(v)[:96] for v in details[:1]]
    if "diff" in result:
        diff = result["diff"]
        compact["diff"] = {k + "_count": len(diff.get(k, [])) for k in ("added", "removed", "changed")}
    text = encode(compact)
    if len(text.encode("utf-8")) >= 2046:
        return encode({k: compact[k] for k in ("status", "stage", "error_count", "warning_count", "truncated")})
    return text


def report(result, fmt):
    if fmt == "json":
        print(_telemetry(result))
        return
    bar = "====" if result["status"] == "ok" else "...."
    print(f"[{bar}] {result['status']} · {result['stage']}")
    if result.get("org_scale"):
        print(f"scale={result['org_scale']} · state={result['lifecycle_state']}")
    if result.get("summary"):
        print(result["summary"])
    for key in ("errors", "warnings"):
        for message in result.get(key, []):
            print(key[:-1].upper(), message)
    for color in result.get("swatches", []):
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        print(f"\033[48;2;{r};{g};{b}m    \033[0m {color}")
    if result.get("contrast_matrix"):
        print("WCAG 2.2 · contrast matrix")
    for fg, bg, ratio, grade in result.get("contrast_matrix", []):
        print(f"  {fg} / {bg}  {ratio:.2f}:1  {grade}")
    for item in result["artifacts"]:
        print(f"  {item['name']}  {item['bytes']} bytes")


def _hoist_global_flags(raw):
    hoisted, rest = [], []
    i = 0
    while i < len(raw):
        arg = raw[i]
        if arg in ("--format", "--state") and i + 1 < len(raw):
            hoisted.extend([arg, raw[i + 1]])
            i += 2
        elif arg.startswith("--format=") or arg.startswith("--state="):
            hoisted.append(arg)
            i += 1
        else:
            rest.append(arg)
            i += 1
    return hoisted + rest


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    raw = _hoist_global_flags(sys.argv[1:])
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--format", choices=["tui", "json"], default="tui")
    p.add_argument("--state", help="Optional project-scoped state.json path")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("guide", help="Read the portable authoring instructions (default)")
    s = sub.add_parser("strip"); s.add_argument("draft"); s.add_argument("-o", required=True)
    s = sub.add_parser("reanchor"); s.add_argument("--anchors"); s.add_argument("-o", required=True)
    s = sub.add_parser("build", help="Copy a reviewed public edition to a new directory")
    s.add_argument("edition"); s.add_argument("-o", required=True)
    s.add_argument("--with-motion", action="store_true")
    s = sub.add_parser("compare", help="View two offline HTML works side by side without scripts")
    s.add_argument("a"); s.add_argument("b"); s.add_argument("-o", required=True)
    s = sub.add_parser("contract", help="Check DESIGN.md / tokens.dtcg.json / Figma-Stitch round-trip contract")
    s.add_argument("edition"); s.add_argument("--strict", action="store_true")
    s = sub.add_parser("diff-tokens", help="Diff baseline vs incoming tokens.dtcg.json for Figma/Stitch round-trip")
    s.add_argument("base"); s.add_argument("incoming"); s.add_argument("--brand")
    sub.add_parser("inspect")
    assets = sub.add_parser("assets").add_subparsers(dest="action", required=True)
    s = assets.add_parser("scan")
    s.add_argument("source")
    s.add_argument("--brand")
    s.add_argument("-o", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("target")
    s.add_argument("--brand")
    s.add_argument("--viewport", default="1280x720", help="Viewport WxH (e.g. 1280x720 or 390x844)")
    s.add_argument("--print-pdf", action="store_true", help="Export @page PDF instead of PNG")
    s.add_argument("--color-scheme", choices=["light", "dark"], default="light")
    s.add_argument("--reduced-motion", action="store_true")
    s.add_argument("-o", required=True)
    s = sub.add_parser("mcp")
    s.add_argument("--self-test", action="store_true")
    a = p.parse_args(raw)
    if a.cmd in (None, "guide"):
        print(json.dumps({"guide": GUIDE.relative_to(ROOT).as_posix()}) if a.format == "json"
              else GUIDE.read_text(encoding="utf-8"))
        return 0
    state_path = Path(a.state) if a.state else STATE
    if a.cmd == "inspect":
        try:
            result = load(state_path) if state_path.exists() else dict(status="empty", stage="inspect", artifacts=[])
            if not isinstance(result, dict) or not {"status", "stage", "artifacts"} <= result.keys():
                raise ValueError("Invalid project state: " + str(state_path))
            report(result, a.format)
            return 0
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report(dict(status="error", stage="inspect", errors=[str(exc)], artifacts=[]), a.format)
            return 1
    try:
        _check_state_path(a, state_path)
    except (ValueError, OSError) as exc:
        report(dict(status="error", stage=a.cmd, errors=[str(exc)], artifacts=[]), a.format)
        return 1
    extra = {}
    rc, brand, paths, inputs, stage = 0, None, [], (), a.cmd
    artifact_root = None
    try:
        if a.cmd in ("assets", "snapshot"):
            stage = "assets " + a.action if a.cmd == "assets" else a.cmd
            out = Path(a.o)
            inputs = [a.brand] if a.brand else []
            brand = load_brand(a.brand) if a.brand else None
        if a.cmd == "assets":
            if out.exists():
                raise ValueError("Choose a new asset inventory path")
            data = dam.scan_assets(a.source, brand)
            inputs.extend(Path(a.source) / item["path"] for item in data["items"])
            save(out, data, exclusive=True)
            paths = [out]
        elif a.cmd == "snapshot":
            m = re.fullmatch(r"(\d+)x(\d+)", a.viewport)
            if not m:
                raise ValueError("Viewport must be WxH, e.g. 1280x720")
            w, h = int(m.group(1)), int(m.group(2))
            inputs.extend(snapshot.targets(a.target))
            data = snapshot.capture_snapshots(
                a.target, out, width=w, height=h,
                print_pdf=a.print_pdf, color_scheme=a.color_scheme, reduced_motion=a.reduced_motion,
            )
            paths = [out / item["path"] for item in data["snapshots"]] + [out / "snapshots.json"]
            extra["backend"] = data["backend"]
        elif a.cmd == "mcp":
            if not a.self_test:
                sys.stdin.reconfigure(encoding="utf-8")
                vintelligence_mcp.serve(sys.stdin, sys.stdout, state_path=state_path)
                return 0
            extra["summary"] = vintelligence_mcp.self_test(state_path)
        elif a.cmd == "strip":
            inputs = (a.draft,)
            strip_cmd(a.draft, a.o)
            paths = [Path(a.o) / name for name in ("visual-anchors.json", "quarantined-ai-prose.md")]
        elif a.cmd == "reanchor":
            inputs = (a.anchors,) if a.anchors else (ROOT / "templates" / "intent-reanchor-sheet.md",)
            reanchor_cmd(a.anchors, a.o)
            paths = [a.o]
        elif a.cmd == "build":
            inputs, paths = build_kit.package(a.edition, a.o, a.with_motion)
            artifact_root = Path(a.o).resolve()
        elif a.cmd == "compare":
            inputs = (a.a, a.b)
            build_kit.compare(a.a, a.b, a.o)
            paths = [a.o]
        elif a.cmd == "contract":
            res = validate.validate_contract(a.edition, strict=a.strict)
            inputs = [Path(a.edition) / name for name in ("tokens.dtcg.json", "DESIGN.md", "tokens.css", "components.manifest.json")
                      if (Path(a.edition) / name).is_file()]
            extra["contract"] = res["summary"]
            extra["contrast_checks"] = res.get("contrast_checks", [])
            extra["errors"] = res["errors"]
            extra["warnings"] = res["warnings"]
            extra["summary"] = (
                f"tokens={res['summary'].get('tokens', 0)} · "
                f"components={res['summary'].get('components', 0)} · "
                f"errors={len(res['errors'])} · warnings={len(res['warnings'])}"
            )
            if not res["ok"]:
                rc = 1
        elif a.cmd == "diff-tokens":
            inputs = [p for p in (a.base, a.incoming, a.brand) if p]
            if not all(Path(p).is_file() for p in inputs):
                inputs = []
            res = validate.diff_tokens(a.base, a.incoming, brand_path=a.brand)
            extra["diff"] = {
                "added": res["added"],
                "removed": res["removed"],
                "changed": res["changed"],
                "changed_count": len(res["changed"]),
                "contrast_checks": res["contrast_checks"],
            }
            extra["errors"] = res["errors"]
            extra["warnings"] = res["warnings"]
            extra["summary"] = (
                f"added={len(res['added'])} · removed={len(res['removed'])} · "
                f"changed={len(res['changed'])} · errors={len(res['errors'])}"
            )
            if not res["ok"]:
                rc = 1
        result = state_update("error" if rc else "ok", stage, brand, paths, inputs, artifact_root,
                              state_path=state_path, extra=extra)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        result = dict(status="error", stage=stage, errors=[str(exc)], warnings=[], artifacts=[])
        try:
            save(state_path, result)
        except (OSError, ValueError) as state_error:
            result["errors"].append(str(state_error))
        rc = 1
    report(result, a.format)
    return rc


if __name__ == "__main__":
    sys.exit(main())
