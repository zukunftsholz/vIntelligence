#!/usr/bin/env python3
"""Optional local instruments. Start with skills/vintelligence/SKILL.md."""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

if __package__:
    from . import build_kit, dam, snapshot, vintelligence_contract, vintelligence_mcp, validate
    from .vintelligence_io import load, load_brand, save
else:
    import build_kit, dam, snapshot, vintelligence_contract, vintelligence_mcp, validate
    from vintelligence_io import load, load_brand, save

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".vintelligence" / "state.json"
GUIDE = ROOT / "skills" / "vintelligence" / "SKILL.md"


def _invalid_state_path(state_path):
    """Reject a --state that can never be written: dangling symlink, non-file, or non-directory parent."""
    if state_path.is_symlink() and not state_path.exists():
        return True
    if os.path.lexists(state_path) and not state_path.is_file():
        return True
    parent = state_path.parent
    while not os.path.lexists(parent) and parent != parent.parent:
        parent = parent.parent
    return not parent.is_dir()


def _check_state_path(args, state_path):
    state = state_path.resolve()
    suffix = state.suffix.lower()
    for key in ("draft", "anchors", "brand", "a", "b", "base", "incoming", "source", "target", "edition", "tokens", "figma", "assets", "o"):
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
        r"(?:(?:\bfont(?:-family)?\b|\btypeface\b|字体)\s*(?:[:：]|使用(?!了))|正文\s*使用(?!了))\s*"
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
    for key in ("status", "stage"):
        value = compact.get(key)
        if isinstance(value, str) and len(value) > 32:
            compact[key] = value[:32]
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            compact[key] = str(value)[:32]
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


_STYLE_SUFFIX_RE = re.compile(
    r"(?:regular|bold|italic|oblique|light|extralight|ultralight|thin|medium|semibold|demibold|extrabold|ultrabold|black|heavy|book|variable|vf|roman|condensed|narrow|expanded)+$",
    re.I,
)


def _norm_font_key(name):
    return re.sub(r"[\s_\-]+", "", str(name or "")).lower()


def _lookup_catalog_entry(names, index, allow_prefix=False):
    for raw in names:
        nk = _norm_font_key(raw)
        if not nk:
            continue
        if nk in index:
            return index[nk]
        stripped = _STYLE_SUFFIX_RE.sub("", nk)
        if stripped and stripped in index:
            return index[stripped]
        if allow_prefix:
            for key, item in index.items():
                min_len = 3 if any("\u4e00" <= ch <= "\u9fff" for ch in key) else 6
                if len(key) >= min_len and nk.startswith(key):
                    return item
    return None


def _suggest_open_fonts(target, catalog_fonts):
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in target)
    want_role = None
    if "文楷" in target or "楷" in target:
        want_role = "cjk-kai"
    elif "仿宋" in target:
        want_role = "cjk-fangsong"
    elif "宋" in target or "明朝" in target or "明體" in target:
        want_role = "cjk-serif"
    elif "黑" in target:
        want_role = "cjk-sans"
    elif "像素" in target or "pixel" in target.lower():
        want_role = "cjk-pixel" if has_cjk else "display"
    elif "mono" in target.lower() or "code" in target.lower() or "等宽" in target:
        want_role = "cjk-mono" if has_cjk else "mono"
    if want_role:
        hits = [f["family"] for f in catalog_fonts if f.get("role") == want_role]
        if hits:
            return hits[:4]
    if has_cjk:
        return [f["family"] for f in catalog_fonts if str(f.get("role", "")).startswith("cjk-")][:4]
    return []


