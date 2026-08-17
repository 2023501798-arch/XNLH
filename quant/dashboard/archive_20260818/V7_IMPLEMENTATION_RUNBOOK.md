# V7 实施手册 — 交接给下一个执行者 (AI 或人)

> 写于 2026-08-16, 由 GLM-5.3 编制。本手册的读者假设是**能力较弱的执行模型**:
> 请严格按步骤执行, 每步做完立即验证, 任何一步验证失败就停下排查, 不要跳步, 不要"顺手优化"。
> 所有路径以 Windows 本机 D:\XNLH 为准, 服务器为 ubuntu@43.160.193.84 (SSH key ~/.ssh/xnlh-new)。

---

## 0. 任务一句话

把 `quant/dashboard/templates/terminal_v6.html` 的**视觉层**升级为 v7 样品的皮肤
(`quant/dashboard/samples/v7_preview.html` 是视觉标准, 用浏览器打开看效果),
产出 `terminal_v7.html`, 本地验证后部署服务器。**只改视觉, 不动数据流。**

## 1. 铁律 (违反任何一条 = 立即停止)

1. **禁止修改** `quant/trading/` 目录任何文件 — 那是实盘引擎, 明天 (2026-08-17 14:00 UTC) 首次交易
2. **禁止修改** `quant/dashboard/app.py` 除第 180 行 `render_template('terminal_v6.html')` → `'terminal_v7.html'` 以外的任何内容
3. **禁止**在 terminal_v7.html 中改任何 `fetch(...)` / `DATA` 结构 / 轮询函数 / render 函数的数据逻辑 (renderEquityChart 例外, 见 Step 6)
4. **禁止**重启或触碰服务器上的 `xnlh-real` 服务
5. **禁止**直接在 terminal_v6.html 上改 — 必须 `cp` 出 terminal_v7.html 再改 (v6 是回滚保险)
6. 用户自己管 git push; commit 可以做 (格式见 Step 12), push 不做
7. 部署时间避开 14:00-17:00 UTC (入场窗口), 其余时间任意

## 2. 输入材料

| 文件 | 作用 |
|---|---|
| `quant/dashboard/templates/terminal_v6.html` | 改造基底 (当前生产模板, 1987 行) |
| `quant/dashboard/samples/v7_preview.html` | **视觉标准** — 目标长这样 (mock 数据静态样品) |
| `quant/dashboard/PANEL_V7_VISUAL_PLAN.md` | 设计值清单 (色值/字号/组件规格的理论依据) |
| `quant/dashboard/REDESIGN_PLAN_20260816.md` | v6 改版历史 (背景知识) |

## 3. 实施步骤

### Step 1 — 复制基底
```bash
cd /d/XNLH
cp quant/dashboard/templates/terminal_v6.html quant/dashboard/templates/terminal_v7.html
```

### Step 2 — 替换 :root 色值 (必做, 收益 80%)
用 Edit 工具精确替换 (先 Read 文件再 Edit, 这是工具要求)。**只动 `:root{...}` 这一个块**:

| 旧 (v6) | 新 (v7) | 用途 |
|---|---|---|
| `--black:#050608` | `--canvas:#0d1117` | 页面底 |
| `--bg1:#0a0d10` | `--surface:#161b22` | 面板 |
| `--bg2:#0e1216` | `--inset:#1c2129` | 嵌套底 |
| `--border:#1c2128` | `--border:#30363d` | 面板边框 |
| `--text:#999` | `--text:#c9d1d9` | 主文字 |
| `--text2:#666` | `--text2:#8b949e` | 次文字 |
| `--text3:#333` | `--text3:#484f58` | 弱文字 |
| `--green:#00FF41` | `--up:#26a641` | 涨/盈利 |
| `--red:#FF073A` | `--down:#f85149` | 跌/亏损 |
| `--amber:#FFB800` | `--warn:#d29922` | 警示 |
| (新增) | `--ok:#3fb950` | 状态绿 (服务灯) |
| (新增) | `--brand:#00FF41` | 品牌绿 (仅 logo/tab active) |

**改完 :root 后必须全局检查**: v6 里大量 CSS 写死了 `var(--black)`/`var(--green)` 等旧变量名。
做法: 全局搜索每一个旧变量名, 逐个改成新名 (语义对照: --black→--canvas, --bg1→--surface,
--bg2→--inset, --green→按语境分 --up(涨跌)/--ok(状态)/--brand(品牌), --red→--down, --amber→--warn)。
**--green 的分流是本步唯一需要判断的地方**: 出现在"价格涨/盈利/PnL"语境→--up; "服务灯/ACTIVE/ALL CLEAR"→--ok;
"logo/tab active"→--brand。拿不准就看 v7_preview.html 同位置用的哪个。

