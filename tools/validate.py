#!/usr/bin/env python3
"""Optional vIntelligence index & contract validator. Zero dependencies (Python 3.8+).
Usage:
  python validate.py brand.json [--strict] [--release-check] [--format json|text]
  python validate.py --contract <edition_dir> [--strict] [--format json|text]
Exit code 0 = pass, 1 = errors (warnings don't fail unless --strict)."""
import argparse
import json
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

if __package__:
    from .contrast import HEX_RE, advisory_palette_checks, contrast_matrix, contrast_ratio, is_hex, rel_lum
    from .vintelligence_contract import DTCG_TYPES, diff_tokens, validate_contract
    from .vintelligence_io import SPEC, load
else:
    from contrast import HEX_RE, advisory_palette_checks, contrast_matrix, contrast_ratio, is_hex, rel_lum
    from vintelligence_contract import DTCG_TYPES, diff_tokens, validate_contract
    from vintelligence_io import SPEC, load

TIERS = {"invariant", "strong", "flexible"}
DOMAINS = ["NAM", "LOGO", "COL", "TYP", "IMG", "ICO", "MOT", "SND", "VOI", "CMP"]
VAGUE_ZH = [
    "现代", "简洁", "直观", "专业", "年轻", "有活力", "高端", "科技感", "友好",
    "极致", "大气", "高级", "时尚", "大方", "优雅", "清新",
]
VAGUE_EN = [
    "modern", "clean", "intuitive", "professional", "sleek", "premium",
    "vibrant", "friendly", "innovative",
]
VAGUE = VAGUE_ZH + VAGUE_EN
VAGUE_SAFE_ZH = ("现代主义", "后现代", "专业术语", "高级设置", "直观对比")

UI_WORDS_ZH = ["按钮", "悬停", "断点", "内边距", "组件", "表单", "输入框", "状态色", "栅格", "弹窗", "导航栏", "px 圆角"]
UI_WORDS_EN = ["hover", "breakpoint", "padding", "margin", "component", "grid column", "z-index", "tooltip", "modal", "focus ring", "aria-", "ms ease", "easing"]
UI_WORDS = UI_WORDS_ZH + UI_WORDS_EN

_CC_PROHIBITED_RE = re.compile(
    r"(?:\bcc[\s-]?(?:by|0)\b|creative\s*commons\s*(?:attribution|zero)\b|知识共享\s*(?:署名|零))",
    re.I,
)
_CC_EXEMPT_RE = re.compile(
    r"(?:禁用|严禁|禁止|不得|不适用|排除|双标|open[\s-]?use|仅开放标|开放标|"
    r"not\s+applicable|excluded?|prohibited?|forbid(?:den)?|banned?|"
    r"do\s+not|don't|must\s+not|never|no\s+cc\b|not\s+licensed\s+under)",
    re.I,
)
_MARK_SUBJECT_RE = re.compile(
    r"(?:标识|主标|主标志|徽标|logo|商标|\b(?:trade)?marks?\b|所有资产|全部资产|all\s+assets)",
    re.I,
)

RELATIONS = {"master", "endorsed", "affiliated", "badged", "community-open", "independent", "cobrand"}
INHERITS = {"full", "core", "intent", "none"}
SPDX_FONT_OK = re.compile(r"^(OFL-1\.1(-RFN|-no-RFN)?|Apache-2\.0|MIT|CC0-1\.0|IPA|Bitstream-Vera|GPL-.*|BSD-.*|LicenseRef-[A-Za-z0-9.\-]+)$")
OPEN_FONT_SPDX_RE = re.compile(r"^(OFL-1\.1(-RFN|-no-RFN)?|Apache-2\.0|MIT|CC0-1\.0|IPA|Bitstream-Vera|GPL-.*|BSD-.*)$")
FONT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "catalog" / "open-fonts.json"
_FONT_CATALOG_CACHE = None
RULE_BUDGETS = {"solo": (15, 4), "club": (25, 6), "community": (40, 8), "org": (40, 8)}
LIFECYCLE_STATES = ("seed", "candidate", "pilot", "active", "archived")
PROFILES = ("community", "npo", "company")
MAX_RULE_CHARS = 60

errs, warns = [], []


