# Changelog

All notable framework changes to **vIntelligence** are documented here.
The specification schema remains `"$spec": "vintelligence/3.0"` across `v3.x` releases.

## [v3.2.1] - 2027-01-02

### Fixed
- **English Negative CC Exemption in `validate.py` & `dam.py`**: expanded `_CC_EXEMPT_RE` and `reuse-toml` exemption matching to recognize `do not`, `don't`, `never`, `must not`, `forbid`, and `no CC` so restricted mark notices like `"do not apply CC BY or CC0"` are no longer falsely rejected.
- **W3C DTCG `fontFamily` Array Support** (`tools/vintelligence_contract.py`): `compile-tokens`, `contract`, `export_figma_variables`, and `import_figma_variables` now natively serialize, compare, and round-trip `fontFamily` string arrays (e.g. `["ITC Avant Garde Gothic Std", "sans-serif"]`) instead of silently omitting them.
- **Zero-Noise Figma Round-Trip Diffs** (`tools/vintelligence_contract.py`): `import_figma_variables` stops injecting default `ALL_SCOPES` `$extensions` on semantic tokens without custom Figma metadata, and `diff_tokens` treats equal `{"light": X, "dark": X}` pairs as equivalent to scalar `X`.
- **Precision Font & Candidate Architecture Gates** (`tools/validate.py`, `tools/vintelligence.py`): `[T2 待复核]` open-source provenance warnings no longer fire on honestly declared commercial `LicenseRef-*` fonts; `candidate`/`seed` drafts still allow omitted architecture fields while catching explicitly written illegal `relation`/`inherits` enum values; `fonts --check` displays both the queried alias and matched denylist group (e.g. `Calibri` → `Segoe UI` group).
- **Snapshot Guardrails & Skill Tightening** (`tools/snapshot.py`, `skills/vintelligence/SKILL.md`): `snapshot -o` rejects file-like extensions (`.png`/`.pdf`/`.jpg`/`.webp`), warns on Windows headless Chromium's `~512px` minimum layout width when `width < 512`, and updates `SKILL.md` to recommend a dry-run `--release-check` before candidate handoff and forbid unverified branch assumptions in `HANDOFF.md`.

## [v3.2.0] - 2027-01-01

### Added
- **Figma Variables JSON ↔ W3C DTCG Bridge** (`tools/vintelligence_contract.py`, `tools/vintelligence.py tokens-to-figma` / `tokens-from-figma`): bidirectional conversion supporting both nested `collections` JSON and official Figma Variables REST API (`meta.variableCollections` / `meta.variables`) exports with RGBA `0..1` floats, `VARIABLE_ALIAS`, and Light/Dark modes, feeding directly into `diff-tokens`.
- **Multi-Target Token Compiler** (`tools/vintelligence_contract.py::compile_tokens_css`, `tools/vintelligence.py compile-tokens --target css|tailwind|docusaurus|vitepress`): deterministically compiles `tokens.dtcg.json` into isomorphic `tokens.css` (with optional Tailwind v4 `@theme`, Docusaurus Infima, or VitePress variable bridges) that round-trips through `contract --strict` with zero drift.
- **Tier 1 / Tier 2 Static Specimen Pre-checks** (`tools/vintelligence_contract.py`): checks `publication-specimen.html` for CSS `@page` physical print sizes and legible minimum font size (`>= 6pt`/`8px`), and styled `brand-book.html` for `@media (forced-colors: active)` and dark-mode support.
- **SVG Logo Forensics** (`tools/dam.py`): inspects SVG brand assets for embedded raster `<image>` elements, unoutlined `<text>`, inline `<script>`/event handlers, external network URLs, missing `viewBox`/dimensions, monochrome `mark-mono` assets missing `currentColor`, and high primitive complexity (`> 120` primitives).
- **TTC Multi-Face & OTF (CFF) Font Comparison + Catalog Audit Tool** (`tools/dam.py`, `tools/audit_open_fonts.py`): supports `--face-index` / `--suspect-face` / `--reference-face` across `.ttc` font collections, seek-only OTF `CFF ` CharStrings byte-length structural comparison (`otf_cff_charstring_and_hmtx`), and an optional offline/online maintainer audit script for `catalog/open-fonts.json`.
- **REUSE 3.3 Four-Way License Exporter** (`tools/dam.py::generate_reuse_toml`, `tools/vintelligence.py reuse-toml`): exports `brand.json` four-way `governance.assets_license` and scanned asset inventories into REUSE 3.3 `REUSE.toml`, blocking CC BY/CC0 on restricted marks.
- **Cross-Media Physical Specs Catalog** (`catalog/media-specs.json`, `tools/vintelligence.py specs`, MCP `vintelligence_specs`): verified read-only lookup for ISO print formats, binding gutter encroachments, ISSN/ISBN zones, PWA `maskable` safe circle, and Docusaurus/VitePress/MkDocs/Sphinx theme variable hooks.
- **Non-Blocking OKLCH & CVD Advisories** (`tools/contrast.py`, `tools/validate.py`): pure-stdlib OKLab/OKLCH conversion and Machado (2009) linear-sRGB Deuteranopia/Protanopia simulation surfaced as non-blocking `advisories` (never failing `--strict`).
- **11-Tool MCP Server & 6-Scenario Rehearsal Suite** (`tools/vintelligence_mcp.py`, `tests/test_rehearsal_e2e.py`): exposes `vintelligence_fonts`, `vintelligence_compare_fonts`, and `vintelligence_specs` with strict schema validation, and covers all 6 handoff rehearsal scenarios from `docs/07-rehearsal.md`.
- **Automated Tag Release Workflow** (`.github/workflows/release.yml`): verifies tests and strict contracts on `v*.*.*` tags and publishes GitHub Releases from `CHANGELOG.md`.