**验证** (本地起服务看无 styled 断裂):
```bash
# Windows Git Bash
XNLH_DATA_DIR="D:/XNLH/data" DASHBOARD_USER=dev DASHBOARD_PASS=dev /d/XNLH/.venv/Scripts/python.exe "D:/XNLH/quant/dashboard/app.py" &
# 注意: 此时 app.py 还渲染 v6, 先临时用 noauth wrapper (见 Step 9) 或直接改完 Step 8 再验
```

### Step 3 — 字号与标题 (必做)
- `.panel-title`: `font-size:11px ... font-weight:700 ... letter-spacing:2.5px` → `12px / 600 / 1.5px`
- `.stat-cell-val`: 16px → 20px (统一 metric 档)
- `.ticker` 相关若无则跳过; equity 34px 保持 (hero 档)

### Step 4 — 徽章去边框 (必做)
所有 `.exit-*` / `.pos-col-side` / `.factor-signal` / `.sig-badge` 类的 badge:
删 `border:1px solid ...`, 背景改对应语义色 12% 透明度 (如 `rgba(38,166,65,0.12)`)。
v7_preview.html 里 `.ex-TP`/`.ex-SL` 是标准写法, 照抄样式值。

### Step 5 — 动画收敛 (必做)
- 删除 `@keyframes dot-breathe` 及 logo `.dot` 的 animation (改为静态 `box-shadow:0 0 6px var(--brand)`)
- 删除 `.row-flash-up/.row-flash-down` 的 keyframes 与使用处 (renderMarkets 里 rowFlash 变量置空串即可, 不删变量)
- **保留**: `eq-glow` (eq-up/eq-down) 与 `risk-blink`

### Step 6 — 曲线平滑 + crosshair (必做, JS 唯一允许的改动)
从 v7_preview.html `<script>` 里抄两个函数: `smoothPath(pts)` (Catmull-Rom→bezier, 12 行)。
在 v7 的 `renderEquityChart()` 中把折线 path 换成 smoothPath 输出; 加 1px `<line id="crosshair">`
+ mousemove 显示 (逻辑 v7_preview.html 里有完整可抄版本)。
MARKETS 的 sparkline (`renderMarkets` 内) 同样把折线换 smoothPath。

### Step 7 — 中文字体类 (必做)
CSS 加:
```css
.cn{font-family:'PingFang SC','Microsoft YaHei','JetBrains Mono',sans-serif}
```
给 session-detail、空态文案 (emptyHTML 输出)、panel-title 的中文 sub 加 class="cn"。

### Step 8 — 切换渲染目标
`quant/dashboard/app.py` 第 180 行 (v6 注释下方):
`render_template('terminal_v6.html')` → `render_template('terminal_v7.html')`

### Step 9 — 本地验证 (必做, 全绿才许部署)
```bash
# 1. JS 语法
/d/XNLH/.venv/Scripts/python.exe -c "
import re
html=open('quant/dashboard/templates/terminal_v7.html',encoding='utf-8').read()
open('C:/Users/Man Shan Ji/AppData/Local/Temp/v7.js','w',encoding='utf-8').write(re.search(r'<script>(.*?)</script>',html,re.S).group(1))"
node --check "C:/Users/Man Shan Ji/AppData/Local/Temp/v7.js" && echo JS_OK

# 2. 免鉴权本地实例 (写 /tmp/dash_noauth.py):
#    import sys; sys.path.insert(0,'D:/XNLH/quant/dashboard')
#    import app as dash; dash.app.before_request_funcs={None:[]}
#    dash.app.run(host='127.0.0.1',port=5003,debug=False)
XNLH_DATA_DIR="D:/XNLH/data" DASHBOARD_USER=dev DASHBOARD_PASS=dev /d/XNLH/.venv/Scripts/python.exe /tmp/dash_noauth.py &

# 3. 页面与 API 冒烟
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5003/        # 要 200
curl -s "http://127.0.0.1:5003/?v=1" | grep -c "canvas\|surface"     # 要 >0 (新 CSS 已生效)
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5003/api/position_monitor  # 200

# 4. 浏览器验证 (如果有 browser 技能): 1440 视口四区可见, 375 视点 Tab 切换
#    截图若不回传, 用 DOM 断言: .tab-sec 各 data-tab isVisible()

# 5. 杀掉测试进程 (陷阱: Windows 的 ps 看不到 python!)
netstat -ano | grep :5003 | grep LISTEN     # 拿 PID
taskkill //F //PID <PID>
```