def _norm_font(name):
    return re.sub(r"[\s_\-]+", "", str(name or "")).lower()


def _font_catalog():
    global _FONT_CATALOG_CACHE
    if _FONT_CATALOG_CACHE is not None:
        return _FONT_CATALOG_CACHE
    allowed, denied = {}, {}
    if FONT_CATALOG_PATH.is_file():
        try:
            cat = load(FONT_CATALOG_PATH)
            for item in cat.get("fonts", []):
                for key in [item.get("family", ""), *item.get("aliases", [])]:
                    nk = _norm_font(key)
                    if nk:
                        allowed[nk] = item
            for item in cat.get("denylist", []):
                for key in [item.get("family", ""), *item.get("aliases", [])]:
                    nk = _norm_font(key)
                    if nk:
                        denied[nk] = item
        except (OSError, ValueError):
            pass
    _FONT_CATALOG_CACHE = (allowed, denied)
    return _FONT_CATALOG_CACHE


def _license_conflicts_with_catalog(declared, catalog_spdx):
    if not declared or not catalog_spdx:
        return False
    d = declared.strip()
    c = catalog_spdx.strip()
    if d == c:
        return False
    # Generic OFL-1.1 is accepted for both OFL-1.1-RFN and OFL-1.1-no-RFN
    if d == "OFL-1.1" and c.startswith("OFL-1.1"):
        return False
    # Explicit no-RFN conflicts with upstream RFN (subsetting/rename legal trap)
    if d == "OFL-1.1-no-RFN" and c == "OFL-1.1-RFN":
        return True
    if d == "OFL-1.1-RFN" and c == "OFL-1.1-no-RFN":
        return False
    # Dual-licensed catalog entries (e.g. "Apache-2.0 OR GPL-3.0-or-later")
    options = [part.strip() for part in re.split(r"\s+OR\s+", c)]
    if d in options or any(d == "OFL-1.1" and opt.startswith("OFL-1.1") for opt in options):
        return False
    return True


def _match_vague(text):
    scrubbed = text
    for safe in VAGUE_SAFE_ZH:
        scrubbed = scrubbed.replace(safe, "")
    hits = []
    for w in VAGUE_ZH:
        if w in scrubbed:
            hits.append(w)
    low = scrubbed.lower()
    for w in VAGUE_EN:
        if re.search(rf"\b{re.escape(w)}\b", low):
            hits.append(w)
    return hits


def _match_ui_words(text):
    hits = []
    low = text.lower()
    for w in UI_WORDS_ZH:
        if w in low:
            hits.append(w)
    for w in UI_WORDS_EN:
        pat = rf"(?<![a-z0-9_-]){re.escape(w)}(?![a-z0-9_-])" if not w.endswith("-") else re.escape(w)
        if re.search(pat, low):
            hits.append(w)
    return hits


def _has_prohibited_cc(text, require_mark_subject=False):
    for clause in re.split(r"[;；。\n,，]+", text):
        if not _CC_PROHIBITED_RE.search(clause):
            continue
        if require_mark_subject and not _MARK_SUBJECT_RE.search(clause):
            continue
        if _CC_EXEMPT_RE.search(clause):
            continue
        return True
    return False


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _object(parent, key, error):
    value = parent.get(key, {})
    if not isinstance(value, dict):
        error(f"{key} 须为对象")
        return {}
    return value


def _records(parent, key, error):
    items = parent.get(key, [])
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        error(f"{key} 须为对象列表")
        return []
    return items


def _indexed(parent, key, error):
    indexed = {}
    for item in _records(parent, key, error):
        ident = item.get("id")
        if not _text(ident):
            error(f"{key} 缺 id")
        elif ident in indexed:
            error(f"{key} ID 重复 {ident}")
        else:
            indexed[ident] = item
    return indexed


def _refs(item, key, error):
    refs = item.get(key, [])
    if not isinstance(refs, list) or not all(_text(r) for r in refs):
        error(f"{item.get('id', '?')}: {key} 须为 ID 列表")
        return []
    return refs


