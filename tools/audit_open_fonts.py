#!/usr/bin/env python3
"""Optional maintainer audit script for catalog/open-fonts.json (Python 3.8+ stdlib only).

Usage:
  python tools/audit_open_fonts.py --offline
  python tools/audit_open_fonts.py --online [--limit 30] [--workers 8]

Not invoked by offline CI; run manually before cutting a release to catch upstream URL
or license/RFN drift.
"""
import argparse
import concurrent.futures
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog" / "open-fonts.json"
OPEN_SPDX_RE = re.compile(r"^(OFL-1\.1(-RFN|-no-RFN)?|Apache-2\.0|MIT|CC0-1\.0|IPA|Bitstream-Vera|GPL-.*|BSD-.*)$")


def _norm(s):
    return re.sub(r"[\s_\-]+", "", str(s or "")).lower()


def audit_offline(cat_path=CATALOG):
    raw = Path(cat_path).read_bytes()
    errors, warnings = [], []
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append("UTF-8 BOM detected")
    cat = json.loads(raw.decode("utf-8"))
    roles = set(cat.get("role_order", []))
    fonts = cat.get("fonts", [])
    denylist = cat.get("denylist", [])

    denied_keys = {_norm(k) for d in denylist for k in [d.get("family", ""), *d.get("aliases", [])] if _norm(k)}
    seen = {}
    for item in fonts:
        fam = item.get("family", "")
        nk = _norm(fam)
        if not nk:
            errors.append("font entry with empty family")
            continue
        if nk in seen:
            errors.append(f"duplicate family: {fam} vs {seen[nk]}")
        seen[nk] = fam
        if nk in denied_keys:
            errors.append(f"denylist overlap: {fam}")
        if item.get("role") not in roles:
            errors.append(f"{fam}: invalid role {item.get('role')!r}")
        spdx = item.get("spdx", "")
        if not OPEN_SPDX_RE.fullmatch(spdx):
            errors.append(f"{fam}: non-open SPDX {spdx!r}")
        if spdx == "OFL-1.1-RFN" and not item.get("rfn"):
            errors.append(f"{fam}: spdx=OFL-1.1-RFN but rfn is false")
        if spdx == "OFL-1.1-no-RFN" and item.get("rfn"):
            errors.append(f"{fam}: spdx=OFL-1.1-no-RFN but rfn is true")
        if item.get("rfn") and ("无保留字名" in item.get("mood", "") or "no-RFN" in item.get("mood", "")):
            warnings.append(f"{fam}: mood text contradicts rfn=true")
        if "This Font Software" in item.get("rfn_names", ""):
            warnings.append(f"{fam}: uncleaned OFL boilerplate inside rfn_names")
        url = item.get("upstream_url", "")
        if not url.startswith("https://"):
            errors.append(f"{fam}: upstream_url must use https:// ({url!r})")
        if not item.get("scripts") or not item.get("mood"):
            errors.append(f"{fam}: missing scripts or mood")

    for pair in cat.get("pairing_archetypes", []):
        for slot in ("display", "body", "mono", "cjk"):
            ref = pair.get(slot, "")
            if ref and _norm(ref) not in seen:
                errors.append(f"pairing {pair.get('id')}.{slot}: {ref!r} not found in fonts catalog")

    return {
        "ok": not errors,
        "fonts": len(fonts),
        "denylist": len(denylist),
        "pairings": len(cat.get("pairing_archetypes", [])),
        "errors": errors,
        "warnings": warnings,
    }


def _probe_url(entry, timeout=12):
    url = entry["upstream_url"]
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "vIntelligence-catalog-audit/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return entry["family"], url, resp.status, ""
    except urllib.error.HTTPError as exc:
        if exc.code == 405:
            req_get = urllib.request.Request(url, method="GET", headers={"User-Agent": "vIntelligence-catalog-audit/1.0"})
            try:
                with urllib.request.urlopen(req_get, timeout=timeout) as resp:
                    return entry["family"], url, resp.status, ""
            except Exception as inner:
                return entry["family"], url, 0, str(inner)
        return entry["family"], url, exc.code, f"HTTP {exc.code}"
    except Exception as exc:
        return entry["family"], url, 0, str(exc)


def audit_online(cat_path=CATALOG, limit=0, workers=8):
    cat = json.loads(Path(cat_path).read_text(encoding="utf-8"))
    fonts = cat.get("fonts", [])
    if limit > 0:
        fonts = fonts[:limit]
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for fam, url, status, err in pool.map(_probe_url, fonts):
            if status < 200 or status >= 400:
                failures.append({"family": fam, "url": url, "status": status, "error": err})
    return {"ok": not failures, "checked": len(fonts), "failures": failures}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", default=str(CATALOG))
    p.add_argument("--offline", action="store_true", help="Run offline structural and referential integrity checks")
    p.add_argument("--online", action="store_true", help="Probe live upstream_url reachability (manual maintenance)")
    p.add_argument("--limit", type=int, default=0, help="Limit number of URLs probed in --online mode")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--format", choices=("text", "json"), default="text")
    args = p.parse_args()
    if not args.offline and not args.online:
        args.offline = True

    report = {}
    ok = True
    if args.offline:
        res = audit_offline(args.catalog)
        report["offline"] = res
        ok = ok and res["ok"]
    if args.online:
        res = audit_online(args.catalog, limit=args.limit, workers=args.workers)
        report["online"] = res
        ok = ok and res["ok"]
    report["ok"] = ok

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False))
    else:
        if "offline" in report:
            o = report["offline"]
            print(f"[offline] fonts={o['fonts']} denylist={o['denylist']} pairings={o['pairings']} errors={len(o['errors'])} warnings={len(o['warnings'])}")
            for e in o["errors"]:
                print("  ERROR:", e)
            for w in o["warnings"]:
                print("  WARN:", w)
        if "online" in report:
            n = report["online"]
            print(f"[online] checked={n['checked']} failures={len(n['failures'])}")
            for f in n["failures"]:
                print(f"  FAIL: {f['family']} ({f['url']}) -> {f['error']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
