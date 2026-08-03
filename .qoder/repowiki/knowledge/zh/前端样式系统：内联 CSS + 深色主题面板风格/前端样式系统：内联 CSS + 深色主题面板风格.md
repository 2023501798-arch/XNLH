---
kind: frontend_style
name: 前端样式系统：内联 CSS + 深色主题面板风格
category: frontend_style
scope:
    - '**'
source_files:
    - dca/dashboard/index.html
    - quant/quant/dashboard/templates/index.html
    - quant/quant/dashboard/templates/terminal_v2.html
    - dca/dashboard_server.py
---

该仓库的前端样式采用**纯内联 CSS + 单页 HTML** 的轻量方案，未使用任何 CSS 框架、构建工具或组件库。两个 Dashboard 模块（DCA 定投看板与 XNLH 量化终端）均遵循统一的深色交易终端视觉风格。

### 1. 使用的系统与工具
- **无 CSS 预处理器/构建器**：所有样式直接写在 `<style>` 标签中，通过 Flask 的 `send_from_directory` 静态文件服务提供。
- **图表库**：仅 DCA 看板通过 CDN 引入 Chart.js 4.4.7 用于权益曲线绘制。
- **字体**：通过 Google Fonts 加载 Inter（正文）与 JetBrains Mono（代码/数字），后者在量化终端模板中作为主字体。
- **响应式策略**：基于 CSS Grid + Flexbox 布局，配合 `@media` 断点（1024px、640px）实现桌面侧边栏 + 移动端底部导航切换。

### 2. 核心文件与位置
- `dca/dashboard/index.html` — DCA 定投看板完整页面（含内联样式与 JS 逻辑）
- `quant/quant/dashboard/templates/index.html` — XNLH 量化终端主模板
- `quant/quant/dashboard/templates/terminal_v2.html` / `terminal_v3.html` / `terminal_v4.html` — 终端迭代版本，样式逐版演进
- `dca/dashboard_server.py` — Flask 服务，暴露 `/api/*` 数据接口并静态托管 index.html

### 3. 架构与设计约定
- **CSS 变量集中定义**：每个页面在 `:root` 中声明 `--bg`、`--surface`、`--border`、`--text`、`--green`、`--red`、`--blue`、`--gold`、`--cyan` 等语义化颜色变量，形成统一设计令牌。
- **深色主题基色**：背景色集中在 `#080c14` ~ `#161b22` 区间，边框使用低透明度白色（`rgba(255,255,255,.09)`），文字以 `#e8eaf0` / `#c9d1d9` 为主，营造专业交易终端氛围。
- **卡片化布局**：大量使用 `.card`、`.metric`、`.pos-card` 等圆角容器，配合 `backdrop-filter: blur(24px)` 毛玻璃效果。
- **状态色彩语义**：`--green` 表示盈利/正常，`--red` 表示亏损/异常，`--gold` 强调关键数值，`--muted` 用于次要信息。
- **移动端适配**：1024px 以下隐藏侧边栏，改用固定底部导航栏（`.mobile-nav`），网格自动降级为单列。

### 4. 约束与规范
- **禁止外部 CSS 文件**：所有样式必须内联在 HTML 文件中，不使用独立的 `.css` 文件（仓库中未发现任何独立样式文件）。
- **禁止使用 UI 框架**：未引入 Bootstrap、Ant Design、Tailwind 等框架，所有组件均为手写 CSS。
- **字体限制**：仅允许使用 Google Fonts 提供的 Inter 与 JetBrains Mono，不得随意添加新字体。
- **颜色变量优先**：新增样式应复用 `:root` 中已定义的 CSS 变量，避免硬编码颜色值。
- **响应式断点**：新增布局需兼容 1024px 和 640px 两个断点，确保移动端可用性。
- **Chart.js 配置**：图表统一使用暗色主题配色（grid 线 `rgba(255,255,255,.06)`，刻度 `rgba(255,255,255,.3)`），保持与整体深色风格一致。