def _check_architecture(arch, scale, rules, E, W):
    ents = _records(arch, "entities", E)
    if not ents and scale != "solo":
        E("architecture.entities 缺失（至少声明主品牌）")
    masters = [e for e in ents if e.get("relation") == "master"]
    if ents and len(masters) != 1:
        E(f"必须恰有 1 个 master，当前 {len(masters)}")
    eids = set()
    for e in ents:
        eid = e.get("id")
        if not _text(eid):
            E("实体缺 id")
            continue
        if eid in eids:
            E(f"实体 ID 重复 {eid}")
        eids.add(eid)
        rel, inh = e.get("relation"), e.get("inherits")
        if not _text(rel) or rel not in RELATIONS:
            E(f"{eid}: relation 非法（{rel}）")
            continue
        if not _text(inh) or inh not in INHERITS:
            E(f"{eid}: inherits 非法（{inh}）")
            continue
        for k in ("type", "naming", "approval"):
            if not _text(e.get(k)):
                E(f"{eid}: 缺 {k}")
        if rel == "master" and inh != "full":
            E(f"{eid}: master 必须 inherits=full")
        if rel == "endorsed" and inh not in ("full", "core", "none"):
            E(f"{eid}: endorsed 仅允许 full/core（视觉计划）或 none（伞状 House-of-Brands）")
        if rel == "affiliated":
            if inh != "core":
                E(f"{eid}: affiliated（官方分会）必须 inherits=core")
            if str(e.get("approval", "")).strip().lower() in ("none", "无需批准", "no"):
                E(f"{eid}: affiliated 不得免审批（防商标法裸许可，须签书面协议并留撤销权）")
        if rel == "badged" and inh != "none":
            E(f"{eid}: badged（认证/生态徽章）必须 inherits=none")
        if rel == "community-open" and inh not in ("core", "none"):
            E(f"{eid}: community-open 仅允许 core/none")
        if rel == "cobrand" and inh != "none":
            E(f"{eid}: cobrand 必须 inherits=none")
        if rel == "community-open" and not (e.get("open_asset") or e.get("marker")):
            E(f"{eid}: community-open 须声明独立社区开放标（open_asset）或划界规则（marker）")
        if rel == "independent" and inh not in ("intent", "none"):
            E(f"{eid}: independent 仅允许 intent/none")
        if rel == "cobrand" and not e.get("lockup"):
            E(f"{eid}: cobrand 须声明 lockup 并置规则")
        for mk in ([e["marker"]] if e.get("marker") else []) + _refs(e, "lockup_rules", E):
            if not _text(mk) or mk not in rules:
                E(f"{eid}: 引用不存在的规则 {mk}")

    stages = _records(arch, "lifecycle", E)
    if not stages and scale != "solo":
        W("architecture.lifecycle 缺失（须显式声明阶段与托管/视觉关系）")
    for s in stages:
        if not _text(s.get("relation")) or s.get("relation") not in RELATIONS | {"none"}:
            E(f"lifecycle {s.get('stage')}: relation 非法")
        if not _text(s.get("inherits")) or s.get("inherits") not in INHERITS | {"-"}:
            E(f"lifecycle {s.get('stage')}: inherits 非法")
    flows = _object(arch, "processes", E)
    if scale != "solo":
        for k in ("exception", "audit", "rfc", "onboarding"):
            if not flows.get(k):
                W(f"architecture.processes.{k} 缺失")


