"""UTF-8 files shared by the local tools."""
import json
import math
import os
import stat
import tempfile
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
    if exclusive:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(text)
        return data
    # Follow symlinks so the link itself survives; a dangling link keeps failing as before.
    target = path.resolve(strict=True) if path.is_symlink() else path
    mode = None
    if target.exists():
        if target.is_file() and not os.access(target, os.W_OK):
            raise PermissionError(f"Permission denied: {path}")
        mode = stat.S_IMODE(target.stat().st_mode)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.name}.", suffix=".tmp", delete=False) as stream:
            tmp = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, target)
        tmp = None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return data
