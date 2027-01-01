# 本地工具是可选的

常规制作只需 [工作说明](../skills/vintelligence/SKILL.md) 和项目材料。以下工具不写设计、不作授权决定；用 Python 3.8+ 标准库即可运行，`snapshot` 另需本机 Chromium 系浏览器（Windows / macOS / Linux 自动探测，也可用 `VINTELLIGENCE_BROWSER` 指定路径）。所有命令从仓库根目录运行，输出到新路径。

将 `projects/work/` 换成自己的本地路径。`draft.md` 是旧稿，`brand.json` 是可选索引，`edition/` 只放已审阅的交付文件。按手头已有的材料选用命令，不必逐条执行。

```sh
python -B tools/vintelligence.py guide   # 同无参数运行，打印入口说明
python -B tools/vintelligence.py strip projects/work/draft.md -o .vintelligence/work/strip
python -B tools/vintelligence.py reanchor --anchors .vintelligence/work/strip/visual-anchors.json -o .vintelligence/work/questions.md
python -B tools/validate.py projects/work/brand.json [--strict] [--release-check] [--format json]
python -B tools/vintelligence.py contract projects/work/edition [--strict]
python -B tools/vintelligence.py diff-tokens base/tokens.dtcg.json incoming/tokens.dtcg.json [--brand projects/work/brand.json]
python -B tools/vintelligence.py compile-tokens projects/work/edition/tokens.dtcg.json [-o projects/work/edition/tokens.css] [--target css|tailwind|docusaurus|vitepress]
python -B tools/vintelligence.py tokens-to-figma projects/work/edition/tokens.dtcg.json [-o .vintelligence/work/figma-vars.json]
python -B tools/vintelligence.py tokens-from-figma figma-export.json [-o .vintelligence/work/incoming.dtcg.json]
python -B tools/vintelligence.py reuse-toml projects/work/brand.json [--assets .vintelligence/work/assets.json] [-o projects/work/edition/REUSE.toml]
python -B tools/vintelligence.py specs [--category print|bindings|publishing|digital|docs] [--query <关键词>]
python -B tools/vintelligence.py fonts [--script Hans|Latn|CJK] [--role editorial-serif|cjk-kai|mono] [--pairings] [--check <字名或字体文件>] [--face-index 0]
python -B tools/vintelligence.py compare-fonts <嫌疑字.ttf> <疑似母本.ttf> [--samples 128] [--suspect-face 0] [--reference-face 0]
python -B tools/audit_open_fonts.py --offline [--online]
python -B tools/vintelligence.py snapshot projects/work/edition --viewport 1280x720 [--color-scheme dark] [--reduced-motion] [--print-pdf] -o .vintelligence/work/screens
python -B tools/vintelligence.py build projects/work/edition -o .vintelligence/work/copy
python -B tools/vintelligence.py inspect --format json
python -B -m unittest discover -s tests -v
```

