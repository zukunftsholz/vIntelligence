"""vIntelligence's DTCG subset, exchange files, and incoming token diffs."""
import re
from pathlib import Path

if __package__:
    from .contrast import contrast_matrix, contrast_ratio, is_hex
    from .vintelligence_io import load, load_brand
else:
    from contrast import contrast_matrix, contrast_ratio, is_hex
    from vintelligence_io import load, load_brand


DTCG_TYPES = {
    "color", "dimension", "fontFamily", "fontWeight", "duration", "cubicBezier",
    "number", "strokeStyle", "border", "transition", "shadow", "gradient", "typography",
}
MODES = ("light", "dark")
REFERENCE = re.compile(r"\{([\w-]+(?:\.[\w-]+)*)\}")
COLOR = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?(?![0-9a-fA-F])")
TEXT = "semantic.ink.primary"
CANVAS = "semantic.surface.canvas"
UNITS = {"dimension": ("px", "rem", "em", "pt", "mm"), "duration": ("ms", "s")}


def _alias(value):
    match = REFERENCE.fullmatch(value.strip()) if isinstance(value, str) else None
    return match.group(1) if match else None


def _modes(value):
    if isinstance(value, dict) and ("light" in value or "dark" in value):
        return value
    return dict.fromkeys(MODES, value)


def _check_metadata(node, prefix, issues):
    label = prefix or "根节点"
    if "$description" in node and not isinstance(node["$description"], str):
        issues.append(f"{label}: $description 须为字符串")
    if "$extensions" in node and not isinstance(node["$extensions"], dict):
        issues.append(f"{label}: $extensions 须为对象")
    if "$deprecated" in node and not isinstance(node["$deprecated"], (bool, str)):
        issues.append(f"{label}: $deprecated 须为布尔值或字符串")


def _flatten_dtcg(node, prefix="", inherited_type=None, out=None, issues=None, groups=None):
    if out is None:
        out = {}
    if not isinstance(node, dict):
        raise ValueError(f"{prefix or '根节点'} 须为对象")
    if issues is not None:
        _check_metadata(node, prefix, issues)
    kind = node.get("$type", inherited_type)
    children = [k for k in node if not k.startswith("$")]
    if "$value" in node:
        if not prefix or children:
            raise ValueError(f"{prefix or '根节点'}: $value 不得与分组混用")
        out[prefix] = {
            "$type": kind,
            "$value": node["$value"],
            "$description": node.get("$description", ""),
            "$extensions": node.get("$extensions", {}),
            "$deprecated": node.get("$deprecated"),
        }
    else:
        if groups is not None and ("$extensions" in node or "$deprecated" in node):
            groups[prefix or "$root"] = {
                "$extensions": node.get("$extensions", {}),
                "$deprecated": node.get("$deprecated"),
            }
        for key in children:
            if not re.fullmatch(r"[\w-]+", key):
                raise ValueError(f"无法映射到 CSS / Figma 的令牌名: {key!r}")
            _flatten_dtcg(node[key], f"{prefix}.{key}" if prefix else key, kind, out, issues, groups)
    return out


def _resolve_mode(tokens, mode, errors):
    """Each token has at most one outgoing alias per mode. Cache each path once."""
    resolved = {}
    for name in tokens:
        path = {}
        current = name
        while current not in resolved:
            if current in path:
                errors.append(f"{mode} 别名循环: {' → '.join(path)} → {current}")
                break
            path[current] = None
            value = _modes(tokens[current]["$value"]).get(mode)
            target = _alias(value)
            if not target:
                resolved[current] = value
                break
            if target not in tokens:
                errors.append(f"{current}: 别名引用 {value} 不存在 ({mode})")
                break
            if tokens[current]["$type"] != tokens[target]["$type"]:
                errors.append(f"{current}: $type 与 {target} 不符 ({mode})")
                break
            current = target
        resolved.update(dict.fromkeys(path, resolved.get(current)))
    return resolved


def _measure(value, kind):
    if isinstance(value, dict):
        number, unit = value.get("value"), value.get("unit")
        if type(number) in (int, float) and unit in UNITS[kind]:
            return f"{number}{unit}"
    elif isinstance(value, str):
        match = re.fullmatch(r"[+-]?(?:\d*\.)?\d+([a-z]+)", value.strip())
        if match and match[1] in UNITS[kind]:
            return value.strip()
    return None


def _read_tokens(path, errors, warnings=None, label="tokens.dtcg.json", groups_out=None):
    issues = []
    try:
        tokens = _flatten_dtcg(load(path), issues=issues, groups=groups_out)
    except (OSError, ValueError, RecursionError) as exc:
        errors.append(f"{label}: {exc}")
        return {}, {}
    notes = []
    if not tokens:
        issues.append("不含任何有效 $value 令牌")
    names = {}
    for name, token in tokens.items():
        css_name = "--" + name.replace(".", "-")
        if css_name in names:
            issues.append(f"{name} 与 {names[css_name]} 映射到同一变量 {css_name}")
        names[css_name] = name
        kind = token["$type"]
        if not isinstance(kind, str) or kind not in DTCG_TYPES:
            issues.append(f"{name}: 缺少或非法 $type（{kind}）")
            continue
        values = _modes(token["$value"])
        unknown = sorted(k for k in values if k not in MODES)
        if unknown:
            notes.append(f"{name}: 未知模式键 {', '.join(unknown)}（仅支持 light / dark）")
        known_modes = {k: v for k, v in values.items() if k in MODES}
        if set(known_modes) != set(MODES):
            notes.append(f"{name}: 模式键不对称（建议成对提供 light 与 dark）")
        for mode, value in known_modes.items():
            if _alias(value):
                continue
            if kind == "color" and name.startswith("semantic."):
                issues.append(f"{name} ({mode}): 拦截未绑定变量的裸色值 {value}，须引用别名")
            elif kind == "color" and not (isinstance(value, str) and COLOR.fullmatch(value.strip())):
                issues.append(f"{name} ({mode}): 非法 hex 颜色 {value}（本校验子集要求 6 或 8 位 hex 字符串）")
            elif kind == "fontFamily" and isinstance(value, list):
                if not value or not all(isinstance(f, str) and f.strip() for f in value):
                    issues.append(f"{name} ({mode}): fontFamily 数组须为非空字符串列表")
            elif kind in UNITS and _measure(value, kind) is None:
                issues.append(f"{name} ({mode}): 非法 {kind} 数值或单位")
            elif kind == "number" and type(value) not in (int, float):
                issues.append(f"{name} ({mode}): number 须为数值")
            elif value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
                issues.append(f"{name} ({mode}): 非法 $value")
    resolved = {mode: _resolve_mode(tokens, mode, issues) for mode in MODES}
    errors.extend(f"{label}: {issue}" for issue in issues)
    if warnings is not None:
        warnings.extend(f"{label}: {note}" for note in notes)
    return tokens, resolved