def _emit_bounded_json(payload, list_key=None):
    def encode(obj):
        return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)

    data = dict(payload)
    text = encode(data)
    if len(text.encode("utf-8")) < 2046:
        print(text)
        return
    if list_key and isinstance(data.get(list_key), list):
        items = list(data[list_key])
        while items:
            items.pop()
            data[list_key] = items
            data["returned"] = len(items)
            data["truncated"] = True
            text = encode(data)
            if len(text.encode("utf-8")) < 2046:
                print(text)
                return
    compact = {k: v for k, v in data.items() if k != list_key}
    compact["truncated"] = True
    for key in ("errors", "warnings"):
        if key in compact and isinstance(compact[key], list):
            compact[key[:-1] + "_count"] = len(compact[key])
            compact[key] = [str(v)[:96] for v in compact[key][:1]]
    text = encode(compact)
    if len(text.encode("utf-8")) >= 2046:
        text = encode({k: compact.get(k) for k in ("status", "stage", "tier", "verdict", "truncated") if k in compact})
    print(text)


def fonts_cmd(args):
    """Read-only browser and T0-T3 verifier for catalog/open-fonts.json and local font binaries."""
    cat_path = ROOT / "catalog" / "open-fonts.json"
    if not cat_path.is_file():
        err = {"status": "error", "stage": "fonts", "errors": ["Missing catalog/open-fonts.json"], "artifacts": []}
        report(err, args.format)
        return 1
    cat = load(cat_path)
    fonts = cat.get("fonts", [])
    denylist = cat.get("denylist", [])
    allowed_idx = {}
    for item in fonts:
        for k in (item.get("family", ""), *item.get("aliases", [])):
            nk = _norm_font_key(k)
            if nk:
                allowed_idx[nk] = item
    denied_idx = {}
    for item in denylist:
        for k in (item.get("family", ""), *item.get("aliases", [])):
            nk = _norm_font_key(k)
            if nk:
                denied_idx[nk] = item

    if args.check:
        target = args.check.strip()
        p = Path(target)
        if p.is_file():
            try:
                fmeta = dam.font_info(p, face_index=getattr(args, "face_index", 0))
                issues = dam.audit_font_metadata(fmeta, filename=p.name)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                err = {"status": "error", "stage": "fonts check", "target": p.name, "errors": [str(exc)], "artifacts": []}
                report(err, args.format)
                return 1
            cand_names = [fmeta.get("family", ""), fmeta.get("full_name", ""), p.stem]
            d_hit = _lookup_catalog_entry(cand_names, denied_idx, allow_prefix=True)
            a_hit = _lookup_catalog_entry(cand_names, allowed_idx, allow_prefix=False)
            vend = fmeta.get("vendor_id", "").upper()
            is_t3 = bool(
                d_hit
                or fmeta.get("detected_license") in ("proprietary-hint", "UFL-1.0")
                or fmeta.get("forensic_leaks")
                or vend in dam._NEVER_OPEN_VENDOR_IDS
            )
            if is_t3:
                tier, status, rc = "T3", "error", 1
            elif a_hit and not issues:
                tier, status, rc = "T0", "ok", 0
            else:
                tier, status, rc = "T2", "warn", 0
            errors, warnings = [], []
            if d_hit:
                fam_disp = fmeta.get("family") or p.stem
                grp_tag = f"{fam_disp} (matched denylist group: {d_hit['family']})" if _norm_font_key(fam_disp) != _norm_font_key(d_hit["family"]) else d_hit["family"]
                errors.append(f"denylist: {grp_tag} ({d_hit.get('actual_license', '')}) - {d_hit.get('reason', '')}")
            if is_t3:
                for note in issues:
                    if note not in errors:
                        errors.append(note)
            else:
                warnings.extend(issues)
                if not a_hit and not warnings:
                    warnings.append("Unlisted binary: verify upstream buildable source repo (source_url + source_verified: true)")
            payload = {
                "status": status, "stage": "fonts check", "kind": "file", "target": p.name, "tier": tier,
                "family": fmeta.get("family") or p.stem, "container": fmeta.get("container", ""),
                "detected_license": fmeta.get("detected_license", ""), "vendor_id": fmeta.get("vendor_id", ""),
                "num_glyphs": fmeta.get("num_glyphs"), "created": fmeta.get("created", ""), "modified": fmeta.get("modified", ""),
                "catalog_match": a_hit["family"] if a_hit else "", "spdx": a_hit["spdx"] if a_hit else "",
                "upstream_url": a_hit["upstream_url"] if a_hit else "", "denylist_match": d_hit["family"] if d_hit else "",
                "errors": errors, "warnings": warnings,
            }
            if fmeta.get("face_count", 1) > 1:
                payload["face_index"] = fmeta.get("face_index", 0)
                payload["face_count"] = fmeta["face_count"]
            if args.format == "json":
                _emit_bounded_json(payload)
            else:
                bar = "====" if status == "ok" else "...."
                print(f"[{bar}] {tier} · {payload['family']} ({p.name})")
                print(f"container={payload['container']} · lic={payload['detected_license'] or 'unknown'} · vendor={payload['vendor_id'] or '?'} · glyphs={payload['num_glyphs'] or '?'}")
                if payload["created"] or payload["modified"]:
                    print(f"head created={payload['created'] or '?'} · modified={payload['modified'] or '?'}")
                if a_hit:
                    print(f"catalog={a_hit['family']} ({a_hit['spdx']}) · {a_hit['upstream_url']}")
                for msg in errors:
                    print("ERROR", msg)
                for msg in warnings:
                    print("WARNING", msg)
            return rc

        if p.suffix.lower() in dam.FONTS:
            err = {"status": "error", "stage": "fonts check", "target": target, "errors": ["Font file not found: " + target], "artifacts": []}
            report(err, args.format)
            return 1

        d_hit = _lookup_catalog_entry([target], denied_idx, allow_prefix=True)
        a_hit = _lookup_catalog_entry([target], allowed_idx, allow_prefix=False)
        if d_hit:
            grp_label = (
                f"{target}（命中警示组 {d_hit['family']} · {d_hit.get('actual_license', '')}）"
                if _norm_font_key(target) != _norm_font_key(d_hit["family"])
                else f"{d_hit['family']} ({d_hit.get('actual_license', '')})"
            )
            payload = {
                "status": "error", "stage": "fonts check", "kind": "name", "target": target, "tier": "T3",
                "denylist_match": d_hit["family"], "actual_license": d_hit.get("actual_license", ""),
                "errors": [f"{grp_label}: {d_hit.get('reason', '')}"],
                "warnings": [], "suggestions": _suggest_open_fonts(target, fonts),
            }
            rc = 1
        elif a_hit:
            payload = {
                "status": "ok", "stage": "fonts check", "kind": "name", "target": target, "tier": "T0",
                "family": a_hit["family"], "spdx": a_hit["spdx"], "rfn": a_hit.get("rfn", False),
                "role": a_hit["role"], "scripts": a_hit["scripts"], "variable": a_hit.get("variable", False),
                "mood": a_hit.get("mood", ""), "upstream_url": a_hit.get("upstream_url", ""),
                "errors": [], "warnings": [],
            }
            rc = 0
        else:
            warns = ["未收录于 catalog/open-fonts.json（默认不信任：须核验一手源码仓、二进制 name 表与社区争议）"]
            if dam._CJK_MIMIC_SUFFIX_RE.search(target):
                warns.append("字名含高信誉开源中文后缀（文楷/思源/更纱/仿宋等），高度警惕专有字体改名套壳；有字体文件时请运行 fonts --check <file> 与 compare-fonts")
            payload = {
                "status": "warn", "stage": "fonts check", "kind": "name", "target": target, "tier": "T2",
                "errors": [], "warnings": warns, "suggestions": _suggest_open_fonts(target, fonts),
            }
            rc = 0
        if args.format == "json":
            _emit_bounded_json(payload)
        else:
            bar = "====" if payload["status"] == "ok" else "...."
            print(f"[{bar}] {payload['tier']} · {target}")
            if a_hit:
                vf = " · VF" if a_hit.get("variable") else ""
                print(f"{a_hit['family']} · {a_hit['role']} · {a_hit['spdx']}{vf} · scripts={','.join(a_hit['scripts'])}")
                print(f"mood: {a_hit.get('mood', '')}")
                print(f"upstream: {a_hit.get('upstream_url', '')}")
            for msg in payload["errors"]:
                print("ERROR", msg)
            for msg in payload["warnings"]:
                print("WARNING", msg)
            if payload.get("suggestions"):
                print("T0 alternatives:", ", ".join(payload["suggestions"]))
        return rc

    if args.pairings:
        pairs = cat.get("pairing_archetypes", [])
        payload = {"status": "ok", "stage": "fonts pairings", "total": len(pairs), "pairings": pairs}
        if args.format == "json":
            _emit_bounded_json(payload, list_key="pairings")
        else:
            print(f"[====] ok · {len(pairs)} open-source pairing archetypes (anti-collapse)")
            for item in pairs:
                print(f"  {item['id']:22s} display={item['display']} | body={item['body']} | mono={item['mono']} | cjk={item['cjk']}")
                print(f"    {item['mood']}")
        return 0

    role_order = set(cat.get("role_order", []))
    matched = []
    for item in fonts:
        if args.role:
            rq = args.role.strip().lower()
            ir = item.get("role", "").lower()
            if (rq in role_order and ir != rq) or (rq not in role_order and rq not in ir):
                continue
        if args.script:
            sq = args.script.strip().lower()
            isc = {s.lower() for s in item.get("scripts", [])}
            if sq == "cjk":
                if not (isc & {"hans", "hant", "jpan", "kore"}):
                    continue
            elif sq not in isc:
                continue
        if args.spdx:
            spq = args.spdx.strip().lower()
            if spq not in item.get("spdx", "").lower():
                continue
        if args.variable and not item.get("variable"):
            continue
        if args.mood:
            mq = args.mood.strip().lower()
            hay = " ".join([item.get("family", ""), *item.get("aliases", []), item.get("mood", ""), item.get("designer", ""), item.get("notes", "")]).lower()
            if mq not in hay:
                continue
        matched.append(item)

    limit = max(1, args.limit)
    shown = matched[:limit]
    compact_rows = [
        {"family": f["family"], "role": f["role"], "spdx": f["spdx"],
         "scripts": f["scripts"], "variable": bool(f.get("variable")), "mood": f.get("mood", "")[:48]}
        for f in shown
    ]
    payload = {
        "status": "ok", "stage": "fonts", "catalog_total": len(fonts),
        "total_matches": len(matched), "returned": len(compact_rows),
        "truncated": len(matched) > len(compact_rows), "items": compact_rows,
    }
    if args.format == "json":
        _emit_bounded_json(payload, list_key="items")
    else:
        print(f"[====] ok · fonts ({len(shown)}/{len(matched)} matched, catalog={len(fonts)} T0 families)")
        for f in shown:
            vf = " [VF]" if f.get("variable") else ""
            print(f"  {f['family']:28s} {f['role']:16s} {f['spdx']:15s} {','.join(f['scripts'])}{vf}")
            if f.get("mood"):
                print(f"    {f['mood']}")
        if len(matched) > len(shown):
            print(f"  ... {len(matched) - len(shown)} more (raise --limit or narrow with --role/--script/--mood)")
    return 0