def _check_governance(g, meta, scale, lifecycle_state, E, W):
    licenses = g.get("assets_license")
    if licenses is None or licenses == "":
        W("governance.assets_license 缺失（建议按 marks/content/fonts/code_tokens 四元切割声明）")
    elif isinstance(licenses, str):
        if _has_prohibited_cc(licenses, require_mark_subject=True):
            E("governance.assets_license: 受限主标识严禁套用 CC BY / CC0（改用可撤销商标政策或 Debian 双标分轨）")
        else:
            W("governance.assets_license 为单段文本（建议拆分为 marks/content/fonts/code_tokens 四元对象）")
    elif not isinstance(licenses, dict):
        E("governance.assets_license 须为文本或包含 marks/content/fonts/code_tokens 的对象")
    else:
        marks = licenses.get("marks")
        if not _text(marks):
            E("governance.assets_license.marks 缺失（受限主标识许可必填）")
        elif _has_prohibited_cc(marks, require_mark_subject=False):
            E("governance.assets_license.marks: 受限主标识严禁套用 CC BY / CC0（改用可撤销商标政策或双标分轨）")
        for slot in ("content", "fonts", "code_tokens"):
            if not _text(licenses.get(slot)):
                W(f"governance.assets_license.{slot} 缺失（四元许可切割不完整）")
    for key in ("trademark", "accessibility_floor"):
        if not g.get(key):
            W(f"governance.{key} 缺失")
    if re.search(r"wcag\s*3\.0", str(g.get("accessibility_floor", "")), re.I):
        W("governance.accessibility_floor: WCAG 3.0 仍为 Working Draft，不得作现行法定合规基线引用")
    for es in _records(g, "external_standards", E):
        if not es.get("precedence_stack"):
            E(f"external_standards({es.get('domain')}): 缺有序 precedence_stack（多标准并行须定冲突优先级）")
        for st in _records(es, "precedence_stack", E):
            if not st.get("version"):
                W(f"external_standards({es.get('domain')}): {st.get('name')} 未锁版本号")

    signed = meta.get("signed_by")
    roles = signed if isinstance(signed, dict) else {}
    steward = _text(meta.get("steward"))
    designer = _text(roles.get("designer"))
    owner = _text(roles.get("brand_owner"))
    if scale in ("solo", "club"):
        if not (steward or designer or owner or _text(signed)):
            E("尚无签字（meta.steward 或 signed_by 任一签字人）")
    elif scale == "community" and not (steward or (designer and owner)):
        E("社区需 Steward 签字或 designer 与 brand_owner 双签")
    elif scale == "org" and lifecycle_state == "active" and not (designer and owner):
        E("org active 状态必须 designer 与 brand_owner 双签（meta.signed_by）")


def _check_basis(item, key, targets, add_err):
    ident = item.get("id", "?")
    source = item.get("source", "")
    refs = _refs(item, key, add_err)
    if not refs and not _text(source):
        add_err(f"{ident}: 缺依据，提供 source 定位或 {key} 引用")
    for ref in refs:
        if ref not in targets:
            add_err(f"{ident}: {key} 指向不存在的 ID {ref}")
    return refs


