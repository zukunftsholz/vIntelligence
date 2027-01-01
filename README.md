# vIntelligence

[![CI](https://github.com/zukunftsholz/vIntelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/zukunftsholz/vIntelligence/actions/workflows/ci.yml)
![License: MIT / CC BY 4.0](https://img.shields.io/badge/license-MIT%20%2F%20CC%20BY%204.0-1D4ED8)

[中文](README.md) · [English](README.en.md) · [AI 索引 `llms.txt`](llms.txt)

面向开源社团、独立作者和公益组织的**本地优先品牌规范与设计令牌框架**（**Frontify** 规范门户与设计令牌层的轻量开源替代）。把项目原件和用途交给智能体，直接产出可打开的静态与 Web 样张，以及人类、AI Agent 与 **Figma / Stitch MCP** 都能准确复用的 `DESIGN.md`、`W3C DTCG` (`tokens.dtcg.json`)、`tokens.css` 与 `components.manifest.json`。

遵循自然设计四序位：**设计本身 → 附着内涵（可选） → Web 交互栈 → 权利规章（发布闸门）**。

> **Open-source local-first brand guidelines & design token framework** (`vintelligence/3.0`) — a lightweight alternative to Frontify with zero-dependency Python 3.8+ validation, WCAG 2.2 contrast checking, `DESIGN.md`, W3C DTCG tokens, Figma/Stitch MCP round-trip contracts, and an optional stdio MCP server.

## 适合谁、解决什么问题

- **开源项目 / 开源社团 / 非营利组织 / 一人组织**：不订阅重型品牌门户，用 Markdown、JSON 和离线单文件 HTML 管住标志、配色、字体、印刷与 Web 规范。
- **跨工具协作**：以 `tokens.dtcg.json` 为唯一数值正本，与 `tokens.css`、`DESIGN.md` 和可选 `components.manifest.json` 保持命名同构，支持 **Figma / Stitch MCP** 差量回流校验（`diff-tokens`）。
- **AI Agent 原生**：提供可移植 `SKILL.md` 与 11 个本地 stdio MCP 工具（可选），不绑定模型或云端服务。海量摄影图库外接对象存储/DAM，非技术自助套版交给 Figma/Canva。

## 现在就用

入口只有一份：[skills/vintelligence/SKILL.md](skills/vintelligence/SKILL.md)。能读 Markdown 的 Harness 就能用。支持技能发现的环境直接加载 `skills/vintelligence/`；其他环境把这份文件作为任务上下文。不需要安装、API 密钥、MCP、指定模型或常驻进程。

> 读 `skills/vintelligence/SKILL.md`。用 `项目目录` 里的原件，为 `谁、在哪使用` 制作一套候选规范，写到 `新的输出目录`。检查最容易丢失的细节，打开实物验收。

也可以只说「修一下这页纸上看不清的图例」或「审查这次迁移漏了什么，不改文件」。任务范围由人定，构图、工具、调查深度与试验由智能体定。已有项目先读项目内的 `HANDOFF.md`，不用重做问卷。

## 交付物与校验能力

- **Tier 1 静态基石**：16:9 演示样张 `deck-specimen.html` 与模拟出版 `publication-specimen.html`（CSS `@page` A4 / 3 mm 出血 / K100 纯黑）。
- **Tier 2 离线 Web 手册与三端契约**：`brand-book.html`（浅/深/`forced-colors`）、`DESIGN.md`、`tokens.dtcg.json`、`tokens.css`、`docs-theme-starter.css` 与可选 `components.manifest.json`；Web 层按需协同 **Chrome Modern Web Guidance (MWG)** 与 `taste-skill`。
- **Tier 3 动效（按需）**：显式启用 `--with-motion` 时增加 `motion-specimen.html` 与 `motion.tokens.css`（配对 `prefers-reduced-motion: reduce`）。
- **零依赖可选工具（Python 3.8+）**：`tools/validate.py`（WCAG 2.2 对比度、OKLCH/色觉障碍非阻断提示、四元许可、分阶段门禁、T0–T3 字体防洗白）、`tools/vintelligence.py`（`strip`、`reanchor`、`contract`、`diff-tokens`、`compile-tokens`、`tokens-to-figma`、`tokens-from-figma`、`reuse-toml`、`specs`、`fonts`、`compare-fonts`、`assets scan`、`snapshot`、`compare`、`build`、`mcp`），详见 [tools/README.md](tools/README.md)。

候选方案同样交付完整作品，不自动投用；权利与许可规章在 `pilot`/`active` 投用前作为发布闸门冻结。每次纠错都用同一个失败场景重试，项目内维护简短 `HANDOFF.md`；[用不同委托检验这套方法](docs/07-rehearsal.md)。

## 本地校验

```bash
python -B -X utf8 tools/vintelligence.py contract templates --strict
python -B -X utf8 tools/vintelligence.py contract examples/minimal --strict
python -B -X utf8 tools/vintelligence.py diff-tokens templates/tokens.dtcg.json examples/minimal/tokens.dtcg.json
python -B -X utf8 tools/vintelligence.py mcp --self-test
python -B -X utf8 -m unittest discover -s tests -v
```

## 项目材料放在哪里

仓库只发布框架，不附带真实项目原件或成品。项目可以放在仓库外，也可以在本地新建 `projects/`，按项目分开存放原件、决定、交接记录和候选作品。不要把整个项目目录当成交付目录。

`projects/`、`out/`、`.vintelligence/` 以及 `examples/` 中除 `examples/minimal/` 外的内容默认不纳入 Git。提交框架改动前检查暂存内容，尤其是截图、嵌入图片、校订合稿和指向本机的链接。

## 常见查阅入口

| 遇到的问题 | 参考材料 |
|---|---|
| 旧稿里视觉信息和解释混在一起 | [重锚定](skills/brand-anchor/SKILL.md) · [提炼](skills/brand-distill/SKILL.md) · [余料去向](skills/brand-triage/SKILL.md) |
| 如何从实物提炼设计规范 | [工作架构](docs/01-architecture.md) · [造型参考](docs/00-design-foundations.md) · [实际案例](docs/02-cases.md) |
| 实体、授权、印刷、产品的边界 | [组织架构](docs/04-total-architecture.md) · [媒介边界](docs/06-standards-and-media-boundary.md) · [研究底稿](research/) |
| 三重友好标准模板 | [DESIGN.md](templates/DESIGN.md) · [tokens.dtcg.json](templates/tokens.dtcg.json) · [components.manifest.json](templates/components.manifest.json) |
| 最小可运行契约示例 | [examples/minimal](examples/minimal/)（已通过 `contract --strict`） |
| 核算、契约校验、查档或维护台账 | [可选本地工具](tools/README.md)（Windows 运行 hook 需在 `PATH` 中提供 Git Bash） |
| 品牌盲区目录与分规模筛选 | [catalog/blindspots.json](catalog/blindspots.json)（共 78 问；`solo` 仅查 12 个核心项） |
| 真开源字体目录与防洗白警示表 | [catalog/open-fonts.json](catalog/open-fonts.json)（一手核验真开源字族 + 伪开源/非 DFSG 警示与核验协议） |
| 跨媒介物理规格与文档站变量表 | [catalog/media-specs.json](catalog/media-specs.json)（ISO 纸幅/装订侵占/ISSN/PWA `maskable`/开源文档站钩子） |
| 仓库开发约定、红线与四序位总览 | [AGENTS.md](AGENTS.md) |

参考中的色值、字体、页数、构图和示例政策都不是项目默认值。工具只能回答「比值是多少」，不能回答「这一页是否还像这个项目」。代码与模板采用 [MIT](LICENSE) 许可，文档与研究采用 [CC BY 4.0](LICENSE-DOCS) 许可。