### Step 10 — 部署服务器 (必做)
```bash
# 双路径都要传! systemd 实际跑的是 /opt/xnlh/dashboard/ (陷阱 #1)
scp -i ~/.ssh/xnlh-new quant/dashboard/templates/terminal_v7.html ubuntu@43.160.193.84:/opt/xnlh/dashboard/templates/
scp -i ~/.ssh/xnlh-new quant/dashboard/templates/terminal_v7.html ubuntu@43.160.193.84:/opt/xnlh/quant/dashboard/templates/
scp -i ~/.ssh/xnlh-new quant/dashboard/app.py ubuntu@43.160.193.84:/opt/xnlh/dashboard/app.py
scp -i ~/.ssh/xnlh-new quant/dashboard/app.py ubuntu@43.160.193.84:/opt/xnlh/quant/dashboard/app.py

ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "
grep -n render_template /opt/xnlh/dashboard/app.py | head -2   # 确认指向 terminal_v7
sudo systemctl restart xnlh-dashboard
sleep 3
systemctl is-active xnlh-dashboard xnlh-real                   # 两个都要 active
U=\$(grep '^DASHBOARD_USER=' /opt/xnlh/.env | cut -d= -f2); P=\$(grep '^DASHBOARD_PASS=' /opt/xnlh/.env | cut -d= -f2)
curl -s -u \"\$U:\$P\" http://127.0.0.1:5002/ | grep -c 'data-tab'   # 要 >0
for ep in position_monitor trade_stats risk_status market_radar factors; do
  curl -s -o /dev/null -w '%{http_code} ' -u \"\$U:\$P\" http://127.0.0.1:5002/api/\$ep
done; echo"
```

### Step 11 — 验收清单 (对照 PANEL_V7_VISUAL_PLAN.md 第四节)
- [ ] 同屏高饱和色 ≤3; 文字对比度达标; 字号 ≤5 档; 动画 ≤2 处
- [ ] 手机 375 无横向滚动, Tab 切换正常
- [ ] 服务器 API 全 200, xnlh-real 未重启过
- [ ] 桌面 1440 打开肉眼对比 v7_preview.html: "是同一套皮肤"

### Step 12 — git 提交
```bash
git add quant/dashboard/templates/terminal_v7.html quant/dashboard/app.py
git commit -m "feat(panel): v7 视觉升级 — GitHub Dark 色板 + 语义色解耦 + 平滑曲线

- :root 全量换色: #0d1117/#161b22/#30363d 底座 + #26a641/#f85149 语义红绿
- 语义解耦: 品牌绿(logo) ≠ 涨跌绿 ≠ 状态绿(服务灯)
- badge 去 border, 动画收敛至 eq-glow+risk-blink, 中文退出 mono
- equity 曲线 Catmull-Rom 平滑 + crosshair
- 视觉标准: samples/v7_preview.html; 手册: V7_IMPLEMENTATION_RUNBOOK.md"
```

## 4. 回滚 (出问题时)
```bash
# 本地/服务器: app.py 改回 terminal_v6.html, 重启 xnlh-dashboard 即可。
# v6 文件从未被修改, 天然是回滚点。服务器旧版另有 .bak_20260816。
```

## 5. 陷阱清单 (前任踩过, 全是真实的)

| # | 陷阱 | 对策 |
|---|------|------|
| 1 | 服务器 systemd 跑 `/opt/xnlh/dashboard/`, 不是 `/opt/xnlh/quant/dashboard/` | 双路径都部署, 验证以 `/opt/xnlh/dashboard/` 为准 |
| 2 | Flask debug=False **缓存模板** — 改了文件不重启看不到变化 | 每次改模板后重启进程 |
| 3 | Windows `ps aux` 看不到 python 进程, kill 无效 → 端口被旧进程占用, 测试的一直是旧页面 | `netstat -ano | grep :端口 | grep LISTEN` 拿 PID, `taskkill //F //PID` |
| 4 | 浏览器缓存页面 | 验证 URL 加 `?v=N` 递增 |
| 5 | 截图 emitImage 可能不回传给模型 | 用 DOM 断言 (locator isVisible/count) 代替肉眼判断 |
| 6 | ssh 命令里嵌套引号/中文会炸 | 外层双引号, 内层 `\$` 转义, 复杂逻辑写成单行分号连接 |
| 7 | Edit 工具要求先 Read 过文件 | 每个文件动手前先 Read 对应区段 |
| 8 | sqlite3 CLI 在本机不可用 | 用 `/d/XNLH/.venv/Scripts/python.exe -c "import sqlite3; ..."` |
| 9 | Bash 的 cd 不持久且触发权限提示 | 全部用绝对路径 |

## 6. 可选项 (P0 全绿后再做, 做不完不影响交付)

- topbar 与 phase bar 合并成一行 (v7_preview 顶栏结构, 需要动 HTML 结构 + updateCountdown 输出目标, 风险中等)
- EQUITY 面板补 PEAK / FEE TODAY 两行 micro (需要后端加字段, 涉及 app.py — 若做, 只准新增字段不准改旧字段)
- stats-bar 左对齐改造 (纯 CSS)

## 7. 完成定义

用户在手机和桌面打开面板, 看到的是 v7_preview.html 的皮肤, 数据全部真实,
xnlh-real 无感, 明天 (2026-08-17 14:00 UTC) 首次交易不受任何影响。