- `strip` 仅处理 UTF-8 文本并保留隔离副本（支持中文色值与中文字体名及印刷/Web 常见单位）；面对 PDF、图片或原生文件时先留存原件，只把文本导出交给它。`reanchor` 生成供智能体筛选的未勾选草稿，不要直接把整张提取结果抛给人。
- `assets scan <目录> [--brand <索引>] -o <清单.json>` 统计本地图片（含 `.svg/.png/.jpg/.webp/.ico/.avif/.pdf`）与字体（`.woff2/.woff/.ttf/.otf/.ttc`）；文件名推断不能决定用途，许可字段只反映索引声明。对 `.svg` 额外检出内嵌位图 `<image>`、未转曲 `<text>`、可执行 `<script>`、外部 URL、单色标缺少 `currentColor` 及高复杂度路径；对 `.ttf/.otf/.ttc/.woff` 自动解析全平台/全语言 OpenType `name` 表（ID 0–17）、`OS/2.achVendID` 字厂码、`maxp.numGlyphs` 字形数与 `head` 创建/修改日期，检出内嵌商业字厂残留、非开源 EULA，以及未入库却含 `>= 6000` 字形且无已知开源中文母本归属的疑似深度洗白字体。
- `compile-tokens <tokens.dtcg.json> [-o <tokens.css>] [--target css|tailwind|docusaurus|vitepress]` 将唯一数值正本确定性编译为命名同构的 `tokens.css`（可选附带 Tailwind v4 `@theme`、Docusaurus Infima 或 VitePress 变量桥接，仅编译令牌值，不生成 UI 页面模板）；`tokens-to-figma` 与 `tokens-from-figma` 支持标准嵌套格式及 Figma Variables REST API 导出 JSON 与 DTCG 双向互转（省去 `-o` 时均只读输出到标准输出）。
- `reuse-toml <brand.json> [--assets <清单.json>] [--holder <版权方>] [-o <REUSE.toml>]` 将四元许可（`marks`/`content`/`fonts`/`code_tokens`）导出为 REUSE 3.3 清单，严禁受限主标套用 CC BY/CC0。
- `specs [--category print|bindings|publishing|digital|docs] [--query <词>]` 只读查询 [catalog/media-specs.json](../catalog/media-specs.json) 中的 ISO 纸幅、装订侵占、ISSN/条码留区、PWA `maskable` 与开源文档站变量钩子。
- `fonts` 与 `compare-fonts` 为只读字体工具（不读写 `--state`）：`fonts` 按 `--role`/`--script`/`--spdx`/`--variable`/`--mood`/`--pairings` 查询 [catalog/open-fonts.json](../catalog/open-fonts.json) 的 258 个一手核验真开源字族与 8 套反坍缩组合，或用 `--check <字名或字体文件>`（支持 `.ttc` `--face-index`）做 T0–T3 分级与二进制体检；`compare-fonts <嫌疑字> <疑似母本> [--samples 128]` 采用确定性分层抽样（CJK 共享字形 ≥ 20 时按 80% 汉字 + 20% 非汉字抽样，TTF 按偏移 `seek` 读 `glyf` 轮廓拓扑，OTF 读 `CFF ` CharStrings 字节长指纹，WOFF 回退 `hmtx`，均不加载整表），离线识破彻底清干净元数据的专有改名套壳。维护目录时可手动运行 `tools/audit_open_fonts.py --offline/--online`。
- [可选空索引](../templates/brand.json) 使用 `vintelligence/3.0`。`seed`/`candidate` 可留空权利规章，`assets.colors[].dark_hex` 留空或 `null` 时自动忽略。`validate.py` 联动 [真开源字体目录](../catalog/open-fonts.json) 实行 T0–T3 分级：T3（命中警示表）严禁声明为开源 SPDX；T0 若声明许可与一手上游冲突会告警；`pilot`/`active` 下目录外字体若缺 `source_url`/`source`（`[T2 未核验]`）或仅填链接却缺 `source_verified: true`/`reviewed_by`（`[T2 待复核]`，防伪造链接绕过），均发出警告。`pilot`/`active` 或显式传 `--release-check` 时，按规模核对实体和签字；`governance.assets_license` 接受单段文本并给出拆分警告，使用对象时仅强制 `marks` 非空且禁套 `CC BY/CC0`，其余三槽位缺失为警告（`--strict` 下失败）。发布检查针对索引，须与 `--contract` 分开运行。
- `triage.py gate` 另查未确认的信念与原则。`triage.py init` 只新建清单；`--force` 可跳过门禁，不能覆盖原稿或已有清单。
- `contract`（或 `validate.py --contract <交付目录>`）按[样板](../templates/)核对 `DESIGN.md` 文件指针（禁重复）与令牌引用（未声明色值为警告，避免误拦反例或旧稿说明），以及可选组件清单的布局、变体及绑定（省略 `tokens_ref`、`layout` 或填写字面量尺寸时给警告，指向错误或类型不符时报错）。`tokens.css` 按默认主题和深色声明分别比对；深色支持 `prefers-color-scheme: dark`、`[data-theme="dark"]` 或 `.dark`，同时支持 CSS `light-dark()` 与显式 `[data-theme="light"]`。别名展开且数值一致时给警告，建议保留 `var(--路径)`。交付目录内存在 HTML/CSS 样张时，额外拦截外部 `http(s)://` 网络资源加载及动效文件缺失 `prefers-reduced-motion` 的问题，并对 `publication-specimen.html`（`@page` 物理纸幅/极小字号）与 `brand-book.html`（`forced-colors`/深色模式）给出静态预检警告。缺少 CSS 或覆盖不全会产生警告，`--strict` 将警告计为失败。
- `contract` 与 `diff-tokens` 共用 DTCG 子集校验：继承类型、元数据（`$description`/`$extensions`/`$deprecated`）类型、路径冲突、别名类型与循环、模式键不对称（非对比度令牌给警告）。颜色用 6 或 8 位 hex，语义色引用别名；尺寸支持 `px`/`rem`/`em`/`pt`/`mm`，时长支持 `ms`/`s`，可写字符串或 `{value, unit}`。存在 `semantic.ink.primary` 与 `semantic.surface.canvas` 时，两种模式均须解析为不透明色且对比度 ≥ 4.5:1。`diff-tokens` 还报告类型、说明、`$deprecated` 与分组级扩展元数据的变化；`--brand` 另验索引中声明的 `contrast_pairs`。
- `snapshot` 仅截 HTML 首屏，支持 `--viewport WxH`（如 `1280x720` 或 `390x844` 窄屏），浏览器失败直接报错，不再合成预览图。`compare <A.html> <B.html> -o <对照.html>` 并排嵌入两份自包含作品并禁用脚本。
- **`build` 的输入为已审阅的交付目录**（直接调用 `build_kit.py` 同理）：仅检查七个必备文件非空并原样复制全部附件到不存在的新目录，遇隐藏文件、链接、交接或隔离件即报错。存在动效文件时须显式传 `--with-motion` 且成对出现。
- `vintelligence.py --state <path>` 按项目隔离状态（默认 `.vintelligence/state.json`），路径放在输入文件和交付目录之外。`inspect` 只读。`--format json` 遥测小于 2 KB；出现 `truncated: true` 时，到状态文件查看完整诊断与差量。`mcp` 提供 11 个 stdio 工具（含 `vintelligence_fonts`、`vintelligence_compare_fonts` 与 `vintelligence_specs`），子进程沿用同一状态路径。`vintelligence_validate`、`vintelligence_check_contract` 与 `vintelligence_diff_tokens` 直接返回完整校验结果。用 `mcp --self-test` 检查接线。
- **Windows 环境说明**：`.codex/hooks.json` 与 `tests/test_hooks.py` 通过 `bash` 调用 `tools/codex-*.sh`。在 Windows 上运行前需安装 Git for Windows 并确保 Git Bash（如 `C:\Program Files\Git\bin`）位于 `PATH` 中且优先于未配置发行版的 `System32\bash.exe`。
