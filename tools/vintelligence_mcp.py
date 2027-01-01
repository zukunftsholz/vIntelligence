"""Newline-delimited JSON-RPC over stdio."""
import argparse
import io
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __package__:
    from . import validate
else:
    import validate

TOOLS = []


def register(name, description, required=(), optional=(), bool_optional=(), int_optional=()):
    props = {key: {"type": "string"} for key in required + optional}
    for key in bool_optional:
        props[key] = {"type": "boolean"}
    for key in int_optional:
        props[key] = {"type": "integer"}
    TOOLS.append(dict(
        name="vintelligence_" + name,
        description=description,
        inputSchema=dict(type="object", properties=props, required=list(required), additionalProperties=False),
    ))


register("guide", "Read the portable authoring workflow before making brand materials")
register("inspect", "Read last local command status, not a design verdict")
register("validate", "Check an optional structured brand index (returns structured JSON)", ("brand",),
         bool_optional=("strict", "release_check"))
register("check_contract", "Check DESIGN.md, tokens.dtcg.json, tokens.css & components.manifest.json for Figma/Stitch MCP round-trip fidelity",
         ("edition",), bool_optional=("strict",))
register("diff_tokens", "Diff baseline vs incoming tokens.dtcg.json for Figma/Stitch round-trip, blocking bare semantic hex and WCAG regressions",
         ("base", "incoming"), ("brand",))
register("strip_draft", "Quarantine draft prose and extract anchors", ("draft", "out"))
register("scan_assets", "Inventory assets into a JSON file", ("assets_dir", "out"), ("brand",))
register("build_kit", "Copy every file from a reviewed public static edition to a new directory",
         ("edition", "out"), bool_optional=("with_motion",))
register("fonts", "Browse 258 verified T0 open-source fonts, anti-collapse pairings, or check a font name / local binary against T0-T3 trust tiers",
         optional=("role", "script", "spdx", "mood", "check"), bool_optional=("variable", "pairings"), int_optional=("limit", "face_index"))
register("compare_fonts", "Stratified-sampling seek-only contour/metric comparison between two local font files to detect renamed clones",
         ("suspect", "reference"), int_optional=("samples", "suspect_face", "reference_face"))
register("specs", "Query verified cross-media physical specs (ISO print formats, binding gutters, ISSN/ISBN zones, PWA maskable, docs themes)",
         optional=("category", "query"))


def call(name, args, state_path=None):
    schema = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
    if not schema or not isinstance(args, dict) or not set(schema["required"]) <= args.keys():
        raise ValueError("Unknown tool or missing arguments")
    for key, value in args.items():
        if key not in schema["properties"]:
            raise ValueError("Invalid argument: " + key)
        expected = schema["properties"][key]["type"]
        if expected == "string" and not isinstance(value, str):
            raise ValueError("Invalid argument: " + key)
        if expected == "boolean" and not isinstance(value, bool):
            raise ValueError("Invalid argument: " + key)
        if expected == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
            raise ValueError("Invalid argument: " + key)

    if name == "vintelligence_guide":
        text = (HERE.parent / "skills" / "vintelligence" / "SKILL.md").read_text(encoding="utf-8")
        return dict(content=[dict(type="text", text=text)], isError=False)

    if name == "vintelligence_validate":
        res = validate.validate_file(args["brand"], strict=args.get("strict", False),
                                     release_check=args.get("release_check", False))
    elif name == "vintelligence_check_contract":
        res = validate.validate_contract(args["edition"], strict=args.get("strict", False))
    elif name == "vintelligence_diff_tokens":
        res = validate.diff_tokens(args["base"], args["incoming"], brand_path=args.get("brand"))
    else:
        return _run_cli(name, args, state_path)
    return dict(content=[dict(type="text", text=json.dumps(res, ensure_ascii=False))], isError=not res["ok"])