def validate_brand(d, strict=False, release_check=False):
    """Stateless validator following the 4-stage sequence:
    Stage 1 (Design & Form) -> Stage 2 (Attached Intent) -> Stage 3 (Web Stack) -> Stage 4 (Rights & Governance).
    During seed/candidate (without release_check), Stage 4 governance gaps do not fail validation."""
    local_errs = []
    local_warns = []
    E = local_errs.append
    W = local_warns.append

    if not isinstance(d, dict):
        E("根对象须为 JSON object")
        return {"ok": False, "errors": local_errs, "warnings": local_warns, "summary": {}, "contrast_matrix": []}

    if d.get("$spec") != SPEC:
        E("$spec 必须为 " + SPEC)
    meta = _object(d, "meta", E)
    scale = meta.get("org_scale", "solo")
    lifecycle_state = meta.get("lifecycle_state", "candidate")
    if not _text(scale) or scale not in RULE_BUDGETS:
        E(f"meta.org_scale 非法（{scale}）")
        scale = "solo"
    if lifecycle_state not in LIFECYCLE_STATES:
        E(f"meta.lifecycle_state 非法（{lifecycle_state}）")
        lifecycle_state = "candidate"
    profile = meta.get("profile")
    if profile is not None and (not _text(profile) or profile not in PROFILES):
        E(f"meta.profile 非法（{profile}，允许：{'|'.join(PROFILES)}）")
    max_rules, max_invariant = RULE_BUDGETS[scale]
    enforce_governance = release_check or lifecycle_state in ("pilot", "active")

    intent = _object(d, "intent", E)
    beliefs = _indexed(intent, "beliefs", E)
    principles = _indexed(d, "principles", E)
    identity = _object(d, "identity", E)

    # ---- Stage 1 (Design & Form: Identity, Assets, Foundations, Media Profiles) ----
    rules = {}
    used_principles = set()
    for dom in identity:
        if dom not in DOMAINS:
            E(f"未知要素域 {dom}")
            continue
        for r in _records(identity, dom, E):
            rid = r.get("id")
            if not _text(rid):
                E(f"{dom}: 缺规则 id")
                continue
            if rid in rules:
                E(f"规则 ID 重复 {rid}")
            rules[rid] = r
            if not rid.startswith(dom + "-"):
                E(f"{rid}: ID 前缀应为 {dom}-")
            if not _text(r.get("tier")) or r.get("tier") not in TIERS:
                E(f"{rid}: tier 非法")
            if not _text(r.get("rule")):
                E(f"{rid}: rule 为空")
                continue
            if not _text(r.get("test")):
                E(f"{rid}: 缺 test")
            if len(r["rule"]) > MAX_RULE_CHARS:
                W(f"{rid}: rule 超过 {MAX_RULE_CHARS} 字")
            used_principles.update(_check_basis(r, "why", principles, E))
            for v in _match_vague(r["rule"]):
                E(f"{rid}: rule 含模糊词「{v}」（量化进 test 或删除）")
            if dom != "LOGO":
                for u in _match_ui_words(r["rule"]):
                    E(f"{rid}: rule 含 UI 词「{u}」（须剥离至序位 3 Web 交互层）")
                for u in _match_ui_words(str(r.get("test", ""))):
                    W(f"{rid}: test 含 UI 词「{u}」")
            if re.search(r"(应当|尽量|力求|务必|切记)", r["rule"]):
                W(f"{rid}: 请用祈使句，避免「应当/尽量/务必」")
    for p in principles:
        if p not in used_principles:
            W(f"原则 {p} 未被任何规则引用")

    n_inv = sum(1 for r in rules.values() if r.get("tier") == "invariant")
    if len(rules) > max_rules:
        E(f"规则总数 {len(rules)} > {max_rules}")
    if n_inv > max_invariant:
        E(f"invariant {n_inv} > {max_invariant}")
    if n_inv == 0:
        E("至少需要 1 条 invariant（识别性最小集合）")
    for must in ("LOGO", "COL", "TYP", "VOI"):
        if not identity.get(must):
            E(f"要素域 {must} 为空（必答域）")

    mots = [r for rid, r in rules.items() if rid.startswith("MOT-")]
    if mots:
        mot_text = " ".join(f"{m.get('rule', '')} {m.get('test', '')}" for m in mots).lower()
        if not re.search(r"(静态|静止|减弱动效|reduced-motion|static|关闭动效)", mot_text):
            E("MOT 定义了动效规则但缺静态/减弱动效替代（WCAG 2.2 SC 2.3.3 门禁）")

    for x in _records(d, "expression", E):
        for u in _refs(x, "uses", E):
            if u not in rules:
                E(f"expression {x.get('id')}: 引用不存在的规则 {u}")

    assets = _object(d, "assets", E)
    declared_hex = set()
    for c in _records(assets, "colors", E):
        for hk in ("hex", "dark_hex"):
            hv = c.get(hk)
            if hv is not None and hv != "":
                if not is_hex(hv):
                    E(f"颜色 {c.get('name')}.{hk}: hex 非法（{hv}）")
                else:
                    declared_hex.add(hv.lower())
        pr = c.get("print_ref")
        if isinstance(pr, dict) and pr.get("cmyk") and not _text(pr.get("icc_profile")):
            E(f"颜色 {c.get('name')}: 禁止裸 CMYK（{pr['cmyk']}），须绑定 icc_profile（如 FOGRA51/CGATS21_CRPC6）")
        if isinstance(pr, dict) and re.search(r"pantone", json.dumps(pr, ensure_ascii=False), re.I) and not pr.get("lab"):
            W(f"颜色 {c.get('name')}: 依赖 Pantone 且缺设备无关 Lab 锚点（注意 Adobe 2022 后 Pantone 付费墙）")

    if not assets.get("contrast_pairs"):
        W("assets.contrast_pairs 缺失（建议至少验证主色在浅/深底的 WCAG 2.2 对比度）")
    matrix = list(contrast_matrix(d, local_errs))

    allowed_fonts, denied_fonts = _font_catalog()
    for t in _records(assets, "typefaces", E):
        tname = t.get("name", "")
        lic = t.get("license", "")
        if not _text(lic) and enforce_governance:
            E(f"字体 {tname}: 缺许可证")
        elif lic and (not _text(lic) or not SPDX_FONT_OK.fullmatch(lic)):
            (E if enforce_governance else W)(f"字体 {tname}: 许可「{lic}」非标准 SPDX ID（如 OFL-1.1 / OFL-1.1-RFN / OFL-1.1-no-RFN / Apache-2.0 / IPA）")
        if t.get("embeddable") is False:
            E(f"字体 {tname}: 禁止嵌入 PDF/EPUB（违反出版准入闸门）")
        nt = _norm_font(tname)
        if nt in denied_fonts:
            d_entry = denied_fonts[nt]
            if _text(lic) and OPEN_FONT_SPDX_RE.fullmatch(lic.strip()):
                E(f"字体 {tname}: 命中非开源/非 DFSG 警示表（实为 {d_entry.get('actual_license')}），严禁声明为开源许可「{lic}」（{d_entry.get('reason')}）")
            else:
                W(f"字体 {tname}: 命中非开源/非 DFSG 警示表（{d_entry.get('actual_license')}；{d_entry.get('reason')}）")
        elif nt in allowed_fonts:
            a_entry = allowed_fonts[nt]
            if _text(lic) and SPDX_FONT_OK.fullmatch(lic.strip()) and _license_conflicts_with_catalog(lic, a_entry.get("spdx", "")):
                W(f"字体 {tname}: 声明许可「{lic}」与一手核验目录「{a_entry.get('spdx')}」不符（核对上游 {a_entry.get('upstream_url', '')}）")
        elif nt and enforce_governance:
            is_proprietary_ref = _text(lic) and lic.strip().startswith("LicenseRef-")
            if not is_proprietary_ref:
                has_source = any(_text(t.get(k)) for k in ("source_url", "upstream_url", "source", "provenance"))
                verified = bool(t.get("source_verified") is True or t.get("human_reviewed") is True or _text(t.get("reviewed_by")))
                if not has_source:
                    W(f"字体 {tname}: [T2 未核验] 未收录于 catalog/open-fonts.json 且缺上游出处（source_url/source），发布前须核验一手源码与二进制 name 表以防专有字体改名套壳")
                elif not verified:
                    W(f"字体 {tname}: [T2 待复核] 目录外字体已填出处但缺人工源码核验签章（source_verified: true 或 reviewed_by），防止伪造 source_url 绕过改名套壳审查")

    for lg in _records(assets, "logos", E):
        lg_id = lg.get("id") or lg.get("name") or lg.get("file") or "?"
        if lg.get("status") == "pending_asset":
            if enforce_governance:
                E(f"标识 {lg_id}: 仍处于 pending_asset 待补齐状态（发布前须替换为实产资产）")
            else:
                W(f"标识 {lg_id}: 处于 pending_asset 待补齐状态（已保留槽位与提示词规格）")
        origin = str(lg.get("origin", "")).lower()
        ext = Path(str(lg.get("file", ""))).suffix.lower()
        is_dit_or_raster = origin in ("dit", "ai_raster", "ai-raster", "text_to_image") or (
            lg.get("ai_generated") is True and ext != ".svg"
        )
        is_ai_svg = (ext == ".svg" and lg.get("ai_generated") is True) or origin in (
            "ai_svg", "ai-svg", "ai_vector", "ai-vector"
        )
        human_confirmed = bool(lg.get("human_reviewed") is True or _text(lg.get("reviewed_by")))
        if is_dit_or_raster:
            if enforce_governance:
                E(f"标识 {lg_id}: DiT 等文生图位图产物（{lg.get('file') or '未命名'}）不得充当正式商标")
            else:
                W(f"标识 {lg_id}: DiT/文生图探索草图（仅限 seed/candidate 阶段，不可直接作正式商标）")
        elif is_ai_svg and not human_confirmed:
            if enforce_governance:
                E(f"标识 {lg_id}: 未经人类目测确认的 AI 生成矢量图不得充当正式商标（须标注 human_reviewed: true 或 reviewed_by）")
            else:
                W(f"标识 {lg_id}: AI 生成矢量图尚待人类目测确认（确认后可标注 human_reviewed: true）")

    pending_assets = _object(d, "provenance", E).get("pending_assets", [])
    if not isinstance(pending_assets, list):
        E("provenance.pending_assets 须为列表")
        pending_assets = []
    if pending_assets:
        if enforce_governance:
            E(f"provenance.pending_assets 仍有 {len(pending_assets)} 项未补齐资产（发布前须闭环）")
        else:
            W(f"provenance.pending_assets 含 {len(pending_assets)} 项待补齐资产槽位（无生图接口降级产物）")

    profiles = _records(d, "media_profiles", E)
    for mp in profiles:
        mpid = mp.get("id", "?")
        for rid in _refs(mp, "compiles_from", E):
            if rid not in rules:
                E(f"media_profiles {mpid}: 引用不存在的规则 {rid}")
        blob = json.dumps(mp, ensure_ascii=False)
        for hx in HEX_RE.findall(blob):
            if hx.lower() not in declared_hex:
                E(f"media_profiles {mpid}: 含未在 assets.colors 声明的色值 {hx}（媒介档案不得新增品牌色）")

    fnd = _object(d, "foundations", E)
    if fnd:
        froles = _object(_object(fnd, "color", E), "roles", E)
        for rname, rhx in froles.items():
            if rhx:
                if not is_hex(rhx):
                    E(f"foundations.color.roles.{rname}: 非法 hex（{rhx}）")
                elif rhx.lower() not in declared_hex:
                    E(f"foundations.color.roles.{rname}: 色值 {rhx} 未在 assets.colors 声明")
        fscale = _object(_object(fnd, "typography", E), "scale", E)
        order = ["hero", "h1", "h2", "lead", "body", "caption"]
        prev_px, prev_k = None, None
        for ok_k in order:
            if ok_k in fscale and isinstance(_object(fscale, ok_k, E).get("px"), (int, float)):
                cur = fscale[ok_k]["px"]
                if prev_px is not None and cur > prev_px:
                    E(f"foundations.typography.scale: {ok_k}({cur}px) 大于上一级 {prev_k}({prev_px}px)，字阶须单调递减")
                prev_px, prev_k = cur, ok_k
        pg = _object(_object(fnd, "grid_and_space", E), "print_grid", E)
        if pg:
            if isinstance(pg.get("bleed_mm"), (int, float)) and pg["bleed_mm"] < 2:
                E(f"foundations.grid_and_space.print_grid.bleed_mm ({pg['bleed_mm']}) < 2mm（低于印前出血底线）")
            margins = _object(pg, "margins_mm", E)
            for side in ("top", "bottom", "inside", "outside"):
                mv = margins.get(side)
                if isinstance(mv, (int, float)) and mv <= 0:
                    E(f"foundations.grid_and_space.print_grid.margins_mm.{side} 必须 > 0")

    # ---- Stage 2 (Optional Attached Intent & Principles) ----
    if _text(intent.get("purpose")) and len(intent["purpose"]) > 60:
        W("intent.purpose 过长（建议 ≤ 40 字）")

    for i, b in beliefs.items():
        if not _text(b.get("statement")):
            E(f"{i}: statement 为空")
        if not _text(b.get("over")) or not re.search(r"(而非|宁可|胜过|over|rather than)", b["over"]):
            E(f"{i}: 缺取舍句（over 须含「而非/宁可/胜过/over/rather than」）")
        if b.get("status") == "inferred":
            W(f"{i}: 信念为 inferred，需人确认")
    for p in _records(intent, "personality", E):
        if not (isinstance(p.get("position"), int) and 1 <= p["position"] <= 5):
            E(f"personality {p.get('axis')} position 须为 1–5")
    if intent.get("differentiator") and not _object(intent, "differentiator", E).get("test"):
        W("differentiator.test 缺失：异于同类的一条可测试差异")

    used_beliefs = set()
    for i, p in principles.items():
        for k in ("statement", "so_that", "not_that"):
            if not _text(p.get(k)):
                E(f"{i}: 缺 {k}")
        used_beliefs.update(_check_basis(p, "because", beliefs, E))
    for b in beliefs:
        if b not in used_beliefs:
            W(f"信念 {b} 未被任何原则引用（孤儿信念）")

    # ---- Stage 3 (Optional Web Interaction Stack) ----
    web = _object(d, "web_interaction", E)
    if web:
        baseline = web.get("platform_baseline", "")
        if baseline and baseline not in ("widely-available", "newly-available", "progressive"):
            W(f"web_interaction.platform_baseline 建议为 widely-available / newly-available / progressive（当前：{baseline}）")
        if web.get("motion_profile") and not _text(web.get("reduced_motion_fallback")):
            E("web_interaction 声明了 motion_profile 但缺 reduced_motion_fallback（须提供静态终帧）")

    # ---- Stage 4 (Rights & Governance) ----
    arch = _object(d, "architecture", E)
    if enforce_governance:
        _check_architecture(arch, scale, rules, E, W)
        _check_governance(_object(d, "governance", E), meta, scale, lifecycle_state, E, W)
    elif isinstance(arch.get("entities"), list):
        # Even in seed/candidate drafts, reject explicitly supplied illegal enum values (while allowing omitted fields).
        for e in arch["entities"]:
            if not isinstance(e, dict):
                continue
            eid = e.get("id") or "?"
            if _text(e.get("relation")) and e["relation"] not in RELATIONS:
                E(f"{eid}: relation 非法（{e['relation']}）")
            if _text(e.get("inherits")) and e["inherits"] not in INHERITS:
                E(f"{eid}: inherits 非法（{e['inherits']}，允许：full/core/intent/none）")

    advisories = advisory_palette_checks(d)
    ok = not local_errs and not (strict and local_warns)
    return {
        "ok": ok,
        "errors": local_errs,
        "warnings": local_warns,
        "advisories": advisories,
        "contrast_matrix": matrix,
        "summary": {
            "rules": len(rules),
            "invariants": n_inv,
            "beliefs": len(beliefs),
            "principles": len(principles),
            "entities": len(arch["entities"]) if isinstance(arch.get("entities"), list) else 0,
            "media_profiles": len(profiles),
            "has_foundations": bool(fnd),
            "org_scale": scale,
            "lifecycle_state": lifecycle_state,
            "governance_enforced": enforce_governance,
        },
    }