def _opaque_hex(value):
    if isinstance(value, str):
        value = value.strip()
        if len(value) == 9 and value[-2:].lower() == "ff":
            value = value[:-2]
        if is_hex(value):
            return value
    return None


def _contrast(tokens, resolved, errors, baseline=()):
    checks = []
    if not any(TEXT in source and CANVAS in source for source in (tokens, baseline)):
        return checks
    pair = f"{TEXT} / {CANVAS}"
    for mode in MODES:
        values = resolved.get(mode, {})
        fg, bg = _opaque_hex(values.get(TEXT)), _opaque_hex(values.get(CANVAS))
        if not fg or not bg or any(tokens[k]["$type"] != "color" for k in (TEXT, CANVAS)):
            errors.append(f"WCAG 2.2 ({mode}): {pair} 缺失或无法解析为不透明颜色")
            continue
        ratio = contrast_ratio(fg, bg)
        checks.append(dict(mode=mode, pair=pair, fg=fg, bg=bg, ratio=round(ratio, 3), ok=ratio >= 4.5))
        if ratio < 4.5:
            errors.append(f"WCAG 2.2 对比度退化（{mode}）：{pair} = {ratio:.3f}:1 < 4.5:1")
    return checks


def diff_tokens(base_path, incoming_path, brand_path=None):
    errors, warnings = [], []
    base_groups, incoming_groups = {}, {}
    base, _ = _read_tokens(base_path, errors, warnings, "base tokens.dtcg.json", groups_out=base_groups)
    incoming, resolved = _read_tokens(incoming_path, errors, warnings, "incoming tokens.dtcg.json", groups_out=incoming_groups)
    if not base or not incoming:
        return dict(ok=False, errors=errors, warnings=warnings, changed=[], contrast_checks=[], added=[], removed=[])
    changed = []
    for key in sorted(base.keys() & incoming.keys()):
        old, new = base[key], incoming[key]
        val_same = _modes(old["$value"]) == _modes(new["$value"])
        meta_diffs = {field: (old["$" + field], new["$" + field])
                      for field in ("type", "extensions", "description", "deprecated")
                      if old["$" + field] != new["$" + field]}
        if val_same and not meta_diffs:
            continue
        row = dict(token=key, old=old["$value"], new=new["$value"])
        for field, (ov, nv) in meta_diffs.items():
            row["old_" + field] = ov
            row["new_" + field] = nv
        changed.append(row)
    for gkey in sorted(base_groups.keys() | incoming_groups.keys()):
        old_g = base_groups.get(gkey, {"$extensions": {}, "$deprecated": None})
        new_g = incoming_groups.get(gkey, {"$extensions": {}, "$deprecated": None})
        if old_g == new_g:
            continue
        row = dict(token=f"$group:{gkey}")
        for field in ("extensions", "deprecated"):
            if old_g["$" + field] != new_g["$" + field]:
                row["old_" + field] = old_g["$" + field]
                row["new_" + field] = new_g["$" + field]
        changed.append(row)
    checks = _contrast(incoming, resolved, errors, base)
    if brand_path is not None:
        try:
            issues = []
            list(contrast_matrix(load_brand(brand_path), issues))
            errors.extend("brand.json: " + issue for issue in issues)
        except (OSError, ValueError, RecursionError) as exc:
            errors.append(f"读取 brand.json 失败：{exc}")
    return dict(ok=not errors, errors=errors, warnings=warnings, changed=changed, contrast_checks=checks,
                added=sorted(incoming.keys() - base.keys()), removed=sorted(base.keys() - incoming.keys()))


def _check_design(text, tokens, has_manifest, errors, warnings):
    header = re.match(r"\s*---[ \t]*\n(.*?)^---[ \t]*$", text, re.M | re.S)
    if not header:
        warnings.append("DESIGN.md 缺少完整的 YAML frontmatter")
    else:
        found = {}
        for field, raw in re.findall(r"^(tokens|components_manifest):[ \t]*([^\n]*)", header[1], re.M):
            found.setdefault(field, []).append(raw)
        if "tokens" not in found:
            warnings.append("DESIGN.md 缺少 tokens 指针")
        for field, raws in found.items():
            if len(raws) > 1:
                errors.append(f"DESIGN.md {field} 指针重复（出现 {len(raws)} 次）")
            target = "tokens.dtcg.json" if field == "tokens" else "components.manifest.json"
            for raw in raws:
                value = raw.split(" #", 1)[0].strip().strip("\"'")
                if value not in (target, "./" + target) or (field == "components_manifest" and not has_manifest):
                    errors.append(f"DESIGN.md {field} 须指向同目录的 {target}")
    if len(text.splitlines()) > 500:
        warnings.append("DESIGN.md 超过 500 行（建议将细则下沉至子文档）")
    for ref in sorted(set(REFERENCE.findall(text)) - tokens.keys()):
        errors.append(f"DESIGN.md 引用了不存在的令牌 {{{ref}}}")
    palette = {v.strip().lower() for t in tokens.values() if t["$type"] == "color"
               for v in _modes(t["$value"]).values() if isinstance(v, str)}
    for color in sorted(set(COLOR.findall(text))):
        if color.lower() not in palette:
            warnings.append(f"DESIGN.md 含未在 tokens.dtcg.json 声明的色值 {color}（反例/旧稿引用可忽略；实际用色须先入令牌）")


