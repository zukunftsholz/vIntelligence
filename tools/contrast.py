"""WCAG 2.2 sRGB measurements for brand indices and token contracts."""
import re


HEX_RE = re.compile(r"(?<![0-9A-Fa-f])#[0-9A-Fa-f]{6}(?![0-9A-Fa-f])")


def is_hex(value):
    return isinstance(value, str) and HEX_RE.fullmatch(value) is not None


def rel_lum(hex_str):
    h = hex_str.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(c1, c2):
    l1, l2 = rel_lum(c1), rel_lum(c2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def contrast_matrix(d, errors=None):
    """Return valid measurements; optionally collect invalid inputs and failed pairs."""
    results = []
    assets = d.get("assets", {})
    pairs = assets.get("contrast_pairs", []) if isinstance(assets, dict) else None
    if not isinstance(pairs, list):
        if errors is not None:
            errors.append("assets.contrast_pairs 须为列表")
        return results
    for index, pair in enumerate(pairs, 1):
        label = f"contrast_pairs[{index}]"
        if not isinstance(pair, dict) or not all(is_hex(pair.get(k)) for k in ("fg", "bg")):
            if errors is not None:
                errors.append(f"{label}: fg/bg 非法 hex")
            continue
        fg, bg = pair["fg"], pair["bg"]
        minimum = pair.get("min_ratio", 4.5)
        try:
            if isinstance(minimum, bool) or not 1 <= float(minimum) <= 21:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            if errors is not None:
                errors.append(f"{label}: min_ratio 须为 1–21 的数值")
            continue
        ratio = contrast_ratio(fg, bg)
        if ratio < float(minimum):
            grade = "FAIL"
            if errors is not None:
                errors.append(f"{label} ({pair.get('context', '')}): {fg} on {bg} 实算对比度 "
                              f"{ratio:.3f}:1 < 要求 {minimum}:1")
        else:
            grade = "PASS AAA" if ratio >= 7 else "PASS AA" if ratio >= 4.5 else "PASS LARGE" if ratio >= 3 else "PASS"
        results.append((fg, bg, ratio, grade))
    return results
