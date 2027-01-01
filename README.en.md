# vIntelligence

[![CI](https://github.com/zukunftsholz/vIntelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/zukunftsholz/vIntelligence/actions/workflows/ci.yml)
![License: MIT / CC BY 4.0](https://img.shields.io/badge/license-MIT%20%2F%20CC%20BY%204.0-1D4ED8)

[中文](README.md) · [English](README.en.md) · [AI Index `llms.txt`](llms.txt)

**Open-source, local-first brand guidelines and design token framework** (`vintelligence/3.0`) for open-source communities, solo creators, and nonprofits. A lightweight alternative to Frontify's guidelines portal and design-token layer: hand your source assets and use case to an AI agent, and get offline static/web specimens plus human-, agent-, and **Figma / Stitch MCP**-friendly contracts (`DESIGN.md`, `W3C DTCG`, `tokens.css`, optional `components.manifest.json`).

Built around a four-stage sequence: **Design & Form → Attached Intent (optional) → Web Interaction Stack → Rights & Governance (release gate)**.

## Quick Start

There is one portable entry point: [skills/vintelligence/SKILL.md](skills/vintelligence/SKILL.md). Any harness that can read Markdown can use it with no install, API keys, MCP server, specific model, or daemon.

> Read `skills/vintelligence/SKILL.md`. Using the source files in `<project-dir>`, build a candidate brand specification for `<audience and medium>` and write it to `<new-output-dir>`. Inspect the details most likely to drift, and verify the rendered outputs directly.

For smaller tasks, ask directly for a single fix or a read-only migration review. Existing projects resume from `HANDOFF.md`.

## What You Get

- **Static-first proofs (Tier 1)**: `deck-specimen.html` (16:9 presentation) and `publication-specimen.html` (CSS `@page` A4, 3 mm bleed, K100 target).
- **Offline web book & contracts (Tier 2)**: self-contained `brand-book.html` (light / dark / `forced-colors`), `DESIGN.md`, `tokens.dtcg.json` (W3C DTCG + light/dark modes + Figma variable metadata), `tokens.css`, `docs-theme-starter.css`, and optional `components.manifest.json`. Supports optional **Chrome Modern Web Guidance (MWG)** and `taste-skill` pairing.
- **Optional motion (Tier 3)**: `--with-motion` adds `motion-specimen.html` and `motion.tokens.css` with `prefers-reduced-motion: reduce` static end frames.
- **Zero-dependency Python 3.8+ tooling**: optional CLI checks for WCAG 2.2 contrast (plus non-blocking OKLCH/CVD advisories), four-way licensing & `REUSE.toml` export (`reuse-toml`), verified open-source font discovery & sampled contour comparison (`fonts`, `compare-fonts`), cross-media physical spec lookup (`specs`), deterministic token-to-CSS/theme compilation (`compile-tokens`) and Figma Variables JSON bridge (`tokens-to-figma` / `tokens-from-figma`), DTCG/CSS/`DESIGN.md` contract drift, round-trip `diff-tokens`, draft isolation (`strip`), SVG & OpenType asset forensics (`assets scan`), Chromium screenshots (`snapshot`), safe kit packaging (`build`), and an 11-tool stdio MCP server.

## Run Local Checks

```sh
python -B -X utf8 tools/vintelligence.py contract templates --strict
python -B -X utf8 tools/vintelligence.py contract examples/minimal --strict
python -B -X utf8 tools/vintelligence.py diff-tokens templates/tokens.dtcg.json examples/minimal/tokens.dtcg.json
python -B -X utf8 tools/vintelligence.py mcp --self-test
python -B -X utf8 -m unittest discover -s tests -v
```

See [tools/README.md](tools/README.md) for the full CLI reference and lenient vs `--strict` validation rules. (On Windows, running `.codex/hooks.json` tests requires Git Bash ahead of `System32\bash.exe` on `PATH`.)

## Repository Map

| Need | File |
|---|---|
| Core agent workflow (`SKILL.md`) | [skills/vintelligence/SKILL.md](skills/vintelligence/SKILL.md) |
| Draft isolation, distillation & triage skills | [brand-anchor](skills/brand-anchor/SKILL.md) · [brand-distill](skills/brand-distill/SKILL.md) · [brand-triage](skills/brand-triage/SKILL.md) |
| Architecture, foundations & cases (ZH) | [01-architecture](docs/01-architecture.md) · [00-design-foundations](docs/00-design-foundations.md) · [02-cases](docs/02-cases.md) |
| Entity model, licensing & media boundaries (ZH) | [04-total-architecture](docs/04-total-architecture.md) · [06-standards-and-media-boundary](docs/06-standards-and-media-boundary.md) · [research/](research/) |
| Starter contract templates | [DESIGN.md](templates/DESIGN.md) · [tokens.dtcg.json](templates/tokens.dtcg.json) · [components.manifest.json](templates/components.manifest.json) |
| Minimal strict-passing example | [examples/minimal](examples/minimal/) |
| Cross-harness evaluation tasks (ZH) | [docs/07-rehearsal.md](docs/07-rehearsal.md) |
| Blindspot catalog & scale filtering (ZH) | [catalog/blindspots.json](catalog/blindspots.json) (78 items; `solo` checks 12 core items) |
| Verified open-source font catalog & counterfeit denylist | [catalog/open-fonts.json](catalog/open-fonts.json) (primary-source verified families, RFN status & anti-rename protocol) |
| Cross-media physical & docs-theme specs | [catalog/media-specs.json](catalog/media-specs.json) (ISO print sizes, binding gutters, ISSN/ISBN zones, PWA maskable & docs CSS hooks) |
| Repository conventions & guardrails (ZH) | [AGENTS.md](AGENTS.md) |

## Project Data & Licensing

This repository publishes only the framework. Keep real project sources, screenshots, and generated editions outside Git (`projects/`, `out/`, `.vintelligence/`, and `/examples/*` except `examples/minimal/` are gitignored). Code and templates are licensed under [MIT](LICENSE); documentation and research are licensed under [CC BY 4.0](LICENSE-DOCS).
