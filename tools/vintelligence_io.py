"""UTF-8 files shared by the local tools."""
import json
import math
from pathlib import Path


SPEC = "vintelligence/3.0"


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"JSON 键重复: {name}")
        result[name] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"非法 JSON 数字: {value}")
    return number


def load(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream, object_pairs_hook=_unique_object, parse_constant=_finite, parse_float=_finite)


def load_brand(path):
    data = load(path)
    if not isinstance(data, dict) or data.get("$spec") != SPEC:
        raise ValueError("Expected " + SPEC)
    for key in ("meta", "assets"):
        if not isinstance(data.get(key, {}), dict):
            raise ValueError(f"brand.json: {key} 须为对象")
    colors = data.get("assets", {}).get("colors", [])
    if not isinstance(colors, list) or not all(isinstance(c, dict) for c in colors):
        raise ValueError("brand.json: assets.colors 须为对象列表")
    return data


def save(path, data, *, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with path.open("x" if exclusive else "w", encoding="utf-8") as stream:
        stream.write(text)
    return data
