"""Local asset inventory. Roles inferred from names are suggestions."""
import collections
import datetime
import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

if __package__:
    from .vintelligence_io import save as manifest
else:
    from vintelligence_io import save as manifest

FONTS = {".woff2", ".woff", ".ttf", ".otf", ".ttc"}
EXTENSIONS = FONTS | {".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".avif", ".pdf"}
SVG = "http://www.w3.org/2000/svg"
_FONT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "catalog" / "open-fonts.json"
_CATALOG_KNOWN_CACHE = None

_NAME_IDS = {
    0: "copyright",
    1: "family",
    4: "full_name",
    6: "postscript_name",
    8: "manufacturer",
    9: "designer",
    13: "license_description",
    14: "license_url",
    16: "typographic_family",
}
_OPEN_FONT_LICENSES = {"OFL-1.1", "Apache-2.0", "MIT", "IPA", "GPL-with-Font-Exception", "Arphic-PL", "Bitstream-Vera"}
_PROPRIETARY_VENDOR_IDS = {
    "ALIB", "APPL", "ARPH", "BTH", "DYNA", "FZ", "FZY", "HANY", "HTF",
    "HUAW", "HY", "LINO", "MF", "MORI", "OPPO", "ST", "TSGR", "XIAO", "ZH", "ZYEC",
}
_NEVER_OPEN_VENDOR_IDS = {"ALIB", "DYNA", "FZ", "FZY", "HANY", "HUAW", "HY", "MF", "OPPO", "TSGR", "XIAO", "ZH"}
_PROPRIETARY_EULA_RE = re.compile(
    r"(?:microsoft\.com/typography|apple\.com|monotype\.com|linotype\.com|fonts\.com|"
    r"foundertype\.com|hanyi\.com|dynacw\.com|morisawa\.co\.jp|adobe\.com/type/legal|"
    r"tsanger\.cn|makefont\.com|izihun\.com|developer\.huawei\.com|hyperos|alibabagroup|alibaba\.com)",
    re.I,
)
_NEVER_OPEN_FOUNDRY_RE = re.compile(
    r"(?:tsanger|仓耳|foundertype|founder\s*electronics|方正电子|hanyi|汉仪|dynacw|dynacomware|华康|"
    r"makefont|造字工房|izihun|字魂|harmonyos\s*sans|鸿蒙黑体|misans|小米兰亭|oppo\s*sans|"
    r"alibaba\s*puhuiti|阿里巴巴普惠体|alimama|阿里妈妈|dingtalk\s*jinbuti|钉钉进步体)",
    re.I,
)
_PROPRIETARY_FAMILY_RE = re.compile(
    r"(?:^|\b)(?:pingfang|sf\s*pro|sf\s*compact|sf\s*mono|san\s*francisco|"
    r"microsoft\s*yahei|ms\s*yahei|simsun|simhei|segoe\s*ui|calibri|consolas|cambria|"
    r"arial|helvetica|times\s*new\s*roman|harmonyos\s*sans|misans|oppo\s*sans|tsanger|"
    r"alibaba\s*puhuiti|alimama|dingtalk\s*jinbuti|仓耳|方正|汉仪|华康|苹方|微软雅黑|鸿蒙黑体|阿里巴巴普惠体|小米兰亭|钉钉进步体)(?:\b|$)",
    re.I,
)
_KNOWN_OPEN_CJK_BASE_RE = re.compile(
    r"(?:source\s*han|思源|noto|klee\s*one|ipaex|ipamj|\bm\s*plus\b|\bzen\s|\blxgw\b|霞鹜|霞鶩|"
    r"arphic|wenquanyi|文泉驿|droid\s*sans|adobe|google|ibm\s*plex|fontworks|morisawa|biz\s*ud|"
    r"chiron|昭源|sarasa|更纱|iosevka|smiley\s*sans|得意黑|zhuque|朱雀|plangothic|遍黑|"
    r"pretendard|takwolf|fusion\s*pixel|ark\s*pixel|i\.ming|一點|一点|setofont|cactus|chocolate)",
    re.I,
)
_CJK_MIMIC_SUFFIX_RE = re.compile(
    r"(?:文楷|思源|更纱|新晰黑|新致宋|铭心宋|明朝|仿宋)(?:\s*(?:GB|TC|SC|JP|KR|HK|Mono|Pro|Lite|Screen|Regular|Bold|Light|Medium|体))?$",
    re.I,
)
_OPEN_LICENSE_CLAIM_RE = re.compile(r"^(?:OFL-1\.1|Apache-2\.0|MIT|CC0-1\.0|GPL-|BSD-|IPA\b)", re.I)
_MAC_EPOCH = datetime.datetime(1904, 1, 1, tzinfo=datetime.timezone.utc)


def _known_open_families():
    global _CATALOG_KNOWN_CACHE
    if _CATALOG_KNOWN_CACHE is not None:
        return _CATALOG_KNOWN_CACHE
    known = set()
    if _FONT_CATALOG_PATH.is_file():
        try:
            cat = json.loads(_FONT_CATALOG_PATH.read_text(encoding="utf-8-sig"))
            for item in cat.get("fonts", []):
                for key in [item.get("family", ""), *item.get("aliases", [])]:
                    nk = re.sub(r"[\s_\-]+", "", str(key)).lower()
                    if nk:
                        known.add(nk)
        except (OSError, ValueError):
            pass
    _CATALOG_KNOWN_CACHE = known
    return _CATALOG_KNOWN_CACHE


def role_for(path, logos):
    ext = path.suffix.lower()
    if ext in FONTS:
        return "font"
    if ext == ".ico":
        return "favicon"
    variant = logos.get(path.name, "")
    name = (variant + " " + path.stem).lower()
    for pattern, role in [("favicon|maskable", "favicon"), ("mono|currentcolor", "mark-mono"),
                          ("glyph|symbol|icon", "mark-glyph"), ("specimen|preview|sample|poster", "specimen"),
                          ("logo|mark|primary|full|lockup", "mark-full")]:
        if re.search(pattern, name):
            return role
    return "mark-full" if path.name in logos else "other"


_SVG_PRIMITIVES = {"path", "circle", "rect", "ellipse", "polygon", "polyline", "line"}
_SVG_EXT_URL_RE = re.compile(r"""(?:https?:)?//[^"'()\s<>]+""", re.I)


def svg_info(path):
    root = ET.parse(path).getroot()
    if root.tag not in ("svg", "{%s}svg" % SVG):
        raise ValueError("not SVG")
    box = root.get("viewBox", "").strip()
    dims = re.split(r"[\s,]+", box)
    info = {"viewBox": box}
    for index, key in enumerate(("width", "height"), 2):
        value = root.get(key, "")
        if not re.fullmatch(r"(?:\d*\.)?\d+(?:px)?", value):
            value = dims[index] if len(dims) == 4 else "0"
        info[key] = float(value.rstrip("px"))

    primitives = 0
    has_embedded_raster = False
    has_live_text = False
    has_script = False
    uses_current_color = False
    external_refs = []
    for elem in root.iter():
        local = elem.tag.split("}", 1)[-1].lower()
        if local in _SVG_PRIMITIVES:
            primitives += 1
        elif local == "image":
            has_embedded_raster = True
        elif local in ("text", "tspan"):
            has_live_text = True
        elif local == "script":
            has_script = True
        elif local == "style" and elem.text:
            if "currentcolor" in elem.text.lower():
                uses_current_color = True
            for m in _SVG_EXT_URL_RE.findall(elem.text):
                if not m.lower().startswith("http://www.w3.org/") and m not in external_refs:
                    external_refs.append(m)
        for attr_k, attr_v in elem.attrib.items():
            ak = attr_k.split("}", 1)[-1].lower()
            av = str(attr_v or "").strip()
            if ak.startswith("on"):
                has_script = True
            if ak in ("fill", "stroke", "color", "style") and "currentcolor" in av.lower():
                uses_current_color = True
            if ak in ("href", "src", "style") and av:
                for m in _SVG_EXT_URL_RE.findall(av):
                    if not m.lower().startswith("http://www.w3.org/") and m not in external_refs:
                        external_refs.append(m)

    info["svg_metrics"] = {
        "primitives": primitives,
        "has_embedded_raster": has_embedded_raster,
        "has_live_text": has_live_text,
        "has_script": has_script,
        "uses_current_color": uses_current_color,
        "external_refs": external_refs[:4],
    }
    return root, info


def audit_svg_mark(info, role, filename=""):
    """Flag common SVG brand asset failures (pseudo-vector bitmaps, live text, scripts, external URLs)."""
    issues = []
    m = info.get("svg_metrics") if isinstance(info, dict) else None
    if not isinstance(m, dict):
        return issues
    if m.get("has_embedded_raster"):
        issues.append("SVG embeds raster <image> element (pseudo-vector; supply native vector paths)")
    if m.get("has_script"):
        issues.append("SVG contains <script> or inline event handler (strip executable content from brand assets)")
    if m.get("external_refs"):
        issues.append(f"SVG references external URL ({m['external_refs'][0]}) — breaks offline self-containment")
    if not info.get("viewBox") or info.get("width", 0) <= 0 or info.get("height", 0) <= 0:
        issues.append("SVG missing valid viewBox or positive width/height (risks cross-media scaling distortion)")
    if role.startswith("mark-") or role == "favicon":
        if m.get("has_live_text"):
            issues.append("logo SVG contains unoutlined <text> (convert text to vector paths to prevent font substitution)")
        if role == "mark-mono" and not m.get("uses_current_color"):
            issues.append("monochrome mark SVG does not use currentColor (harder to adapt across light/dark/forced-colors)")
        if m.get("primitives", 0) > 120:
            issues.append(f"logo SVG has {m['primitives']} vector primitives (verify legibility at 20px / 10mm minimum size)")
    return issues


def jpeg_size(path):
    with path.open("rb") as stream:
        if stream.read(2) != b"\xff\xd8":
            raise ValueError("invalid JPEG SOI")
        while True:
            b = stream.read(1)
            if not b:
                raise ValueError("JPEG SOF not found")
            while b != b"\xff":
                b = stream.read(1)
                if not b:
                    raise ValueError("JPEG SOF not found")
            while b == b"\xff":
                b = stream.read(1)
                if not b:
                    raise ValueError("JPEG SOF not found")
            marker = b[0]
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                continue
            raw_len = stream.read(2)
            if len(raw_len) < 2:
                raise ValueError("truncated JPEG segment length")
            seg_len = struct.unpack(">H", raw_len)[0]
            if seg_len < 2:
                raise ValueError("invalid JPEG segment length")
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                data = stream.read(5)
                if len(data) < 5:
                    raise ValueError("truncated JPEG SOF")
                height, width = struct.unpack(">HH", data[1:5])
                return width, height
            stream.seek(seg_len - 2, 1)



def webp_size(path):
    with path.open("rb") as stream:
        header = stream.read(30)
    if len(header) < 16 or header[:4] != b"RIFF" or header[8:12] != b"WEBP":
        raise ValueError("invalid WebP RIFF header")
    chunk = header[12:16]
    if chunk == b"VP8X" and len(header) >= 30:
        w = 1 + int.from_bytes(header[24:27], "little")
        h = 1 + int.from_bytes(header[27:30], "little")
        return w, h
    if chunk == b"VP8L" and len(header) >= 25 and header[20] == 0x2F:
        bits = int.from_bytes(header[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8 " and len(header) >= 30 and header[23:26] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", header[26:30])
        return w & 0x3FFF, h & 0x3FFF
    raise ValueError("unsupported or truncated WebP chunk")


def _read_sfnt_tables(stream, offset=0):
    stream.seek(offset)
    hdr = stream.read(12)
    if len(hdr) < 12:
        raise ValueError("truncated SFNT header")
    sfnt_ver, num_tables = struct.unpack(">4sH", hdr[:6])
    if sfnt_ver not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise ValueError("unsupported SFNT version")
    container = "otf" if sfnt_ver == b"OTTO" else "ttf"
    entries = {}
    for _ in range(num_tables):
        rec = stream.read(16)
        if len(rec) < 16:
            raise ValueError("truncated SFNT table directory")
        tag, _, tbl_off, tbl_len = struct.unpack(">4sIII", rec)
        entries[tag] = (tbl_off, tbl_len)
    return container, entries


def _decode_name_bytes(raw, platform_id, encoding_id):
    if platform_id == 0 or (platform_id == 3 and encoding_id in (0, 1, 10)):
        return raw.decode("utf-16-be", errors="replace").replace("\x00", "").strip()
    if platform_id == 1 and encoding_id == 0:
        return raw.decode("mac_roman", errors="replace").replace("\x00", "").strip()
    return raw.decode("latin-1", errors="replace").replace("\x00", "").strip()


def _parse_name_table(data):
    if len(data) < 6:
        raise ValueError("truncated name table")
    _, count, str_offset = struct.unpack(">HHH", data[:6])
    if len(data) < 6 + count * 12 or str_offset > len(data):
        raise ValueError("invalid name table bounds")
    picked = {}
    all_records = []
    seen_rec = set()
    for idx in range(count):
        rec_off = 6 + idx * 12
        plat, enc, lang, nid, length, offset = struct.unpack(">HHHHHH", data[rec_off:rec_off + 12])
        if nid > 17:
            continue
        start = str_offset + offset
        end = start + length
        if end > len(data):
            continue
        text = _decode_name_bytes(data[start:end], plat, enc)
        if not text:
            continue
        rec_key = (nid, text)
        if rec_key not in seen_rec:
            seen_rec.add(rec_key)
            all_records.append((nid, text))
        if nid not in _NAME_IDS:
            continue
        # Prefer Windows English (3, 1, 0x0409) > Windows Unicode > Unicode > Mac Roman
        rank = (
            4 if plat == 3 and enc in (1, 10) and lang == 0x0409 else
            3 if plat == 3 and enc in (1, 10) else
            2 if plat == 0 else
            1 if plat == 1 and enc == 0 else 0
        )
        key = _NAME_IDS[nid]
        if key not in picked or rank > picked[key][0]:
            picked[key] = (rank, text)
    out = {k: v[1] for k, v in picked.items()}
    if "typographic_family" in out:
        out["family"] = out.pop("typographic_family")
    if "license_description" in out and len(out["license_description"]) > 240:
        out["license_description"] = out["license_description"][:237] + "..."
    return out, all_records


def _mac_time_iso(seconds):
    # OpenType LONGDATETIME: signed 64-bit seconds since 1904-01-01 UTC
    if not isinstance(seconds, int) or seconds <= 0 or seconds > 10**10:
        return ""
    try:
        return (_MAC_EPOCH + datetime.timedelta(seconds=seconds)).date().isoformat()
    except (OverflowError, ValueError, OSError):
        return ""


def _detect_embedded_license(meta):
    # Prioritize authoritative license fields (nameID 13/14) over copyright (nameID 0),
    # because proprietary fonts like Arial may include MIT notices for a single OpenType script table.
    lic_desc = meta.get("license_description", "")
    lic_url = meta.get("license_url", "")
    primary = f"{lic_desc} {lic_url}".strip()
    primary_low = primary.lower()
    if primary:
        if ("microsoft supplied font" in primary_low
                or _PROPRIETARY_EULA_RE.search(primary)
                or ("all rights reserved" in primary_low and not any(
                    k in primary_low for k in ("open font", "apache", "mit license", "gpl", "creative commons", "cc0", "public domain", "ipa font")))):
            return "proprietary-hint"
        if "sil open font license" in primary_low or "scripts.sil.org/ofl" in primary_low or "openfontlicense.org" in primary_low or re.search(r"\bofl[\s-]*1\.1\b", primary_low):
            return "OFL-1.1"
        if "apache license" in primary_low or "apache.org/licenses/license-2.0" in primary_low:
            return "Apache-2.0"
        if "ipa font license" in primary_low or "ipafont.ipa.go.jp" in primary_low:
            return "IPA"
        if "ubuntu font licence" in primary_low or "ubuntu.com/font/licence" in primary_low:
            return "UFL-1.0"
        if "arphic public license" in primary_low:
            return "Arphic-PL"
        if "bitstream vera" in primary_low:
            return "Bitstream-Vera"
        if "general public license" in primary_low and "font" in primary_low:
            return "GPL-with-Font-Exception"
        if "mit license" in primary_low or "opensource.org/licenses/mit" in primary_low:
            return "MIT"

    cop = meta.get("copyright", "")
    cop_low = cop.lower()
    if not primary:
        if "sil open font license" in cop_low or "scripts.sil.org/ofl" in cop_low or re.search(r"\bofl[\s-]*1\.1\b", cop_low):
            return "OFL-1.1"
        if "apache license" in cop_low:
            return "Apache-2.0"
        if "ipa font license" in cop_low:
            return "IPA"
        if "ubuntu font licence" in cop_low:
            return "UFL-1.0"
        if "arphic public license" in cop_low:
            return "Arphic-PL"
        if "bitstream vera" in cop_low:
            return "Bitstream-Vera"
        if "general public license" in cop_low and "font" in cop_low:
            return "GPL-with-Font-Exception"
        if "mit license" in cop_low and "all rights reserved" not in cop_low:
            return "MIT"
    if _PROPRIETARY_EULA_RE.search(cop) or ("all rights reserved" in cop_low and not any(
            k in cop_low for k in ("open font", "apache", "gpl", "creative commons", "cc0", "public domain", "ipa font"))):
        return "proprietary-hint"
    return ""


def _read_ttc_face_offset(stream, face_index=0):
    """Read (sfnt_offset, face_count) from a TTC stream positioned right after b'ttcf'."""
    if not isinstance(face_index, int) or isinstance(face_index, bool) or face_index < 0:
        raise ValueError(f"invalid TTC face_index: {face_index!r}")
    hdr = stream.read(8)
    if len(hdr) < 8:
        raise ValueError("truncated TTC header")
    num_fonts = struct.unpack(">I", hdr[4:8])[0]
    if num_fonts < 1 or num_fonts > 256:
        raise ValueError(f"invalid TTC font count: {num_fonts}")
    if face_index >= num_fonts:
        raise ValueError(f"TTC face_index {face_index} out of range (face_count={num_fonts})")
    raw_offs = stream.read(num_fonts * 4)
    if len(raw_offs) < num_fonts * 4:
        raise ValueError("truncated TTC offset table")
    offsets = struct.unpack(f">{num_fonts}I", raw_offs)
    return offsets[face_index], num_fonts


def _read_cff_index_header(stream, base_off, max_len, rel_pos):
    """Read CFF 1.0 INDEX header & offset array without reading the data body."""
    if rel_pos < 0 or rel_pos + 2 > max_len:
        return None
    stream.seek(base_off + rel_pos)
    raw_cnt = stream.read(2)
    if len(raw_cnt) < 2:
        return None
    count = struct.unpack(">H", raw_cnt)[0]
    if count == 0:
        return (0, rel_pos + 2, [], rel_pos + 2)
    if rel_pos + 3 > max_len:
        return None
    off_size = stream.read(1)[0]
    if off_size not in (1, 2, 3, 4):
        return None
    arr_bytes = (count + 1) * off_size
    if rel_pos + 3 + arr_bytes > max_len:
        return None
    raw_arr = stream.read(arr_bytes)
    if len(raw_arr) < arr_bytes:
        return None
    offsets = [int.from_bytes(raw_arr[i * off_size:(i + 1) * off_size], "big") for i in range(count + 1)]
    data_start = rel_pos + 3 + arr_bytes
    next_rel = data_start + offsets[-1] - 1
    if next_rel > max_len or any(offsets[i + 1] < offsets[i] for i in range(count)):
        return None
    return (count, data_start, offsets, next_rel)


def _cff_top_dict_charstrings_offset(dict_bytes):
    """Parse CFF Top DICT bytes to find operator 17 (CharStrings offset)."""
    stack = []
    i = 0
    n = len(dict_bytes)
    while i < n:
        b0 = dict_bytes[i]
        i += 1
        if b0 == 28:
            if i + 2 > n:
                break
            stack.append(struct.unpack(">h", dict_bytes[i:i + 2])[0])
            i += 2
        elif b0 == 29:
            if i + 4 > n:
                break
            stack.append(struct.unpack(">i", dict_bytes[i:i + 4])[0])
            i += 4
        elif b0 == 30:
            while i < n:
                byte = dict_bytes[i]
                i += 1
                if (byte >> 4) == 0xF or (byte & 0xF) == 0xF:
                    break
            stack.append(0)
        elif 32 <= b0 <= 246:
            stack.append(b0 - 139)
        elif 247 <= b0 <= 250:
            if i >= n:
                break
            stack.append((b0 - 247) * 256 + dict_bytes[i] + 108)
            i += 1
        elif 251 <= b0 <= 254:
            if i >= n:
                break
            stack.append(-(b0 - 251) * 256 - dict_bytes[i] - 108)
            i += 1
        elif b0 == 12:
            i += 1
            stack.clear()
        elif b0 <= 21:
            if b0 == 17 and stack:
                return int(stack[-1])
            stack.clear()
    return None


def _read_cff_charstrings_lengths(stream, cff_off, cff_len):
    """Seek-only extraction of per-GID CFF 1.0 CharStrings byte lengths without loading glyph bytecodes."""
    if cff_len < 4:
        return None
    stream.seek(cff_off)
    hdr = stream.read(4)
    if len(hdr) < 4 or hdr[0] != 1:
        return None
    hdr_size = hdr[2]
    name_idx = _read_cff_index_header(stream, cff_off, cff_len, hdr_size)
    if not name_idx:
        return None
    top_idx = _read_cff_index_header(stream, cff_off, cff_len, name_idx[3])
    if not top_idx or top_idx[0] < 1:
        return None
    _, data_start, offsets, _ = top_idx
    d0_start = data_start + offsets[0] - 1
    d0_len = offsets[1] - offsets[0]
    if d0_len <= 0 or d0_len > 65536 or d0_start + d0_len > cff_len:
        return None
    stream.seek(cff_off + d0_start)
    cs_off = _cff_top_dict_charstrings_offset(stream.read(d0_len))
    if cs_off is None or cs_off <= 0 or cs_off >= cff_len:
        return None
    cs_idx = _read_cff_index_header(stream, cff_off, cff_len, cs_off)
    if not cs_idx or cs_idx[0] < 1:
        return None
    cs_cnt, _, cs_offs, _ = cs_idx
    return [cs_offs[i + 1] - cs_offs[i] for i in range(cs_cnt)]


def font_info(path, face_index=0):
    """Read OpenType name, OS/2, maxp & head metadata from TTF/OTF/TTC/WOFF using stdlib only."""
    p = Path(path)
    want = (b"name", b"OS/2", b"maxp", b"head")
    face_count = 1
    with p.open("rb") as stream:
        sig = stream.read(4)
        if len(sig) < 4:
            raise ValueError("truncated font file")
        if sig == b"wOF2":
            return {"container": "woff2", "detected_license": ""}
        if sig == b"wOFF":
            hdr = sig + stream.read(40)
            if len(hdr) < 44:
                raise ValueError("truncated WOFF header")
            num_tables = struct.unpack(">H", hdr[12:14])[0]
            tables = {}
            for _ in range(num_tables):
                rec = stream.read(20)
                if len(rec) < 20:
                    raise ValueError("truncated WOFF table directory")
                tag, off, comp_len, orig_len, _ = struct.unpack(">4sIIII", rec)
                if tag in want:
                    tables[tag] = (off, comp_len, orig_len)
            container = "woff"
            raw_tables = {}
            for tag, (off, comp_len, orig_len) in tables.items():
                stream.seek(off)
                blob = stream.read(comp_len)
                if len(blob) < comp_len:
                    raise ValueError(f"truncated WOFF {tag.decode('ascii')} table")
                raw_tables[tag] = zlib.decompress(blob) if comp_len < orig_len else blob
        else:
            sfnt_offset = 0
            is_ttc = False
            if sig == b"ttcf":
                is_ttc = True
                sfnt_offset, face_count = _read_ttc_face_offset(stream, face_index)
            container, entries = _read_sfnt_tables(stream, sfnt_offset)
            if is_ttc:
                container = "ttc"
            raw_tables = {}
            for tag in want:
                if tag in entries:
                    off, length = entries[tag]
                    if length > 4 * 1024 * 1024:
                        raise ValueError(f"oversized {tag.decode('ascii')} table")
                    stream.seek(off)
                    blob = stream.read(length)
                    if len(blob) < length:
                        raise ValueError(f"truncated {tag.decode('ascii')} table")
                    raw_tables[tag] = blob

    meta = {"container": container}
    if container == "ttc":
        meta["face_count"] = face_count
        meta["face_index"] = face_index
    if b"OS/2" in raw_tables and len(raw_tables[b"OS/2"]) >= 62:
        vend = raw_tables[b"OS/2"][58:62].decode("ascii", errors="replace").replace("\x00", "").strip()
        if vend:
            meta["vendor_id"] = vend
    if b"maxp" in raw_tables and len(raw_tables[b"maxp"]) >= 6:
        meta["num_glyphs"] = struct.unpack(">H", raw_tables[b"maxp"][4:6])[0]
    if b"head" in raw_tables and len(raw_tables[b"head"]) >= 36:
        upem = struct.unpack(">H", raw_tables[b"head"][18:20])[0]
        created_s, modified_s = struct.unpack(">qq", raw_tables[b"head"][20:36])
        if upem:
            meta["units_per_em"] = upem
        c_iso = _mac_time_iso(created_s)
        m_iso = _mac_time_iso(modified_s)
        if c_iso:
            meta["created"] = c_iso
        if m_iso:
            meta["modified"] = m_iso
    all_records = []
    if b"name" in raw_tables:
        parsed_names, all_records = _parse_name_table(raw_tables[b"name"])
        meta.update(parsed_names)
    meta["detected_license"] = _detect_embedded_license(meta)

    # Scan ALL platform/language name records (ID 0..17) for leftover commercial foundry leaks
    leaks = []
    has_open_cjk_base = False
    for nid, text in all_records:
        if _KNOWN_OPEN_CJK_BASE_RE.search(text):
            has_open_cjk_base = True
        m_never = _NEVER_OPEN_FOUNDRY_RE.search(text)
        m_eula = _PROPRIETARY_EULA_RE.search(text)
        if m_never:
            tag = f"nameID={nid}:{m_never.group(0)}"
            if tag not in leaks:
                leaks.append(tag)
        elif m_eula and meta["detected_license"] not in _OPEN_FONT_LICENSES:
            tag = f"nameID={nid}:{m_eula.group(0)}"
            if tag not in leaks:
                leaks.append(tag)
    if leaks:
        meta["forensic_leaks"] = leaks[:8]
    if has_open_cjk_base:
        meta["cites_open_cjk_base"] = True
    return meta


def audit_font_metadata(meta, declared_license="", filename=""):
    """Flag proprietary/renamed-font leaks and large-CJK provenance anomalies inside OpenType binaries."""
    issues = []
    if not isinstance(meta, dict):
        return issues
    detected = meta.get("detected_license", "")
    vendor = meta.get("vendor_id", "").upper()
    family = meta.get("family") or meta.get("full_name") or ""
    family_blob = " ".join(meta.get(k, "") for k in ("family", "full_name", "postscript_name"))
    claims_open = bool(declared_license and _OPEN_LICENSE_CLAIM_RE.match(declared_license.strip()))

    if detected == "UFL-1.0":
        issues.append("embedded license is UFL-1.0 (non-DFSG; avoid for free-software distribution)")
    elif detected == "proprietary-hint":
        issues.append("embedded binary name table indicates proprietary copyright/EULA (verify upstream license)")

    if vendor in _NEVER_OPEN_VENDOR_IDS:
        issues.append(f"OS/2 achVendID={vendor!r} belongs to a proprietary/non-OSI foundry (suspected commercial or renamed font)")
    elif vendor in _PROPRIETARY_VENDOR_IDS and detected not in _OPEN_FONT_LICENSES:
        issues.append(f"OS/2 achVendID={vendor!r} belongs to a commercial foundry without an open-source license in name table")

    leaks = meta.get("forensic_leaks") or []
    if leaks:
        issues.append(f"leftover commercial foundry strings across name records ({', '.join(leaks[:4])})")

    if family_blob and _PROPRIETARY_FAMILY_RE.search(family_blob) and detected not in _OPEN_FONT_LICENSES:
        issues.append(f"embedded font family ({family}) matches a known proprietary/freeware typeface")

    # L2 heuristic: large CJK-scale glyph count (>= 6000) unlisted in verified catalog with no known open-source CJK base
    num_glyphs = meta.get("num_glyphs", 0)
    norm_fam = re.sub(r"[\s_\-]+", "", family).lower()
    in_catalog = bool(norm_fam and norm_fam in _known_open_families())
    if num_glyphs >= 6000 and not in_catalog and not meta.get("cites_open_cjk_base"):
        issues.append(
            f"unlisted large glyph set ({num_glyphs} glyphs) cites no known open-source CJK base in binary metadata "
            "(high risk of renamed proprietary CJK font; verify buildable source repo or run compare-fonts)"
        )
    if family and not in_catalog and _CJK_MIMIC_SUFFIX_RE.search(family.strip()) and not meta.get("cites_open_cjk_base"):
        issues.append(
            f"unlisted family ({family}) uses a high-reputation open-source CJK naming suffix without upstream attribution in binary"
        )

    if claims_open and detected and detected in _OPEN_FONT_LICENSES:
        decl_low = declared_license.strip().lower()
        if detected == "OFL-1.1" and not decl_low.startswith("ofl-1.1"):
            issues.append(f"declared font license ({declared_license}) differs from embedded binary license ({detected})")
        elif detected == "Apache-2.0" and not decl_low.startswith("apache-2.0"):
            issues.append(f"declared font license ({declared_license}) differs from embedded binary license ({detected})")
    elif claims_open and detected == "proprietary-hint":
        issues.append(f"suspected mislicensed/renamed font: declared {declared_license} conflicts with proprietary binary metadata")

    return issues


def _parse_cmap_table(data):
    """Parse OpenType cmap format 12 (preferred) or format 4 into {codepoint: gid}."""
    if len(data) < 4:
        return {}
    _, num_sub = struct.unpack(">HH", data[:4])
    if len(data) < 4 + num_sub * 8:
        return {}
    candidates = []
    for i in range(num_sub):
        plat, enc, off = struct.unpack(">HHI", data[4 + i * 8:12 + i * 8])
        if off + 4 > len(data):
            continue
        fmt = struct.unpack(">H", data[off:off + 2])[0]
        if fmt == 12 and (plat, enc) in ((3, 10), (0, 4), (0, 6)):
            candidates.append((3, fmt, off))
        elif fmt == 4 and (plat, enc) in ((3, 1), (0, 3), (0, 1)):
            candidates.append((2, fmt, off))
        elif fmt in (4, 12):
            candidates.append((1, fmt, off))
    if not candidates:
        return {}
    _, fmt, off = max(candidates, key=lambda x: x[0])
    mapping = {}
    if fmt == 12:
        if off + 16 > len(data):
            return {}
        n_groups = struct.unpack(">I", data[off + 12:off + 16])[0]
        pos = off + 16
        for _ in range(n_groups):
            if pos + 12 > len(data):
                break
            start_cc, end_cc, start_gid = struct.unpack(">III", data[pos:pos + 12])
            pos += 12
            span = min(end_cc - start_cc + 1, 65536)
            for delta in range(span):
                mapping[start_cc + delta] = start_gid + delta
    elif fmt == 4:
        if off + 14 > len(data):
            return {}
        seg_count = struct.unpack(">H", data[off + 6:off + 8])[0] // 2
        end_off = off + 14
        start_off = end_off + seg_count * 2 + 2
        delta_off = start_off + seg_count * 2
        range_off = delta_off + seg_count * 2
        if range_off + seg_count * 2 > len(data):
            return {}
        ends = struct.unpack(f">{seg_count}H", data[end_off:end_off + seg_count * 2])
        starts = struct.unpack(f">{seg_count}H", data[start_off:start_off + seg_count * 2])
        deltas = struct.unpack(f">{seg_count}h", data[delta_off:delta_off + seg_count * 2])
        ranges = struct.unpack(f">{seg_count}H", data[range_off:range_off + seg_count * 2])
        for i in range(seg_count):
            s_cc, e_cc, d_val, r_val = starts[i], ends[i], deltas[i], ranges[i]
            if s_cc == 0xFFFF and e_cc == 0xFFFF:
                break
            for cc in range(s_cc, e_cc + 1):
                if r_val == 0:
                    gid = (cc + d_val) & 0xFFFF
                else:
                    gid_pos = range_off + i * 2 + r_val + (cc - s_cc) * 2
                    if gid_pos + 2 > len(data):
                        continue
                    raw_gid = struct.unpack(">H", data[gid_pos:gid_pos + 2])[0]
                    gid = (raw_gid + d_val) & 0xFFFF if raw_gid else 0
                if gid:
                    mapping[cc] = gid
    return mapping


def _parse_hmtx_table(data, num_hmetrics, num_glyphs):
    if num_hmetrics < 1 or len(data) < num_hmetrics * 4:
        return []
    metrics = []
    for i in range(num_hmetrics):
        adv, lsb = struct.unpack(">Hh", data[i * 4:i * 4 + 4])
        metrics.append((adv, lsb))
    last_adv = metrics[-1][0]
    pos = num_hmetrics * 4
    extra = max(0, num_glyphs - num_hmetrics)
    for _ in range(extra):
        if pos + 2 > len(data):
            break
        lsb = struct.unpack(">h", data[pos:pos + 2])[0]
        metrics.append((last_adv, lsb))
        pos += 2
    return metrics


def _even_pick(seq, k):
    if k <= 0 or not seq:
        return []
    if len(seq) <= k:
        return list(seq)
    step = len(seq) / k
    return [seq[int(i * step)] for i in range(k)]


def _stratified_sample_codepoints(shared_cps, sample_size):
    cjk = [cp for cp in shared_cps if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF]
    other = [cp for cp in shared_cps if not (0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF)]
    printable_other = [cp for cp in other if cp > 0x20 and not (0x7F <= cp <= 0xA0)]
    if len(cjk) >= 20:
        cjk_k = min(len(cjk), max(1, int(round(sample_size * 0.8))))
        other_k = min(len(printable_other), sample_size - cjk_k)
        picked_cjk = _even_pick(cjk, cjk_k)
        picked_other = _even_pick(printable_other, other_k)
        if len(picked_cjk) + len(picked_other) < sample_size and len(cjk) > len(picked_cjk):
            picked_cjk = _even_pick(cjk, min(len(cjk), sample_size - len(picked_other)))
        return picked_cjk + picked_other, len(picked_cjk)
    printable_all = [cp for cp in shared_cps if cp > 0x20 and not (0x7F <= cp <= 0xA0)]
    pool = printable_all or shared_cps
    picked = _even_pick(pool, min(len(pool), sample_size))
    cjk_cnt = sum(1 for cp in picked if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF)
    return picked, cjk_cnt


def _load_font_compare_context(path, face_index=0):
    p = Path(path)
    stream = p.open("rb")
    try:
        sig = stream.read(4)
        if len(sig) < 4:
            raise ValueError(f"truncated font file: {p.name}")
        if sig == b"wOF2":
            raise ValueError(f"WOFF2 font cannot be compared without decompression: {p.name}")
        face_count = 1
        if sig == b"wOFF":
            hdr = sig + stream.read(40)
            if len(hdr) < 44:
                raise ValueError(f"truncated WOFF header: {p.name}")
            num_tables = struct.unpack(">H", hdr[12:14])[0]
            meta_tables = {}
            for _ in range(num_tables):
                rec = stream.read(20)
                if len(rec) < 20:
                    raise ValueError(f"truncated WOFF table directory: {p.name}")
                tag, off, comp_len, orig_len, _ = struct.unpack(">4sIIII", rec)
                if tag in (b"head", b"maxp", b"hhea", b"hmtx", b"cmap"):
                    meta_tables[tag] = (off, comp_len, orig_len)
            blobs = {}
            for tag, (off, comp_len, orig_len) in meta_tables.items():
                stream.seek(off)
                raw = stream.read(comp_len)
                blobs[tag] = zlib.decompress(raw) if comp_len < orig_len else raw
            entries = {}
            container = "woff"
        else:
            sfnt_offset = 0
            if sig == b"ttcf":
                sfnt_offset, face_count = _read_ttc_face_offset(stream, face_index)
            container, entries = _read_sfnt_tables(stream, sfnt_offset)
            blobs = {}
            for tag in (b"head", b"maxp", b"hhea", b"hmtx", b"cmap", b"loca"):
                if tag in entries:
                    off, length = entries[tag]
                    stream.seek(off)
                    blobs[tag] = stream.read(length)
        if b"head" not in blobs or len(blobs[b"head"]) < 54 or b"maxp" not in blobs or b"cmap" not in blobs:
            raise ValueError(f"missing required OpenType tables (head/maxp/cmap): {p.name}")
        upem = struct.unpack(">H", blobs[b"head"][18:20])[0]
        loca_fmt = struct.unpack(">h", blobs[b"head"][50:52])[0]
        num_glyphs = struct.unpack(">H", blobs[b"maxp"][4:6])[0]
        if not upem or not num_glyphs:
            raise ValueError(f"invalid unitsPerEm or numGlyphs: {p.name}")
        num_hmetrics = struct.unpack(">H", blobs[b"hhea"][34:36])[0] if b"hhea" in blobs and len(blobs[b"hhea"]) >= 36 else 0
        hmtx = _parse_hmtx_table(blobs.get(b"hmtx", b""), num_hmetrics, num_glyphs) if num_hmetrics else []
        cmap = _parse_cmap_table(blobs[b"cmap"])
        has_glyf = container != "woff" and b"glyf" in entries and b"loca" in blobs and loca_fmt in (0, 1)
        cff_lengths = None
        if not has_glyf and container != "woff" and b"CFF " in entries:
            cff_off, cff_len = entries[b"CFF "]
            cff_lengths = _read_cff_charstrings_lengths(stream, cff_off, cff_len)
        return {
            "stream": stream,
            "path": str(p),
            "upem": upem,
            "num_glyphs": num_glyphs,
            "face_count": face_count,
            "face_index": face_index,
            "cmap": cmap,
            "hmtx": hmtx,
            "has_glyf": has_glyf,
            "glyf_off": entries[b"glyf"][0] if has_glyf else 0,
            "glyf_len": entries[b"glyf"][1] if has_glyf else 0,
            "loca": blobs.get(b"loca", b"") if has_glyf else b"",
            "loca_fmt": loca_fmt,
            "cff_lengths": cff_lengths,
        }
    except Exception:
        stream.close()
        raise


def _read_glyf_signature(ctx, gid):
    """Seek-only read of a single sampled glyph's contour topology & normalized bbox."""
    if not ctx["has_glyf"] or gid < 0 or gid >= ctx["num_glyphs"]:
        return None
    loca = ctx["loca"]
    if ctx["loca_fmt"] == 0:
        if (gid + 2) * 2 > len(loca):
            return None
        s_off, e_off = struct.unpack(">HH", loca[gid * 2:(gid + 2) * 2])
        s_off *= 2
        e_off *= 2
    else:
        if (gid + 2) * 4 > len(loca):
            return None
        s_off, e_off = struct.unpack(">II", loca[gid * 4:(gid + 2) * 4])
    if e_off <= s_off or e_off > ctx["glyf_len"]:
        return {"empty": True}
    if e_off - s_off < 10:
        return {"empty": True}
    stream = ctx["stream"]
    stream.seek(ctx["glyf_off"] + s_off)
    hdr = stream.read(10)
    if len(hdr) < 10:
        return None
    n_contours, xmin, ymin, xmax, ymax = struct.unpack(">hhhhh", hdr)
    upem = float(ctx["upem"])
    bbox = (xmin / upem, ymin / upem, xmax / upem, ymax / upem)
    pts = ()
    if n_contours > 0:
        raw_ends = stream.read(n_contours * 2)
        if len(raw_ends) < n_contours * 2:
            return None
        ends = struct.unpack(f">{n_contours}H", raw_ends)
        prev = -1
        counts = []
        for end_idx in ends:
            counts.append(end_idx - prev)
            prev = end_idx
        pts = tuple(counts)
    return {"empty": False, "contours": n_contours, "pts": pts, "bbox": bbox}


def compare_fonts(suspect_path, reference_path, sample_size=128, suspect_face=0, reference_face=0):
    """Stratified-sampling geometry & metric comparison to detect renamed/cloned fonts without loading full glyf/CFF."""
    if sample_size < 1:
        raise ValueError("sample_size must be >= 1")
    ctx_a = _load_font_compare_context(suspect_path, face_index=suspect_face)
    try:
        ctx_b = _load_font_compare_context(reference_path, face_index=reference_face)
        try:
            shared = sorted(ctx_a["cmap"].keys() & ctx_b["cmap"].keys())
            cjk_shared = sum(1 for cp in shared if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF)
            sampled, cjk_sampled = _stratified_sample_codepoints(shared, sample_size)
            use_glyf = ctx_a["has_glyf"] and ctx_b["has_glyf"]
            use_cff = (not use_glyf) and bool(ctx_a.get("cff_lengths")) and bool(ctx_b.get("cff_lengths"))
            method = (
                "ttf_glyf_topology_and_hmtx" if use_glyf else
                "otf_cff_charstring_and_hmtx" if use_cff else
                "hmtx_metrics_only"
            )

            compared = 0
            adv_hits = 0
            bbox_hits = 0
            topo_hits = 0
            for cp in sampled:
                gid_a = ctx_a["cmap"][cp]
                gid_b = ctx_b["cmap"][cp]
                adv_a = ctx_a["hmtx"][gid_a][0] / float(ctx_a["upem"]) if gid_a < len(ctx_a["hmtx"]) else None
                adv_b = ctx_b["hmtx"][gid_b][0] / float(ctx_b["upem"]) if gid_b < len(ctx_b["hmtx"]) else None
                if use_glyf:
                    sig_a = _read_glyf_signature(ctx_a, gid_a)
                    sig_b = _read_glyf_signature(ctx_b, gid_b)
                    if not sig_a or not sig_b or sig_a.get("empty") or sig_b.get("empty"):
                        continue
                    compared += 1
                    adv_ok = adv_a is not None and adv_b is not None and abs(adv_a - adv_b) <= 0.012
                    if adv_ok:
                        adv_hits += 1
                    bbox_ok = adv_ok and max(abs(x - y) for x, y in zip(sig_a["bbox"], sig_b["bbox"])) <= 0.025
                    if bbox_ok:
                        bbox_hits += 1
                    topo_ok = bbox_ok and sig_a["contours"] == sig_b["contours"] and (
                        sig_a["contours"] <= 0 or sig_a["pts"] == sig_b["pts"]
                    )
                    if topo_ok:
                        topo_hits += 1
                elif use_cff:
                    lens_a, lens_b = ctx_a["cff_lengths"], ctx_b["cff_lengths"]
                    if gid_a >= len(lens_a) or gid_b >= len(lens_b) or lens_a[gid_a] <= 1 or lens_b[gid_b] <= 1:
                        continue
                    if adv_a is None or adv_b is None:
                        continue
                    lsb_a = ctx_a["hmtx"][gid_a][1] / float(ctx_a["upem"])
                    lsb_b = ctx_b["hmtx"][gid_b][1] / float(ctx_b["upem"])
                    compared += 1
                    adv_ok = abs(adv_a - adv_b) <= 0.012 and abs(lsb_a - lsb_b) <= 0.012
                    if adv_ok:
                        adv_hits += 1
                    if adv_ok and lens_a[gid_a] == lens_b[gid_b]:
                        topo_hits += 1
                else:
                    if adv_a is None or adv_b is None:
                        continue
                    lsb_a = ctx_a["hmtx"][gid_a][1] / float(ctx_a["upem"])
                    lsb_b = ctx_b["hmtx"][gid_b][1] / float(ctx_b["upem"])
                    compared += 1
                    if abs(adv_a - adv_b) <= 0.012 and abs(lsb_a - lsb_b) <= 0.012:
                        adv_hits += 1

            if compared == 0:
                verdict = "insufficient_overlap"
                topo_rate = bbox_rate = adv_rate = 0.0
            else:
                adv_rate = round(adv_hits / compared, 4)
                if use_glyf:
                    topo_rate = round(topo_hits / compared, 4)
                    bbox_rate = round(bbox_hits / compared, 4)
                    if topo_rate >= 0.70 or (topo_rate >= 0.45 and bbox_rate >= 0.85):
                        verdict = "high_similarity_suspected_clone"
                    elif topo_rate >= 0.25 or bbox_rate >= 0.60:
                        verdict = "partial_overlap_check_derivation"
                    else:
                        verdict = "distinct_geometry"
                elif use_cff:
                    topo_rate = round(topo_hits / compared, 4)
                    bbox_rate = None
                    if topo_rate >= 0.70:
                        verdict = "high_similarity_suspected_clone"
                    elif topo_rate >= 0.30:
                        verdict = "partial_overlap_check_derivation"
                    else:
                        verdict = "distinct_geometry"
                else:
                    topo_rate = bbox_rate = None
                    verdict = "metrics_similar_verify_outlines" if adv_rate >= 0.85 else "distinct_metrics"

            out = {
                "suspect": str(Path(suspect_path).name),
                "reference": str(Path(reference_path).name),
                "method": method,
                "shared_codepoints": len(shared),
                "cjk_shared_codepoints": cjk_shared,
                "sampled_glyphs": len(sampled),
                "cjk_sampled": cjk_sampled,
                "non_empty_compared": compared,
                "exact_topology_match_rate": topo_rate,
                "bbox_width_match_rate": bbox_rate,
                "advance_width_match_rate": adv_rate,
                "verdict": verdict,
            }
            if ctx_a["face_count"] > 1 or suspect_face:
                out["suspect_face"] = suspect_face
                out["suspect_face_count"] = ctx_a["face_count"]
            if ctx_b["face_count"] > 1 or reference_face:
                out["reference_face"] = reference_face
                out["reference_face_count"] = ctx_b["face_count"]
            return out
        finally:
            ctx_b["stream"].close()
    finally:
        ctx_a["stream"].close()


_REUSE_SPDX_RE = re.compile(r"^[A-Za-z0-9.\-+]+$")
_CC_FORBIDDEN_MARKS_RE = re.compile(r"(?:cc[\s-]?(?:by|0)|creative\s*commons\s*(?:attribution|zero)|知识共享\s*(?:署名|零))", re.I)
_CC_EXEMPT_MARKS_RE = re.compile(
    r"(?:禁|不得|不适用|排除|双标|open[\s-]?use|仅开放标|开放标|"
    r"not\s+applicable|excluded?|prohibited?|forbid(?:den)?|banned?|"
    r"do\s+not|don't|must\s+not|never|no\s+cc\b|not\s+licensed\s+under)",
    re.I,
)


def _normalize_reuse_spdx(raw, slot):
    text = str(raw or "").strip()
    if slot == "marks":
        if _CC_FORBIDDEN_MARKS_RE.search(text) and not _CC_EXEMPT_MARKS_RE.search(text):
            raise ValueError(f"Refusing to emit CC BY/CC0 on restricted marks slot in REUSE.toml ({text!r})")
        if text.startswith("LicenseRef-") and _REUSE_SPDX_RE.fullmatch(text):
            return text
        return "LicenseRef-Brand-Trademark"
    if not text:
        defaults = {"content": "CC-BY-4.0", "fonts": "OFL-1.1", "code_tokens": "MIT"}
        return defaults[slot]
    # Normalize OFL-1.1-RFN / OFL-1.1-no-RFN -> official SPDX ID OFL-1.1 (REUSE requires strict SPDX IDs)
    if text in ("OFL-1.1-RFN", "OFL-1.1-no-RFN"):
        return "OFL-1.1"
    if _REUSE_SPDX_RE.fullmatch(text):
        return text
    if re.search(r"cc[\s-]*by[\s-]*4\.0", text, re.I):
        return "CC-BY-4.0"
    if re.search(r"\bmit\b", text, re.I):
        return "MIT"
    if re.search(r"apache[\s-]*2\.0", text, re.I):
        return "Apache-2.0"
    if re.search(r"\bofl[\s-]*1\.1\b", text, re.I):
        return "OFL-1.1"
    return f"LicenseRef-{slot.replace('_', '-').title()}"


def _toml_str(val):
    return json.dumps(str(val), ensure_ascii=False)


def generate_reuse_toml(brand_data, assets_inventory=None, copyright_holder=None):
    """Generate a REUSE 3.3 compliant REUSE.toml reflecting four-way brand licensing."""
    if not isinstance(brand_data, dict):
        raise ValueError("Expected brand object for REUSE.toml generation")
    meta = brand_data.get("meta") if isinstance(brand_data.get("meta"), dict) else {}
    gov = brand_data.get("governance") if isinstance(brand_data.get("governance"), dict) else {}
    holder = str(copyright_holder or meta.get("name") or meta.get("steward") or "Brand Maintainers").strip()
    raw_ledger = gov.get("assets_license")
    ledger = raw_ledger if isinstance(raw_ledger, dict) else {}
    if isinstance(raw_ledger, str) and raw_ledger.strip():
        if _CC_FORBIDDEN_MARKS_RE.search(raw_ledger) and not _CC_EXEMPT_MARKS_RE.search(raw_ledger):
            raise ValueError(f"Refusing to emit CC BY/CC0 on restricted marks slot in REUSE.toml ({raw_ledger!r})")

    spdx = {slot: _normalize_reuse_spdx(ledger.get(slot, ""), slot) for slot in ("marks", "content", "fonts", "code_tokens")}

    slot_paths = {"marks": [], "fonts": [], "content": []}
    if isinstance(assets_inventory, dict) and isinstance(assets_inventory.get("items"), list):
        for item in assets_inventory["items"]:
            s = item.get("license_slot")
            p = item.get("path")
            if s in slot_paths and isinstance(p, str) and p.strip():
                slot_paths[s].append(p.strip())

    blocks = [
        "version = 1",
        f'SPDX-PackageName = {_toml_str(meta.get("name") or "brand-kit")}',
        "",
        "# Generated by vIntelligence from four-way governance.assets_license (REUSE 3.3).",
        "# Ensure any LicenseRef-* files exist under LICENSES/<LicenseRef-ID>.txt.",
    ]

    def add_block(comment, paths, license_id, extra_comment=""):
        blocks.append("")
        blocks.append(f"# {comment}")
        if extra_comment:
            blocks.append(f"# {extra_comment}")
        blocks.append("[[annotations]]")
        blocks.append("path = [" + ", ".join(_toml_str(p) for p in paths) + "]")
        blocks.append('precedence = "aggregate"')
        blocks.append(f"SPDX-FileCopyrightText = {_toml_str(holder)}")
        blocks.append(f"SPDX-License-Identifier = {_toml_str(license_id)}")

    add_block(
        "1. Marks & trademarks (copyright reserved; revocable trademark policy, never CC BY/CC0)",
        sorted(slot_paths["marks"]) or ["assets/logos/**", "assets/marks/**", "*logo*.svg", "*mark*.svg", "favicon.*"],
        spdx["marks"],
    )
    add_block(
        "2. Content, documentation & specimens (excludes identifiable human portraits)",
        sorted(slot_paths["content"]) or ["DESIGN.md", "brand-book.html", "deck-specimen.html", "publication-specimen.html", "docs/**"],
        spdx["content"],
    )
    typefaces = brand_data.get("assets", {}).get("typefaces", []) if isinstance(brand_data.get("assets"), dict) else []
    font_notes = ", ".join(
        f"{t.get('name')} ({t.get('license', spdx['fonts'])})"
        for t in typefaces if isinstance(t, dict) and t.get("name")
    )
    add_block(
        "3. Brand & non-Latin fonts",
        sorted(slot_paths["fonts"]) or ["assets/fonts/**", "*.ttf", "*.otf", "*.woff", "*.woff2"],
        spdx["fonts"],
        extra_comment=f"Declared typefaces: {font_notes}" if font_notes else "",
    )
    add_block(
        "4. Design tokens, CSS themes & component manifests (permissive OSI license)",
        ["tokens.dtcg.json", "tokens.css", "docs-theme-starter.css", "components.manifest.json", "motion.tokens.css"],
        spdx["code_tokens"],
    )
    return "\n".join(blocks) + "\n"

def scan_assets(assets_dir, brand_data=None):
    base = Path(assets_dir)
    if not base.is_dir():
        raise NotADirectoryError(str(base))
    brand = brand_data or {}
    logos = {}
    entries = brand.get("assets", {}).get("logos", [])
    if not isinstance(entries, list):
        raise ValueError("Expected a list in assets.logos")
    for entry in entries:
        if not isinstance(entry, dict) or not all(entry.get(k) is None or isinstance(entry.get(k), str) for k in ("file", "variant")):
            raise ValueError("Expected logo objects with string file and variant fields in assets.logos")
        if entry.get("file"):
            logos[Path(entry["file"]).name] = entry.get("variant") or ""
    governance = brand.get("governance")
    ledger = governance.get("assets_license") if isinstance(governance, dict) else None
    if not isinstance(ledger, dict):
        ledger = {}
    ledger = {k: v for k, v in ledger.items() if isinstance(v, str) and v.strip()}
    items, warnings = [], []
    vectors = set()
    for path in sorted(base.rglob("*")):
        ext = path.suffix.lower()
        if ext not in EXTENSIONS or path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        role = role_for(path, logos)
        slot = "fonts" if role == "font" else "marks" if role.startswith("mark-") or role == "favicon" else "content"
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1048576), b""):
                digest.update(chunk)
        item = dict(path=rel, role=role, license_slot=slot, license=ledger.get(slot, ""),
                    bytes=path.stat().st_size, sha256=digest.hexdigest())
        if not item["license"]:
            warnings.append(f"{rel}: missing license ({slot})")
        try:
            if ext == ".svg":
                _, sinfo = svg_info(path)
                item.update(sinfo)
                vectors.add(role)
                for note in audit_svg_mark(sinfo, role, filename=rel):
                    warnings.append(f"{rel}: {note}")
            elif ext == ".png":
                with path.open("rb") as stream:
                    header = stream.read(24)
                if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
                    raise ValueError("invalid PNG IHDR")
                item["width"], item["height"] = struct.unpack(">II", header[16:])
            elif ext in (".jpg", ".jpeg"):
                item["width"], item["height"] = jpeg_size(path)
            elif ext == ".webp":
                item["width"], item["height"] = webp_size(path)
            elif ext in FONTS:
                fmeta = font_info(path)
                item["font_metadata"] = fmeta
                for note in audit_font_metadata(fmeta, declared_license=item["license"], filename=rel):
                    warnings.append(f"{rel}: {note}")
        except (ET.ParseError, ValueError, struct.error, zlib.error) as exc:
            warnings.append(f"{rel}: {exc}")
        items.append(item)
    counts = collections.Counter(i["role"] for i in items)
    if counts["mark-full"] and "mark-full" not in vectors:
        warnings.append("Primary mark has no valid SVG vector source")
    return {"$spec": "vintelligence-dam/3.0", "root": str(base), "total_assets": len(items),
            "by_role": dict(counts), "warnings": warnings, "items": items,
            "licenses": {k: ledger.get(k, "") for k in ("marks", "content", "fonts", "code_tokens")}}