_CSS_GENERIC_FAMILIES = {
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui",
    "ui-serif", "ui-sans-serif", "ui-monospace", "ui-rounded", "emoji", "math", "fangsong",
}


def _format_font_family_list(items):
    parts = []
    for raw in items:
        s = str(raw).strip()
        if not s:
            continue
        if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
            parts.append(s)
        elif s.lower() in _CSS_GENERIC_FAMILIES or re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", s):
            parts.append(s)
        else:
            escaped = s.replace('"', '\\"')
            parts.append(f'"{escaped}"')
    return ", ".join(parts)


def _norm_font_css(text):
    parts = [p.strip() for p in text.split(",") if p.strip()]
    out = []
    for p in parts:
        if len(p) >= 2 and p[0] == p[-1] and p[0] in ("'", '"'):
            inner = p[1:-1].strip()
            out.append(inner if inner.lower() in _CSS_GENERIC_FAMILIES else f'"{inner}"')
        elif p.lower() in _CSS_GENERIC_FAMILIES or re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", p):
            out.append(p)
        else:
            out.append(f'"{p}"')
    return ", ".join(out)


def _css_value(value):
    if isinstance(value, list):
        return _norm_font_css(_format_font_family_list(value))
    if isinstance(value, dict) and "unit" in value and "value" in value:
        value = f"{value['value']}{value['unit']}"
    value = str(value).strip()
    if COLOR.fullmatch(value):
        return value.lower()
    target = _alias(value)
    if target:
        return "var(--" + target.replace(".", "-") + ")"
    return re.sub(r"^var\(\s*(--[\w-]+)\s*\)$", r"var(\1)", value)


def _parse_light_dark(raw):
    text = raw.strip()
    if not text.lower().startswith("light-dark(") or not text.endswith(")"):
        return None
    inner = text[len("light-dark("):-1]
    depth = 0
    split_at = None
    for idx, ch in enumerate(inner):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            if split_at is not None:
                return None
            split_at = idx
    if depth != 0 or split_at is None:
        return None
    left, right = inner[:split_at].strip(), inner[split_at + 1:].strip()
    return (left, right) if left and right else None


def _compare_css_binding(name, mode, raw, token_name, mode_map, resolved, errors, warnings):
    value = mode_map.get(mode)
    is_font_list = isinstance(value, list) and bool(value) and all(isinstance(v, str) for v in value)
    scalar = isinstance(value, (str, int, float)) or (isinstance(value, dict) and "unit" in value) or is_font_list
    if not scalar:
        return
    actual_css = _norm_font_css(raw) if is_font_list else _css_value(raw)
    expected_css = _css_value(value)
    if actual_css != expected_css:
        resolved_val = resolved.get(mode, {}).get(token_name)
        if _alias(value) and resolved_val is not None and actual_css == _css_value(resolved_val):
            warnings.append(f"tokens.css {name} ({mode}): 展开了别名值 {raw.strip()}（建议保留 {expected_css} 以便双向互转）")
        else:
            errors.append(f"tokens.css {name} ({mode}): 数值与 tokens.dtcg.json 漂移"
                          f"（期望 {expected_css}，实际 {raw.strip()}）")


def _check_css(text, tokens, resolved, errors, warnings):
    expected = {"--" + name.replace(".", "-"): (name, _modes(info["$value"])) for name, info in tokens.items()}
    seen = {mode: set() for mode in MODES}
    stack = []
    uses_light_dark = False
    has_color_scheme = False
    parts = re.split(r"([{};])", re.sub(r"/\*.*?\*/", "", text, flags=re.S))
    for term, delimiter in zip(parts[::2], parts[1::2]):
        if delimiter == "{":
            mode = stack[-1] if stack else "light"
            if "forced-colors" in term:
                mode = None
            elif (re.search(r'''data-theme\s*=\s*["']?light\b''', term)
                  and not re.search(r''':not\([^)]*data-theme\s*=\s*["']?light\b''', term)):
                mode = "light"
            elif re.search(r'''prefers-color-scheme\s*:\s*dark\b|data-theme\s*=\s*["']?dark\b|\.dark\b''', term):
                mode = "dark"
            stack.append(mode)
            continue
        name, _, raw = term.strip().partition(":")
        name = name.strip()
        if stack and stack[-1] in MODES and name.lower() == "color-scheme" and raw.strip():
            has_color_scheme = True
        if stack and stack[-1] in MODES and name in expected:
            token_name, mode_map = expected[name]
            ld = _parse_light_dark(raw)
            if ld is not None:
                uses_light_dark = True
                for ld_mode, ld_raw in zip(MODES, ld):
                    seen[ld_mode].add(name)
                    _compare_css_binding(name, ld_mode, ld_raw, token_name, mode_map, resolved, errors, warnings)
            else:
                mode = stack[-1]
                seen[mode].add(name)
                _compare_css_binding(name, mode, raw, token_name, mode_map, resolved, errors, warnings)
        if delimiter == "}":
            if not stack:
                errors.append("tokens.css: 多余的结束括号")
                return
            stack.pop()
    if stack:
        errors.append("tokens.css: 存在未闭合的规则")
    if uses_light_dark and not has_color_scheme:
        warnings.append("tokens.css 使用了 light-dark() 但未声明 color-scheme（须声明 color-scheme: light dark）")
    missing = sorted(expected.keys() - seen["light"])
    if missing:
        warnings.append(f"tokens.css 未覆盖全部 DTCG 令牌（缺 {len(missing)} 项，如 {missing[0]}）")
    for name, (_, values) in expected.items():
        if values.get("light") != values.get("dark") and name not in seen["dark"]:
            errors.append(f"tokens.css {name}: 缺 dark 模式绑定")


