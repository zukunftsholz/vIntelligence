"""WCAG 2.2 sRGB measurements, OKLCH metrics, and CVD distinguishability advisories."""
import math
import re


HEX_RE = re.compile(r"(?<![0-9A-Fa-f])#[0-9A-Fa-f]{6}(?![0-9A-Fa-f])")

# Machado, Oliveira & Fernandes (2009) linear-sRGB CVD simulation matrices (severity=1.0; advisory only)
_CVD_MATRICES = {
    "deuteranopia": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501,  0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "protanopia": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281,  0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
}


def is_hex(value):
    return isinstance(value, str) and HEX_RE.fullmatch(value) is not None


def _cbrt(x):
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def hex_to_linear_rgb(hex_str):
    h = hex_str.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)


def linear_rgb_to_hex(lin_rgb):
    out = []
    for c in lin_rgb:
        c = max(0.0, min(1.0, float(c)))
        s = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055
        out.append(max(0, min(255, int(round(s * 255)))))
    return "#{:02X}{:02X}{:02X}".format(*out)


def rel_lum(hex_str):
    r, g, b = hex_to_linear_rgb(hex_str)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(c1, c2):
    l1, l2 = rel_lum(c1), rel_lum(c2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def srgb_to_oklab(hex_str):
    """Exact Björn Ottosson OKLab conversion from sRGB hex (Python 3.8+ stdlib only)."""
    r, g, b = hex_to_linear_rgb(hex_str)
    l_ = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_val = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return (L, a, b_val)


def srgb_to_oklch(hex_str):
    """Return (L, C, h_deg) in OKLCH space."""
    L, a, b = srgb_to_oklab(hex_str)
    C = math.hypot(a, b)
    h = math.degrees(math.atan2(b, a)) % 360.0 if C > 1e-6 else 0.0
    return (round(L, 4), round(C, 4), round(h, 2))


def oklab_distance(c1, c2):
    l1, a1, b1 = srgb_to_oklab(c1)
    l2, a2, b2 = srgb_to_oklab(c2)
    return math.sqrt((l1 - l2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


def simulate_cvd(hex_str, mode="deuteranopia"):
    """Simulate red-green color vision deficiency ('deuteranopia' or 'protanopia') in linear sRGB."""
    mat = _CVD_MATRICES.get(mode)
    if mat is None:
        raise ValueError(f"Unsupported CVD mode: {mode}")
    r, g, b = hex_to_linear_rgb(hex_str)
    sim = tuple(row[0] * r + row[1] * g + row[2] * b for row in mat)
    return linear_rgb_to_hex(sim)


def advisory_palette_checks(brand_data):
    """Non-blocking OKLCH lightness and CVD distinguishability advisories (never fail --strict)."""
    advisories = []
    assets = brand_data.get("assets", {}) if isinstance(brand_data, dict) else {}
    colors = assets.get("colors", []) if isinstance(assets, dict) else []
    if not isinstance(colors, list):
        return advisories
    chromatic = []
    for entry in colors:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("role") or "color").strip()
        hx = entry.get("hex")
        dhx = entry.get("dark_hex")
        if is_hex(hx):
            L, C, _ = srgb_to_oklch(hx)
            if C >= 0.04:
                chromatic.append((name, hx.upper()))
            if is_hex(dhx) and hx.lower() != dhx.lower():
                L_dark, _, _ = srgb_to_oklch(dhx)
                if abs(L - L_dark) < 0.03:
                    advisories.append(
                        f"OKLCH 提示：{name} 浅色 {hx.upper()} (L={L:.2f}) 与暗色 {dhx.upper()} (L={L_dark:.2f}) 感知亮度几乎相同，暗底易显灰或偏刺眼"
                    )
    seen_pairs = set()
    for i in range(len(chromatic)):
        for j in range(i + 1, len(chromatic)):
            n1, h1 = chromatic[i]
            n2, h2 = chromatic[j]
            if h1 == h2:
                continue
            if oklab_distance(h1, h2) < 0.12:
                continue
            for mode, zh in (("deuteranopia", "绿色盲"), ("protanopia", "红色盲")):
                s1, s2 = simulate_cvd(h1, mode), simulate_cvd(h2, mode)
                if oklab_distance(s1, s2) < 0.075 and contrast_ratio(s1, s2) < 1.35:
                    pair_key = (min(h1, h2), max(h1, h2))
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        advisories.append(
                            f"色觉障碍提示：{n1} ({h1}) 与 {n2} ({h2}) 在{zh}视角下趋于混淆（建议拉开明度差或配对形状/文字标签）"
                        )
                    break
    return advisories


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
