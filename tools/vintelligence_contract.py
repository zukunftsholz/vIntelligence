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


def _flatten_dtcg(node, prefix="", inherited_type=None, out=None):
    if out is None:
        out = {}
    if not isinstance(node, dict):
        raise ValueError(f"{prefix or '根节点'} 须为对象")
    kind = node.get("$type", inherited_type)
    children = [k for k in node if not k.startswith("$")]
    if "$value" in node:
        if not prefix or children:
            raise ValueError(f"{prefix or '根节点'}: $value 不得与分组混用")
        out[prefix] = {"$type": kind, "$value": node["$value"],
                       "$description": node.get("$description", ""), "$extensions": node.get("$extensions", {})}
    else:
        for key in children:
            if not re.fullmatch(r"[\w-]+", key):
                raise ValueError(f"无法映射到 CSS / Figma 的令牌名: {key!r}")
            _flatten_dtcg(node[key], f"{prefix}.{key}" if prefix else key, kind, out)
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


def _read_tokens(path, errors, warnings=None, label="tokens.dtcg.json"):
    try:
        tokens = _flatten_dtcg(load(path))
    except (OSError, ValueError, RecursionError) as exc:
        errors.append(f"{label}: {exc}")
        return {}, {}
    issues = []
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
        if set(values) != set(MODES):
            notes.append(f"{name}: 模式键不对称（建议成对提供 light 与 dark）")
        for mode, value in values.items():
            if _alias(value):
                continue
            if kind == "color" and name.startswith("semantic."):
                issues.append(f"{name} ({mode}): 拦截未绑定变量的裸色值 {value}，须引用别名")
            elif kind == "color" and not (isinstance(value, str) and COLOR.fullmatch(value.strip())):
                issues.append(f"{name} ({mode}): 非法 hex 颜色 {value}")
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
    base, _ = _read_tokens(base_path, errors, warnings, "base tokens.dtcg.json")
    incoming, resolved = _read_tokens(incoming_path, errors, warnings, "incoming tokens.dtcg.json")
    if not base or not incoming:
        return dict(ok=False, errors=errors, warnings=warnings, changed=[], contrast_checks=[], added=[], removed=[])
    changed = []
    for key in sorted(base.keys() & incoming.keys()):
        old, new = base[key], incoming[key]
        if old == new:
            continue
        row = dict(token=key, old=old["$value"], new=new["$value"])
        for field in ("type", "extensions", "description"):
            if old["$" + field] != new["$" + field]:
                row["old_" + field] = old["$" + field]
                row["new_" + field] = new["$" + field]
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
        pointers = dict(re.findall(r"^(tokens|components_manifest):[ \t]*([^\n]*)", header[1], re.M))
        if "tokens" not in pointers:
            warnings.append("DESIGN.md 缺少 tokens 指针")
        for field, raw in pointers.items():
            target = "tokens.dtcg.json" if field == "tokens" else "components.manifest.json"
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


def _css_value(value):
    if isinstance(value, dict) and "unit" in value and "value" in value:
        value = f"{value['value']}{value['unit']}"
    value = str(value).strip()
    if COLOR.fullmatch(value):
        return value.lower()
    target = _alias(value)
    if target:
        return "var(--" + target.replace(".", "-") + ")"
    return re.sub(r"^var\(\s*(--[\w-]+)\s*\)$", r"var(\1)", value)


def _check_css(text, tokens, resolved, errors, warnings):
    expected = {"--" + name.replace(".", "-"): (name, _modes(info["$value"])) for name, info in tokens.items()}
    seen = {mode: set() for mode in MODES}
    stack = []
    parts = re.split(r"([{};])", re.sub(r"/\*.*?\*/", "", text, flags=re.S))
    for term, delimiter in zip(parts[::2], parts[1::2]):
        if delimiter == "{":
            mode = stack[-1] if stack else "light"
            if "forced-colors" in term:
                mode = None
            elif re.search(r'''prefers-color-scheme\s*:\s*dark\b|data-theme\s*=\s*["']?dark\b|\.dark\b''', term):
                mode = "dark"
            stack.append(mode)
            continue
        name, _, raw = term.strip().partition(":")
        name = name.strip()
        if stack and stack[-1] and name in expected:
            mode = stack[-1]
            seen[mode].add(name)
            token_name, mode_map = expected[name]
            value = mode_map.get(mode)
            scalar = isinstance(value, (str, int, float)) or (isinstance(value, dict) and "unit" in value)
            if scalar:
                actual_css = _css_value(raw)
                expected_css = _css_value(value)
                if actual_css != expected_css:
                    resolved_val = resolved.get(mode, {}).get(token_name)
                    if _alias(value) and resolved_val is not None and actual_css == _css_value(resolved_val):
                        warnings.append(f"tokens.css {name} ({mode}): 展开了别名值 {raw.strip()}（建议保留 {expected_css} 以便双向互转）")
                    else:
                        errors.append(f"tokens.css {name} ({mode}): 数值与 tokens.dtcg.json 漂移"
                                      f"（期望 {expected_css}，实际 {raw.strip()}）")
        if delimiter == "}":
            if not stack:
                errors.append("tokens.css: 多余的结束括号")
                return
            stack.pop()
    if stack:
        errors.append("tokens.css: 存在未闭合的规则")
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
    summary = dict(tokens=len(tokens), components=count, has_design_md=design.is_file(),
                   has_tokens_css=css.is_file(), has_components_manifest=manifest.is_file())
    return dict(ok=not errors and not (strict and warnings), errors=errors, warnings=warnings,
                summary=summary, contrast_checks=checks)