def _check_components(data, tokens, errors, warnings):
    filename = "components.manifest.json"
    if not isinstance(data, dict) or not isinstance(data.get("components"), list):
        errors.append(f"{filename}: components 须为数组")
        return 0
    if "tokens_ref" not in data or data.get("tokens_ref") in (None, ""):
        warnings.append(f"{filename}: 缺少 tokens_ref（默认按同目录 tokens.dtcg.json 解析）")
    elif data.get("tokens_ref") not in ("./tokens.dtcg.json", "tokens.dtcg.json"):
        errors.append(f"{filename}: tokens_ref 须指向同目录的 tokens.dtcg.json")
    names = set()
    for i, comp in enumerate(data["components"]):
        if not isinstance(comp, dict):
            errors.append(f"{filename}: components[{i}] 须为对象")
            continue
        name = comp.get("name")
        if not isinstance(name, str) or not name.strip() or name in names:
            errors.append(f"{filename}: components[{i}].name 为空或重复")
            continue
        names.add(name)
        label = f"{filename} {name}"
        layout = comp.get("layout")
        if layout is None:
            warnings.append(f"{label}: 缺 layout（Auto Layout 盒模型，防 Figma 写入扁平化）")
            layout = {}
        elif not isinstance(layout, dict):
            errors.append(f"{label}: layout 须为对象")
            layout = {}
        elif layout.get("mode") not in ("vertical", "horizontal", "grid", "wrap"):
            errors.append(f"{label}: layout.mode 须为 vertical / horizontal / grid / wrap")
        variants = comp.get("variants", {})
        if not isinstance(variants, dict):
            errors.append(f"{label}: variants 须为对象")
        else:
            for axis, options in variants.items():
                if (not axis.strip() or not isinstance(options, list) or not options
                        or not all(isinstance(v, str) and v.strip() for v in options)
                        or len(set(options)) != len(options)):
                    errors.append(f"{label}: variants.{axis} 须为不重复的非空选项列表")
        bindings = comp.get("tokens", {})
        if not isinstance(bindings, dict):
            errors.append(f"{label}: tokens 须为对象")
            bindings = {}
        elif not bindings:
            warnings.append(f"{label}: 缺少 tokens 绑定")
        for group, fields in (("layout", layout), ("tokens", bindings)):
            for slot, value in fields.items():
                if group == "layout" and slot not in ("padding", "gap"):
                    continue
                target = _alias(value)
                field = f"{label}.{group}.{slot}"
                if target is None:
                    if slot in ("padding", "gap", "radius") and _measure(value, "dimension") is not None:
                        warnings.append(f"{field}: 使用了字面量尺寸 {value}（建议绑定 dimension 令牌）")
                        continue
                    errors.append(f"{field}: 无效令牌绑定 {value}")
                    continue
                if target not in tokens:
                    errors.append(f"{field}: 无效令牌绑定 {value}")
                    continue
                kind = tokens[target]["$type"]
                if slot in ("padding", "gap", "radius") and kind != "dimension":
                    errors.append(f"{field}: 须绑定 dimension 令牌")
                if (slot in ("background", "foreground", "color") or kind == "color") and (
                        kind != "color" or not target.startswith("semantic.")):
                    errors.append(f"{field}: 须绑定 semantic 颜色令牌")
    return len(data["components"])