def _run_cli(name, args, state_path):
    read_only_font_tool = False
    if name == "vintelligence_inspect":
        cmd = ["inspect"]
    elif name == "vintelligence_strip_draft":
        cmd = ["strip", args["draft"], "-o", args["out"]]
    elif name == "vintelligence_scan_assets":
        cmd = ["assets", "scan", args["assets_dir"], "-o", args["out"]]
        if "brand" in args:
            cmd.extend(["--brand", args["brand"]])
    elif name == "vintelligence_fonts":
        read_only_font_tool = True
        cmd = ["fonts"]
        for opt in ("role", "script", "spdx", "mood", "check"):
            if opt in args and args[opt]:
                cmd.extend(["--" + opt, args[opt]])
        if args.get("variable"):
            cmd.append("--variable")
        if args.get("pairings"):
            cmd.append("--pairings")
        if "limit" in args:
            cmd.extend(["--limit", str(args["limit"])])
        if "face_index" in args:
            cmd.extend(["--face-index", str(args["face_index"])])
    elif name == "vintelligence_compare_fonts":
        read_only_font_tool = True
        cmd = ["compare-fonts", args["suspect"], args["reference"]]
        if "samples" in args:
            cmd.extend(["--samples", str(args["samples"])])
        if "suspect_face" in args:
            cmd.extend(["--suspect-face", str(args["suspect_face"])])
        if "reference_face" in args:
            cmd.extend(["--reference-face", str(args["reference_face"])])
    elif name == "vintelligence_specs":
        read_only_font_tool = True
        cmd = ["specs"]
        for opt in ("category", "query"):
            if opt in args and args[opt]:
                cmd.extend(["--" + opt, args[opt]])
    else:
        cmd = ["build", args["edition"], "-o", args["out"]]
        if args.get("with_motion"):
            cmd.append("--with-motion")

    if state_path is not None and not read_only_font_tool:
        cmd.extend(["--state", str(state_path)])
    run = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / "vintelligence.py"), "--format", "json", *cmd],
                         stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8")
    text = run.stdout.strip() or json.dumps(dict(status="error", errors=[run.stderr.strip()]), ensure_ascii=False)
    return dict(content=[dict(type="text", text=text)], isError=bool(run.returncode))


def respond(request, state_path=None):
    reply = {"jsonrpc": "2.0", "id": None}
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return dict(reply, error=dict(code=-32600, message="Invalid request"))
    if "id" not in request:
        return None
    reply["id"] = request["id"]
    method = request["method"]
    params = request.get("params", {})
    try:
        if not isinstance(params, dict):
            raise ValueError("Expected object params")
        if method == "initialize":
            result = dict(protocolVersion="2024-11-05", capabilities={"tools": {}}, serverInfo=dict(name="vintelligence", version="3.0"))
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            raw_args = params.get("arguments")
            result = call(params.get("name"), {} if raw_args is None else raw_args, state_path)
        elif method in ("notifications/initialized", "ping"):
            result = {}
        else:
            return dict(reply, error=dict(code=-32601, message="Method not found"))
        return dict(reply, result=result)
    except ValueError as exc:
        return dict(reply, error=dict(code=-32602, message=str(exc)))
    except OSError as exc:
        return dict(reply, error=dict(code=-32603, message=str(exc)))


def _reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _serialize_response(response):
    try:
        text = json.dumps(response, ensure_ascii=False, allow_nan=False)
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        return json.dumps(response, ensure_ascii=True, allow_nan=False)


def serve(source, sink, state_path=None):
    while True:
        try:
            raw = source.readline()
        except UnicodeDecodeError:
            response = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
            print(_serialize_response(response), file=sink, flush=True)
            continue
        if not raw:
            break
        try:
            line = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
            request = json.loads(line, parse_constant=_reject_constant)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
            response = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
        else:
            response = respond(request, state_path)
        if response is not None:
            print(_serialize_response(response), file=sink, flush=True)


def self_test(state_path=None):
    messages = [dict(id=1, method="initialize"), dict(method="notifications/initialized"),
                dict(id=2, method="tools/list"), dict(id=3, method="tools/call", params=dict(name="vintelligence_inspect"))]
    source = io.StringIO("".join(json.dumps(dict(m, jsonrpc="2.0")) + "\n" for m in messages))
    sink = io.StringIO()
    serve(source, sink, state_path)
    hello, listing, inspect = [json.loads(line)["result"] for line in sink.getvalue().splitlines()]
    if not hello["protocolVersion"] or len(listing["tools"]) != len(TOOLS) or inspect["isError"] or "status" not in json.loads(inspect["content"][0]["text"]):
        raise ValueError("MCP self-test failed")
    return f"PASS: initialize, {len(TOOLS)} tools, vintelligence_inspect"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    if parser.parse_args().self_test:
        print(self_test())
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        serve(getattr(sys.stdin, "buffer", sys.stdin), sys.stdout)
