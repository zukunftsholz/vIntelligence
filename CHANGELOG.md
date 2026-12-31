# Changelog

All notable framework changes to **vIntelligence** are documented here.
The specification schema remains `"$spec": "vintelligence/3.0"` across `v3.x` releases.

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