def compare_fonts_cmd(args):
    """Read-only stratified-sampling geometry & metric comparison between two local font files."""
    try:
        res = dam.compare_fonts(
            args.suspect, args.reference, sample_size=args.samples,
            suspect_face=getattr(args, "suspect_face", 0),
            reference_face=getattr(args, "reference_face", 0),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        err = {"status": "error", "stage": "compare-fonts", "errors": [str(exc)], "artifacts": []}
        report(err, args.format)
        return 1
    flagged = res["verdict"] in ("high_similarity_suspected_clone", "partial_overlap_check_derivation", "metrics_similar_verify_outlines")
    payload = {"status": "warn" if flagged else "ok", "stage": "compare-fonts", **res}
    if args.format == "json":
        _emit_bounded_json(payload)
    else:
        bar = "...." if flagged else "===="
        print(f"[{bar}] {res['verdict']} · {res['suspect']} vs {res['reference']}")
        print(f"method={res['method']} · shared={res['shared_codepoints']} (CJK={res['cjk_shared_codepoints']}) · sampled={res['sampled_glyphs']} (CJK={res['cjk_sampled']}) · compared={res['non_empty_compared']}")
        if res["exact_topology_match_rate"] is not None and res["bbox_width_match_rate"] is not None:
            print(f"exact_topology={res['exact_topology_match_rate'] * 100:.1f}% · bbox_width={res['bbox_width_match_rate'] * 100:.1f}% · advance_width={res['advance_width_match_rate'] * 100:.1f}%")
        elif res["exact_topology_match_rate"] is not None:
            print(f"cff_charstring_match={res['exact_topology_match_rate'] * 100:.1f}% · advance_lsb_match={res['advance_width_match_rate'] * 100:.1f}%")
        else:
            print(f"advance_lsb_match={res['advance_width_match_rate'] * 100:.1f}% (outline tables unavailable in this container; compare raw TTF/OTF if needed)")
    return 0


def specs_cmd(args):
    """Read-only lookup for catalog/media-specs.json (print formats, bindings, publishing zones, digital & docs themes)."""
    cat_path = ROOT / "catalog" / "media-specs.json"
    if not cat_path.is_file():
        report({"status": "error", "stage": "specs", "errors": ["Missing catalog/media-specs.json"], "artifacts": []}, args.format)
        return 1
    cat = load(cat_path)
    cats = ("print", "bindings", "publishing", "digital", "docs")
    wanted = (args.category,) if args.category else cats
    q = (args.query or "").strip().lower()
    rows = []
    for cname in wanted:
        for item in cat.get(cname, []):
            if q and q not in json.dumps(item, ensure_ascii=False).lower():
                continue
            row = dict(item, category=cname)
            rows.append(row)
    payload = {"status": "ok", "stage": "specs", "total": len(rows), "returned": len(rows), "items": rows}
    if args.format == "json":
        _emit_bounded_json(payload, list_key="items")
    else:
        print(f"[====] ok · media specs ({len(rows)} entries)")
        for r in rows:
            title = r.get("name") or r.get("standard") or r.get("id")
            print(f"  [{r['category']}] {r['id']} · {title}")
            note = r.get("notes") or r.get("creep_note") or ""
            if note:
                print(f"    {note}")
    return 0


def _atomic_write_text(out_path, text):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.parent / f".{out_path.name}.{os.getpid()}.tmp"
    try:
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, out_path)
    except OSError:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return out_path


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
    s = sub.add_parser("compile-tokens", help="Deterministically compile tokens.dtcg.json into isomorphic tokens.css")
    s.add_argument("tokens", help="Path to tokens.dtcg.json")
    s.add_argument("-o", help="Optional output CSS path (prints to stdout when omitted)")
    s.add_argument("--target", choices=list(vintelligence_contract.COMPILE_TARGETS), help="CSS bridge target (css, tailwind, docusaurus, vitepress)")
    s.add_argument("--tailwind", action="store_true", help="Shorthand for --target tailwind")
    s = sub.add_parser("tokens-to-figma", help="Export tokens.dtcg.json to Figma Variables JSON")
    s.add_argument("tokens", help="Path to tokens.dtcg.json")
    s.add_argument("-o", help="Optional output JSON path (prints to stdout when omitted)")
    s = sub.add_parser("tokens-from-figma", help="Import Figma Variables JSON into W3C DTCG JSON for diff-tokens")
    s.add_argument("figma", help="Path to Figma Variables JSON")
    s.add_argument("-o", help="Optional output DTCG JSON path (prints to stdout when omitted)")
    s = sub.add_parser("reuse-toml", help="Generate REUSE 3.3 REUSE.toml from four-way brand licensing")
    s.add_argument("brand", help="Path to brand.json")
    s.add_argument("--assets", help="Optional dam.scan_assets JSON inventory")
    s.add_argument("--holder", help="Optional SPDX-FileCopyrightText holder override")
    s.add_argument("-o", help="Optional output REUSE.toml path (prints to stdout when omitted)")
    s = sub.add_parser("specs", help="Query cross-media physical print, binding, publishing, digital & docs-theme specs")
    s.add_argument("--category", choices=["print", "bindings", "publishing", "digital", "docs"])
    s.add_argument("--query", help="Substring search across spec IDs, names, standards and notes")
    s = sub.add_parser("fonts", help="Browse verified T0 open-source fonts or check a font name / local font file")
    s.add_argument("--role", help="Filter by role (e.g. editorial-serif, cjk-kai, mono)")
    s.add_argument("--script", help="Filter by script (e.g. Hans, Hant, Jpan, Kore, CJK, Latn, Arab)")
    s.add_argument("--spdx", help="Filter by SPDX license (e.g. OFL-1.1-no-RFN, Apache-2.0, IPA)")
    s.add_argument("--variable", action="store_true", help="Only show variable fonts")
    s.add_argument("--mood", help="Substring search across family, aliases, mood, designer")
    s.add_argument("--pairings", action="store_true", help="Show curated anti-collapse pairing archetypes")
    s.add_argument("--check", help="Verify a font family name or local font file against T0-T3 trust tiers")
    s.add_argument("--face-index", type=int, default=0, help="TTC subfont index when checking .ttc files (default: 0)")
    s.add_argument("--limit", type=int, default=16, help="Max font rows to return (default: 16)")
    s = sub.add_parser("compare-fonts", help="Stratified-sampling contour/metric comparison to detect renamed font clones")
    s.add_argument("suspect", help="Suspect font file (.ttf/.otf/.ttc/.woff)")
    s.add_argument("reference", help="Reference commercial or upstream font file (.ttf/.otf/.ttc/.woff)")
    s.add_argument("--samples", type=int, default=128, help="Max stratified glyph samples (default: 128)")
    s.add_argument("--suspect-face", type=int, default=0, help="TTC face index for suspect font (default: 0)")
    s.add_argument("--reference-face", type=int, default=0, help="TTC face index for reference font (default: 0)")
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
    if a.cmd == "fonts":
        return fonts_cmd(a)
    if a.cmd == "compare-fonts":
        return compare_fonts_cmd(a)
    if a.cmd == "specs":
        return specs_cmd(a)
    if a.cmd == "compile-tokens" and not a.o:
        try:
            mode_target = a.target or ("tailwind" if a.tailwind else "css")
            css_text = vintelligence_contract.compile_tokens_css(a.tokens, target=mode_target)
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            report(dict(status="error", stage="compile-tokens", errors=[str(exc)], artifacts=[]), a.format)
            return 1
        if a.format == "json":
            _emit_bounded_json({"status": "ok", "stage": "compile-tokens", "source": Path(a.tokens).name,
                                "bytes": len(css_text.encode("utf-8")), "target": mode_target,
                                "tailwind": mode_target == "tailwind"})
        else:
            sys.stdout.write(css_text)
        return 0
    if a.cmd in ("tokens-to-figma", "tokens-from-figma") and not a.o:
        try:
            out_obj = (
                vintelligence_contract.export_figma_variables(a.tokens)
                if a.cmd == "tokens-to-figma"
                else vintelligence_contract.import_figma_variables(a.figma)
            )
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            report(dict(status="error", stage=a.cmd, errors=[str(exc)], artifacts=[]), a.format)
            return 1
        if a.format == "json":
            encoded = json.dumps(out_obj, ensure_ascii=False, indent=2)
            _emit_bounded_json({"status": "ok", "stage": a.cmd, "bytes": len(encoded.encode("utf-8")),
                                "collections": len(out_obj.get("collections", [])) if a.cmd == "tokens-to-figma" else None})
        else:
            print(json.dumps(out_obj, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "reuse-toml" and not a.o:
        try:
            bdata = load_brand(a.brand)
            inv = load(a.assets) if a.assets else None
            toml_text = dam.generate_reuse_toml(bdata, assets_inventory=inv, copyright_holder=a.holder)
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            report(dict(status="error", stage="reuse-toml", errors=[str(exc)], artifacts=[]), a.format)
            return 1
        if a.format == "json":
            _emit_bounded_json({"status": "ok", "stage": "reuse-toml", "brand": Path(a.brand).name,
                                "bytes": len(toml_text.encode("utf-8"))})
        else:
            sys.stdout.write(toml_text)
        return 0
    state_path = Path(a.state) if a.state else STATE
    if _invalid_state_path(state_path):
        report(dict(status="error", stage="inspect" if a.cmd == "inspect" else a.cmd,
                    errors=["Invalid --state path: " + str(state_path)], artifacts=[]), a.format)
        return 1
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
            if data.get("warnings"):
                extra["warnings"] = data["warnings"]
        elif a.cmd == "mcp":
            if not a.self_test:
                if hasattr(sys.stdout, "reconfigure"):
                    sys.stdout.reconfigure(encoding="utf-8")
                try:
                    vintelligence_mcp.serve(getattr(sys.stdin, "buffer", sys.stdin), sys.stdout, state_path=state_path)
                except (OSError, ValueError, TypeError, RecursionError) as exc:
                    print(str(exc), file=sys.stderr)
                    return 1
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
        elif a.cmd == "compile-tokens":
            inputs = (a.tokens,)
            mode_target = a.target or ("tailwind" if a.tailwind else "css")
            css_text = vintelligence_contract.compile_tokens_css(a.tokens, target=mode_target)
            out_path = _atomic_write_text(a.o, css_text)
            paths = [out_path]
            extra["summary"] = f"compiled {Path(a.tokens).name} ({mode_target}) -> {out_path.name} ({len(css_text.encode('utf-8'))} bytes)"
        elif a.cmd == "tokens-to-figma":
            inputs = (a.tokens,)
            out_obj = vintelligence_contract.export_figma_variables(a.tokens)
            out_path = Path(a.o)
            save(out_path, out_obj)
            paths = [out_path]
            extra["summary"] = f"exported {len(out_obj['collections'])} Figma collections -> {out_path.name}"
        elif a.cmd == "tokens-from-figma":
            inputs = (a.figma,)
            out_obj = vintelligence_contract.import_figma_variables(a.figma)
            out_path = Path(a.o)
            save(out_path, out_obj)
            paths = [out_path]
            extra["summary"] = f"imported Figma variables -> {out_path.name}"
        elif a.cmd == "reuse-toml":
            inputs = [p for p in (a.brand, a.assets) if p]
            brand = load_brand(a.brand)
            inv = load(a.assets) if a.assets else None
            toml_text = dam.generate_reuse_toml(brand, assets_inventory=inv, copyright_holder=a.holder)
            out_path = _atomic_write_text(a.o, toml_text)
            paths = [out_path]
            extra["summary"] = f"generated REUSE 3.3 {out_path.name} ({len(toml_text.encode('utf-8'))} bytes)"
        result = state_update("error" if rc else "ok", stage, brand, paths, inputs, artifact_root,
                              state_path=state_path, extra=extra)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        result = dict(status="error", stage=stage, errors=[str(exc)], warnings=[], artifacts=[])
        try:
            save(state_path, result)
        except (OSError, ValueError) as state_error:
            if str(state_error) not in result["errors"]:
                result["errors"].append(str(state_error))
        rc = 1
    report(result, a.format)
    return rc


if __name__ == "__main__":
    sys.exit(main())