### Fixed
- **CI Runner Stability & Node 24 Actions** (`.github/workflows/ci.yml`): pinned macOS matrix leg to `macos-15`, upgraded `actions/checkout@v7` and `actions/setup-python@v7`, added `workflow_dispatch`, `concurrency`, `timeout-minutes: 15`, and smoke checks for `audit_open_fonts.py`, `fonts`, `specs`, and `compile-tokens`.

## [v3.1.0] - 2026-12-31

### Added
- **Verified Open-Source Font Catalog** (`catalog/open-fonts.json`, `$spec: "vintelligence-open-fonts/1.0"`): 258 primary-source verified open-source font families (OFL-1.1-no-RFN / OFL-1.1-RFN / Apache-2.0 / IPA / MIT / Bitstream-Vera) across 18 typographic roles, 16 trusted foundries, 8 anti-collapse `pairing_archetypes`, a proprietary-freeware / non-DFSG denylist (including HarmonyOS Sans, MiSans, OPPO Sans, Alibaba PuHuiTi, Alimama, DingTalk, Founder Free, Ubuntu UFL-1.0, Tsanger commercial & custom-free EULA), and a T0–T3 verification protocol.
- **Read-only Font Discovery & Verification CLI** (`tools/vintelligence.py fonts`): filter verified T0 fonts by `--role`, `--script` (including `CJK`), `--spdx`, `--variable`, `--mood`, browse `--pairings`, or run `--check <font-name-or-file>` for offline T0–T3 trust classification and binary inspection (`< 2 KB` JSON telemetry).
- **Stratified-Sampling Font Geometry Comparison** (`tools/dam.py::compare_fonts`, `tools/vintelligence.py compare-fonts <suspect> <reference> [--samples 128]`): pure Python stdlib seek-only `glyf` contour topology, UPM-normalized bounding box, and `hmtx` advance-width comparison using deterministic 80% CJK / 20% non-CJK stratified sampling without loading full `glyf` tables (with `hmtx_metrics_only` fallback for WOFF/OTF).
- **OpenType Binary Forensics in DAM** (`tools/dam.py`): pure-stdlib parsing of full-platform/full-language `name` tables (ID 0–17), `OS/2.achVendID`, `maxp.numGlyphs`, and `head` creation/modification timestamps to flag leftover commercial foundry strings, proprietary EULAs, and unlisted large-CJK (`>= 6000` glyphs) or mimic-suffix candidates.
- **T0–T3 Font Trust Gates in Validator** (`tools/validate.py`): blocks denylisted proprietary/non-DFSG fonts from claiming open SPDX licenses at every lifecycle stage, allows `IPA` and `Bitstream-Vera` SPDX IDs, flags catalog RFN/license mismatches, and requires both upstream provenance (`source_url`/`source`) and manual verification (`source_verified: true` or `reviewed_by`) for unlisted fonts at `pilot`/`active` / `--release-check`.
- **Offline HTML/CSS Hygiene & CSS Light/Dark Support** (`tools/vintelligence_contract.py`, `templates/tokens.css`, `examples/minimal/tokens.css`): detects external `http(s)://` resources and missing `prefers-reduced-motion` guards in edition specimens; supports CSS `light-dark()`, `color-scheme`, and explicit `[data-theme="light"]` alongside dark themes.

### Changed & Hardened
- **CLI, Triage, Snapshot & I/O Resilience**: atomic writes in `tools/vintelligence_io.py`; symlink/path safety and malformed-input handling across `tools/triage.py`, `tools/build_kit.py`, `tools/snapshot.py`, `tools/vintelligence.py`, and `tools/vintelligence_mcp.py`; tighter clause-based CC-on-marks check and refined `UI_WORDS_EN` / CJK `strip` extraction.
- **CI Matrix & Documentation** (`.github/workflows/ci.yml`, `README.md`, `README.en.md`, `tools/README.md`, `skills/vintelligence/SKILL.md`, `llms.txt`, `docs/00–06`): added Python 3.8 Ubuntu matrix leg, strict validation of `examples/minimal`, and repo-wide `git ls-files *.json` BOM check; updated `catalog/blindspots.json` to `vintelligence-blindspots/3.0`.

## [v3.0.0] - baseline

- Initial public release of the `vintelligence/3.0` local-first brand specification framework, four-stage authoring sequence, W3C DTCG / `DESIGN.md` / Figma-Stitch round-trip contract validator, and 8-tool stdio MCP server.