_EXT_URL_RE = re.compile(r"""(?:https?:)?//""", re.I)
_CSS_EXT_RE = re.compile(r"""(?:@import\s+(?:url\(\s*)?["']?|url\(\s*["']?)((?:https?:)?//[^"')\s]+)""", re.I)
_CSS_IMAGE_SET_RE = re.compile(r"""image-set\(([^)]*)\)""", re.I | re.S)
_HTML_EXT_ATTR_RE = re.compile(
    r"""<(?:script|img|iframe|source|audio|video|embed)\b[^>]*\b(?:src|poster)\s*=\s*(?:"\s*((?:https?:)?//[^"\s]+)"|'\s*((?:https?:)?//[^'\s]+)'|((?:https?:)?//[^\s"'=<>`]+))""",
    re.I,
)
_HTML_SRCSET_RE = re.compile(r"""\bsrcset\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""", re.I)
_HTML_INLINE_STYLE_RE = re.compile(r"""\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_HTML_EXT_LINK_RE = re.compile(r"""<link\b[^>]*>""", re.I)
_HTML_STYLE_RE = re.compile(r"""<style\b[^>]*>(.*?)</style>""", re.I | re.S)
_REDUCED_MOTION_RE = re.compile(r"""@media\b[^{]*\bprefers-reduced-motion\b""", re.I)
_AT_PAGE_RE = re.compile(r"""@page\b[^{]*\{([^}]*)\}""", re.I | re.S)
_PRINT_UNIT_RE = re.compile(r"""\b(?:A[3-6]|B5|letter|legal)\b|\d(?:\.\d+)?\s*(?:mm|cm|in|pt)\b""", re.I)
_TINY_FONT_RE = re.compile(r"""font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(pt|px)\b""", re.I)
_FORCED_COLORS_RE = re.compile(r"""@media\b[^{]*\bforced-colors\b""", re.I)
_DARK_SUPPORT_RE = re.compile(r"""prefers-color-scheme\s*:\s*dark\b|data-theme\s*=\s*["']?dark\b|\.dark\b""", re.I)


def _strip_css_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def _strip_html_comments(text):
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _attr_val(match):
    if not match:
        return ""
    for group in match.groups():
        if group is not None:
            return group.strip()
    return ""


def _has_external_css(text):
    clean = _strip_css_comments(text)
    if _CSS_EXT_RE.search(clean):
        return True
    for body in _CSS_IMAGE_SET_RE.findall(clean):
        if re.search(r"""(?:["']|url\(\s*["']?)\s*(?:https?:)?//""", body, re.I):
            return True
    return False


def _has_external_html(text):
    clean = _strip_html_comments(text)
    if _HTML_EXT_ATTR_RE.search(clean):
        return True
    for match in _HTML_SRCSET_RE.finditer(clean):
        for part in _attr_val(match).split(","):
            tokens = part.strip().split()
            if tokens and _EXT_URL_RE.match(tokens[0]):
                return True
    for match in _HTML_INLINE_STYLE_RE.finditer(clean):
        if _has_external_css(_attr_val(match)):
            return True
    for tag in _HTML_EXT_LINK_RE.findall(clean):
        rel_val = _attr_val(re.search(r"""\brel\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""", tag, re.I))
        href_val = _attr_val(re.search(r"""\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""", tag, re.I))
        if not href_val or not _EXT_URL_RE.match(href_val):
            continue
        rels = {r.lower() for r in rel_val.split()}
        if rels & {"stylesheet", "preload", "modulepreload", "icon", "apple-touch-icon", "preconnect", "dns-prefetch"}:
            return True
    for block in _HTML_STYLE_RE.findall(clean):
        if _has_external_css(block):
            return True
    return False


def _check_offline_and_motion_specimens(root, errors, warnings=None):
    css_texts = {}
    html_texts = {}
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel_parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in rel_parts) or path.is_symlink() or not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in (".html", ".htm", ".css"):
            continue
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{rel}: {exc}")
            continue
        if suffix == ".css":
            css_texts[rel] = text
            if _has_external_css(text):
                errors.append(f"{rel}: 拦截外部网络资源加载（须离线自包含，无外部 CDN 请求）")
        else:
            html_texts[rel] = text
            if _has_external_html(text):
                errors.append(f"{rel}: 拦截外部网络资源加载（须离线自包含，无外部 CDN 请求）")
    if "motion.tokens.css" in css_texts:
        if not _REDUCED_MOTION_RE.search(_strip_css_comments(css_texts["motion.tokens.css"])):
            errors.append("motion.tokens.css: 缺少 prefers-reduced-motion 静态终帧规则")
    if "motion-specimen.html" in html_texts:
        specimen_css = "\n".join(_HTML_STYLE_RE.findall(_strip_html_comments(html_texts["motion-specimen.html"])))
        combined = _strip_css_comments(specimen_css + "\n" + css_texts.get("motion.tokens.css", ""))
        if not _REDUCED_MOTION_RE.search(combined):
            errors.append("motion-specimen.html: 缺少 prefers-reduced-motion 静态终帧规则")

    if warnings is not None:
        if "publication-specimen.html" in html_texts:
            pub_html = _strip_html_comments(html_texts["publication-specimen.html"])
            pub_css = _strip_css_comments("\n".join(_HTML_STYLE_RE.findall(pub_html)))
            page_blocks = _AT_PAGE_RE.findall(pub_css)
            if not page_blocks:
                warnings.append("publication-specimen.html: 缺少 CSS @page 印刷版面规则（Tier 1 静态出版须声明纸幅与边距）")
            elif not any(_PRINT_UNIT_RE.search(blk) for blk in page_blocks):
                warnings.append("publication-specimen.html: @page 规则缺少物理纸幅或 mm/cm/in/pt 尺寸声明")
            tiny = [f"{v}{u}" for v, u in _TINY_FONT_RE.findall(pub_css)
                    if (u.lower() == "pt" and 0 < float(v) < 6.0) or (u.lower() == "px" and 0 < float(v) < 8.0)]
            if tiny:
                warnings.append(f"publication-specimen.html: 检测到极小印刷字号（{tiny[0]}），低于清晰印制底线")

        if "brand-book.html" in html_texts:
            bb_html = _strip_html_comments(html_texts["brand-book.html"])
            bb_styles = _HTML_STYLE_RE.findall(bb_html)
            if bb_styles:
                bb_css = _strip_css_comments("\n".join(bb_styles) + "\n" + css_texts.get("tokens.css", ""))
                if not _FORCED_COLORS_RE.search(bb_css):
                    warnings.append("brand-book.html: 缺少 @media (forced-colors: active) 高对比度系统主题适配")
                if not _DARK_SUPPORT_RE.search(bb_css) and not _DARK_SUPPORT_RE.search(bb_html):
                    warnings.append("brand-book.html: 缺少深色模式支持（prefers-color-scheme: dark 或 [data-theme=\"dark\"]）")


def validate_contract(edition_dir, strict=False):
    root = Path(edition_dir)
    errors, warnings = [], []
    if not root.is_dir():
        return dict(ok=False, errors=[f"目录不存在：{root}"], warnings=[], summary={})
    tokens, resolved = _read_tokens(root / "tokens.dtcg.json", errors, warnings)
    checks = _contrast(tokens, resolved, errors)
    design = root / "DESIGN.md"
    css = root / "tokens.css"
    manifest = root / "components.manifest.json"
    count = 0
    for path in (design, css, manifest):
        try:
            if path == design:
                _check_design(path.read_text(encoding="utf-8-sig"), tokens, manifest.is_file(), errors, warnings)
            elif path == css:
                if not path.exists():
                    warnings.append("缺少 tokens.css")
                else:
                    _check_css(path.read_text(encoding="utf-8-sig"), tokens, resolved, errors, warnings)
            elif path.exists():
                count = _check_components(load(path), tokens, errors, warnings)
        except (OSError, ValueError, RecursionError) as exc:
            errors.append(f"{path.name}: {exc}")
    _check_offline_and_motion_specimens(root, errors, warnings)
    summary = dict(tokens=len(tokens), components=count, has_design_md=design.is_file(),
                   has_tokens_css=css.is_file(), has_components_manifest=manifest.is_file())
    return dict(ok=not errors and not (strict and warnings), errors=errors, warnings=warnings,
                summary=summary, contrast_checks=checks)


def _format_css_value(value):
    if isinstance(value, list):
        return _format_font_family_list(value)
    if isinstance(value, dict) and "unit" in value and "value" in value:
        return f"{value['value']}{value['unit']}"
    raw = str(value).strip()
    target = _alias(raw)
    if target:
        return "var(--" + target.replace(".", "-") + ")"
    return raw


COMPILE_TARGETS = ("css", "tailwind", "docusaurus", "vitepress")


def compile_tokens_css(dtcg_path, tailwind=False, target=None):
    """Deterministically compile tokens.dtcg.json into isomorphic CSS custom properties (no UI templates)."""
    mode_target = (target or ("tailwind" if tailwind else "css")).strip().lower()
    if mode_target not in COMPILE_TARGETS:
        raise ValueError(f"Unsupported compile target {mode_target!r}; choose from {', '.join(COMPILE_TARGETS)}")
    p = Path(dtcg_path)
    errors, warnings = [], []
    tokens, resolved = _read_tokens(p, errors, warnings, label=p.name)
    _contrast(tokens, resolved, errors)
    if errors:
        raise ValueError("; ".join(errors))

    root_lines = ["  color-scheme: light dark;"]
    dark_lines = []
    tw_lines = []

    for name, info in tokens.items():
        css_var = "--" + name.replace(".", "-")
        mode_map = _modes(info["$value"])
        light_raw = mode_map.get("light")
        dark_raw = mode_map.get("dark")
        is_font_list = info.get("$type") == "fontFamily" and isinstance(light_raw, list) and bool(light_raw)
        scalar = isinstance(light_raw, (str, int, float)) or (isinstance(light_raw, dict) and "unit" in light_raw) or is_font_list
        if not scalar:
            continue
        light_css = _format_css_value(light_raw)
        root_lines.append(f"  {css_var}: {light_css};")
        if dark_raw is not None and _css_value(dark_raw) != _css_value(light_raw):
            dark_lines.append(f"  {css_var}: {_format_css_value(dark_raw)};")

        if mode_target == "tailwind":
            kind = info.get("$type", "")
            slug = name[len("semantic."):].replace(".", "-") if name.startswith("semantic.") else name.replace(".", "-")
            if kind == "color" and name.startswith("semantic."):
                tw_lines.append(f"  --color-{slug}: var({css_var});")
            elif kind == "fontFamily":
                tw_lines.append(f"  --font-{slug}: var({css_var});")
            elif kind == "dimension" and "radius" in name:
                tw_lines.append(f"  --radius-{slug}: var({css_var});")

    chunks = [
        f"/* Isomorphic CSS custom properties compiled from {p.name} */",
        ":root {\n" + "\n".join(root_lines) + "\n}",
        "[data-theme=\"light\"] {\n  color-scheme: light;\n}",
    ]
    if dark_lines:
        indented_dark = "\n".join("  " + ln for ln in dark_lines)
        chunks.append(
            "@media (prefers-color-scheme: dark) {\n"
            "  :root:not([data-theme=\"light\"]) {\n"
            "    color-scheme: dark;\n"
            + indented_dark + "\n"
            "  }\n"
            "}"
        )
        chunks.append("[data-theme=\"dark\"] {\n  color-scheme: dark;\n" + "\n".join(dark_lines) + "\n}")
    if mode_target == "tailwind" and tw_lines:
        chunks.append("/* Optional Tailwind CSS v4 @theme bridge */\n@theme {\n" + "\n".join(tw_lines) + "\n}")
    elif mode_target == "docusaurus":
        doc_map = [
            ("--ifm-color-primary", "semantic.brand.accent"),
            ("--ifm-background-color", "semantic.surface.canvas"),
            ("--ifm-font-color-base", "semantic.ink.primary"),
            ("--ifm-color-content-secondary", "semantic.ink.muted"),
        ]
        doc_lines = [f"  {hook}: var(--{tok.replace('.', '-')});" for hook, tok in doc_map if tok in tokens]
        if doc_lines:
            chunks.append("/* Optional Docusaurus (Infima) variable bridge */\n:root {\n" + "\n".join(doc_lines) + "\n}")
    elif mode_target == "vitepress":
        vp_map = [
            ("--vp-c-brand-1", "semantic.brand.accent"),
            ("--vp-c-bg", "semantic.surface.canvas"),
            ("--vp-c-text-1", "semantic.ink.primary"),
            ("--vp-c-text-2", "semantic.ink.muted"),
        ]
        vp_lines = [f"  {hook}: var(--{tok.replace('.', '-')});" for hook, tok in vp_map if tok in tokens]
        if vp_lines:
            chunks.append("/* Optional VitePress variable bridge */\n:root {\n" + "\n".join(vp_lines) + "\n}")
    return "\n\n".join(chunks) + "\n"


def _hex_to_figma_rgba(hex_str):
    h = hex_str.strip().lstrip("#")
    if len(h) not in (6, 8):
        raise ValueError(f"Invalid hex color for Figma RGBA: {hex_str}")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
    return {"r": round(r, 6), "g": round(g, 6), "b": round(b, 6), "a": round(a, 6)}


def _figma_rgba_to_hex(rgba):
    def ch(v):
        return max(0, min(255, int(round(float(v) * 255))))
    r, g, b = ch(rgba["r"]), ch(rgba["g"]), ch(rgba["b"])
    a = ch(rgba.get("a", 1.0))
    if a < 255:
        return "#{:02X}{:02X}{:02X}{:02X}".format(r, g, b, a)
    return "#{:02X}{:02X}{:02X}".format(r, g, b)


def _split_measure(val, kind):
    if isinstance(val, dict) and "value" in val and "unit" in val:
        return float(val["value"]), str(val["unit"])
    if isinstance(val, str):
        m = re.fullmatch(r"([+-]?(?:\d*\.)?\d+)([a-z]+)", val.strip())
        if m:
            num = float(m.group(1))
            return (int(num) if num.is_integer() else num), m.group(2)
    raise ValueError(f"Invalid {kind} measure: {val!r}")


def export_figma_variables(dtcg_path):
    """Export validated tokens.dtcg.json into Figma Variables JSON (collections, modes, RGBA, VARIABLE_ALIAS)."""
    p = Path(dtcg_path)
    errors, warnings = [], []
    tokens, resolved = _read_tokens(p, errors, warnings, label=p.name)
    _contrast(tokens, resolved, errors)
    if errors:
        raise ValueError("; ".join(errors))

    buckets = {}
    for name, info in tokens.items():
        figma_ext = info.get("$extensions", {}).get("com.figma", {})
        coll = figma_ext.get("collection") if isinstance(figma_ext, dict) else None
        if not isinstance(coll, str) or not coll.strip():
            coll = "Primitive" if name.startswith("primitive.") else "Semantic" if name.startswith("semantic.") else "Tokens"
        buckets.setdefault(coll, []).append((name, info))

    collections = []
    for coll_name, entries in buckets.items():
        has_dark = any(
            _css_value(_modes(info["$value"]).get("light")) != _css_value(_modes(info["$value"]).get("dark"))
            for _, info in entries
        )
        modes = [{"modeId": "light", "name": "Light"}, {"modeId": "dark", "name": "Dark"}] if has_dark else [{"modeId": "light", "name": "Default"}]
        variables = []
        for name, info in entries:
            kind = info["$type"]
            mode_map = _modes(info["$value"])
            figma_ext = info.get("$extensions", {}).get("com.figma", {})
            has_figma_ext = isinstance(figma_ext, dict) and bool(figma_ext)
            scopes = figma_ext.get("scopes") if has_figma_ext and isinstance(figma_ext.get("scopes"), list) else ["ALL_SCOPES"]
            unit = None
            was_array = False

            def encode_val(raw):
                nonlocal unit, was_array
                target_tok = _alias(raw)
                if target_tok:
                    return {"type": "VARIABLE_ALIAS", "id": "VariableID:" + target_tok}
                if kind == "color":
                    return _hex_to_figma_rgba(raw)
                if kind in UNITS:
                    num, u = _split_measure(raw, kind)
                    unit = u
                    return num
                if kind == "number":
                    return raw
                if kind == "fontFamily" and isinstance(raw, list):
                    was_array = True
                    return _format_font_family_list(raw)
                return str(raw)

            resolved_type = "COLOR" if kind == "color" else "FLOAT" if kind in ("dimension", "duration", "number") else "STRING"
            vbm = {"light": encode_val(mode_map["light"])}
            if has_dark:
                vbm["dark"] = encode_val(mode_map["dark"])
            vint_meta = {"dtcgType": kind}
            if unit:
                vint_meta["unit"] = unit
            if was_array:
                vint_meta["wasArray"] = True
            if has_figma_ext:
                vint_meta["hasFigmaExt"] = True
            var_obj = {
                "id": "VariableID:" + name,
                "name": name.replace(".", "/"),
                "resolvedType": resolved_type,
                "valuesByMode": vbm,
                "scopes": scopes,
                "description": info.get("$description", ""),
                "codeSyntax": {"WEB": "var(--" + name.replace(".", "-") + ")"},
                "extensions": {"com.vintelligence": vint_meta},
            }
            if info.get("$deprecated") is not None:
                var_obj["deprecated"] = info["$deprecated"]
            variables.append(var_obj)
        collections.append({
            "id": "VariableCollectionId:" + coll_name.lower(),
            "name": coll_name,
            "defaultModeId": "light",
            "modes": modes,
            "variables": variables,
        })
    return {
        "$spec": "vintelligence-figma-variables/1.0",
        "source": p.name,
        "collections": collections,
    }


def _norm_figma_path(raw_name):
    parts = [re.sub(r"[^A-Za-z0-9_-]+", "-", seg.strip()).strip("-") for seg in str(raw_name).replace("\\", "/").split("/") if seg.strip()]
    if not parts:
        raise ValueError(f"Invalid Figma variable name: {raw_name!r}")
    return ".".join(parts)


def import_figma_variables(figma_path):
    """Import Figma Variables JSON (nested collections or Figma REST API meta.* shape) into W3C DTCG JSON."""
    data = load(figma_path)
    if not isinstance(data, dict):
        raise ValueError("Figma Variables JSON must be an object")

    collections_list = []
    if isinstance(data.get("collections"), list):
        collections_list = data["collections"]
    else:
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else data
        vc_map = meta.get("variableCollections")
        v_map = meta.get("variables")
        if isinstance(vc_map, dict) and isinstance(v_map, dict):
            by_coll = {}
            for vid, vobj in v_map.items():
                if not isinstance(vobj, dict):
                    continue
                vcopy = dict(vobj)
                vcopy.setdefault("id", vid)
                by_coll.setdefault(vcopy.get("variableCollectionId", ""), []).append(vcopy)
            for cid, cobj in vc_map.items():
                if not isinstance(cobj, dict):
                    continue
                collections_list.append({
                    "id": cid,
                    "name": cobj.get("name", cid),
                    "defaultModeId": cobj.get("defaultModeId"),
                    "modes": cobj.get("modes", []),
                    "variables": by_coll.get(cid, []),
                })
        else:
            raise ValueError("Expected 'collections' list or Figma REST API 'variableCollections'/'variables'")

    id_to_path = {}
    for coll in collections_list:
        for var in coll.get("variables", []):
            if isinstance(var, dict) and var.get("id") and var.get("name"):
                id_to_path[var["id"]] = _norm_figma_path(var["name"])

    root = {"$description": "Imported from Figma Variables JSON via vIntelligence."}
    for coll in collections_list:
        coll_name = str(coll.get("name") or "").strip()
        mode_roles = {}
        modes = coll.get("modes", [])
        for idx, m in enumerate(modes):
            if not isinstance(m, dict) or not m.get("modeId"):
                continue
            mname = str(m.get("name") or "").strip().lower()
            if "dark" in mname:
                mode_roles[m["modeId"]] = "dark"
            elif "light" in mname or mname == "default" or idx == 0:
                mode_roles[m["modeId"]] = "light"
        if not mode_roles and coll.get("defaultModeId"):
            mode_roles[coll["defaultModeId"]] = "light"

        for var in coll.get("variables", []):
            if not isinstance(var, dict) or not var.get("name"):
                continue
            path = _norm_figma_path(var["name"])
            vext = var.get("extensions", {}).get("com.vintelligence", {}) if isinstance(var.get("extensions"), dict) else {}
            rtype = str(var.get("resolvedType") or "").upper()
            dtcg_type = vext.get("dtcgType")
            unit = vext.get("unit")
            if not dtcg_type:
                if rtype == "COLOR":
                    dtcg_type = "color"
                elif rtype == "FLOAT":
                    if any(seg in path.lower().split(".") for seg in ("space", "spacing", "radius", "size", "gap", "padding", "width", "height")):
                        dtcg_type = "dimension"
                        unit = unit or "px"
                    else:
                        dtcg_type = "number"
                else:
                    dtcg_type = "fontFamily" if "font" in path.lower() else "number"

            def decode_val(raw):
                if isinstance(raw, dict) and raw.get("type") == "VARIABLE_ALIAS":
                    tid = raw.get("id")
                    if tid not in id_to_path:
                        raise ValueError(f"{path}: unresolved VARIABLE_ALIAS {tid!r}")
                    return "{" + id_to_path[tid] + "}"
                if dtcg_type == "color":
                    if isinstance(raw, dict) and all(k in raw for k in ("r", "g", "b")):
                        return _figma_rgba_to_hex(raw)
                    if isinstance(raw, str):
                        return raw.strip()
                    raise ValueError(f"{path}: invalid Figma color value {raw!r}")
                if dtcg_type in UNITS:
                    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                        num = int(raw) if float(raw).is_integer() else raw
                        return f"{num}{unit or ('px' if dtcg_type == 'dimension' else 'ms')}"
                    return str(raw)
                if dtcg_type == "fontFamily" and vext.get("wasArray") and isinstance(raw, str):
                    return [part.strip().strip("\"'") for part in raw.split(",") if part.strip().strip("\"'")]
                return raw

            vbm = var.get("valuesByMode", {})
            if not isinstance(vbm, dict) or not vbm:
                raise ValueError(f"{path}: missing valuesByMode")
            mode_vals = {}
            for mid, raw in vbm.items():
                role = mode_roles.get(mid)
                if role in MODES:
                    mode_vals[role] = decode_val(raw)
            if not mode_vals:
                first_val = next(iter(vbm.values()))
                mode_vals["light"] = decode_val(first_val)
            if "light" in mode_vals and "dark" in mode_vals and mode_vals["light"] != mode_vals["dark"]:
                final_val = {"light": mode_vals["light"], "dark": mode_vals["dark"]}
            else:
                final_val = mode_vals.get("light", mode_vals.get("dark"))

            node_obj = {"$type": dtcg_type, "$value": final_val}
            if var.get("description"):
                node_obj["$description"] = str(var["description"])
            if var.get("deprecated") is not None:
                node_obj["$deprecated"] = var["deprecated"]
            scopes = var.get("scopes")
            has_explicit_scopes = isinstance(scopes, list) and bool(scopes) and scopes != ["ALL_SCOPES"]
            emit_figma_ext = bool(vext.get("hasFigmaExt")) or has_explicit_scopes or (
                coll_name and coll_name not in ("Primitive", "Semantic", "Tokens")
            )
            if coll_name and emit_figma_ext:
                figma_meta = {"collection": coll_name}
                if isinstance(scopes, list) and scopes:
                    figma_meta["scopes"] = scopes
                node_obj["$extensions"] = {"com.figma": figma_meta}

            cur = root
            segs = path.split(".")
            for seg in segs[:-1]:
                cur = cur.setdefault(seg, {})
            cur[segs[-1]] = node_obj
    return root