def validate_file(path, strict=False, release_check=False):
    try:
        data = load(path)
    except (ValueError, OSError, RecursionError) as exc:
        return dict(ok=False, errors=[f"FATAL cannot parse JSON: {exc}"], warnings=[], advisories=[], summary={}, contrast_matrix=[])
    return validate_brand(data, strict=strict, release_check=release_check)


def main(path, strict=False, release_check=False, fmt="text", contract=False):
    errs.clear()
    warns.clear()
    if contract:
        res = validate_contract(path, strict=strict)
    else:
        res = validate_file(path, strict=strict, release_check=release_check)

    errs.extend(res["errors"])
    warns.extend(res["warnings"])

    if fmt == "json":
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    s = res["summary"]
    if contract:
        print(f"契约检查 · 令牌 {s.get('tokens', 0)} 条 · 组件蓝图 {s.get('components', 0)} 个")
    else:
        f_flag = "已含设计基础" if s.get("has_foundations") else "缺 foundations"
        g_flag = "已启发布门禁" if s.get("governance_enforced") else "候选期(仅验设计)"
        print(
            f"规则 {s.get('rules', 0)} 条（invariant {s.get('invariants', 0)}）· "
            f"信念 {s.get('beliefs', 0)} · 原则 {s.get('principles', 0)} · "
            f"实体 {s.get('entities', 0)} · 媒介档案 {s.get('media_profiles', 0)} · {f_flag} · {g_flag}"
        )
    for m in res["errors"]:
        print("ERROR  ", m)
    for m in res["warnings"]:
        print("WARN   ", m)
    for m in res.get("advisories", []):
        print("NOTE   ", m)
    print("PASS" if res["ok"] else "FAIL")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", help="brand.json or contract directory")
    parser.add_argument("--strict", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--release-check", action="store_true")
    mode.add_argument("--contract", action="store_true")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args()
    sys.exit(main(args.path, strict=args.strict, release_check=args.release_check,
                  fmt=args.format, contract=args.contract))
