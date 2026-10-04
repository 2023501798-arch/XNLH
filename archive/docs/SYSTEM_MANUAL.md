---
doc_id: RUN-001
title: XNLH 生产环境基础设施、服务运维与应急手册
type: runbook
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-20T18:30:00Z
supersedes: null
related:
  - quant/docs/STATUS.md
---

# SYSTEM_MANUAL.md — 系统运维手册

> **定位**: XNLH 生产环境基础设施、服务运维、应急排查与部署操作手册  
> **核心原则**: 文档记载架构与操作规程，瞬态资金与持仓数据通过 `healthcheck.py` 动态查询，严禁静态文档篡写账本数据。

---

## 一、服务器信息

| 项目 | 值 |
|------|-----|
| IP | 8.219.7.110 (阿里云轻量, 新加坡, 到期 2027-02-27) |
| 系统 | Ubuntu 24.04.2 LTS (2 核 / 2 GB + 2G swap) |
| 磁盘 | 40 GB |
| 用户 | admin (免密 sudo) |
| SSH | `ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110` (**永远走 2222**; 22 端口跨境不可靠; 家宽整 IP 间歇被掐时开梯子即恢复) |
| Python | 3.12.3 |
| venv | `/opt/xnlh/.venv/bin/python` |

---

## 二、服务状态

| 服务 | 状态 | 频率/端口 | 功能 | 状态与数据查验命令 |
|------|------|-----------|------|:---|
| `xnlh-real` | **active** (实盘运行) | 双轨 (2s极速风控 / UTC整点入场) | 交易撮合与风控主引擎 (Rust 单二进制 / 自适应池驱动) | `python quant/scripts/healthcheck.py --quick` |
| `xnlh-dashboard` | **active** (监控面板) | 端口 5002 | Web 作战面板 (terminal_v6 动态渲染) | 访问 `http://8.219.7.110:5002` |
| `xnlh-market-collector` | **active** (高频采集) | **5s 轮询** (20 标的, 5 档) | L2 盘口深度与成交采集 (14天 TTL 自动清理) | `python quant/scripts/sync_market_data.py --summary` |
| `oi-monitor` | 已弃用 | — | OI 监控 (已永久封存归档) | — |
| `dca` | 已停 | — | DCA 定投 (已停止) | — |

> **实时状态查验**: 当前资金净值、活跃持仓、生效标的池与 Breadth Gate 门禁状态以数据库 `trading_log.db` 与一键体检工具为单一事实源：
> ```bash
> python quant/scripts/healthcheck.py --quick
> ```
> 数据采集与保鲜已内嵌到 Rust 实盘引擎 `xnlh-real` 的整点事件驱动轨 — 每小时 XX:00:01 精准直连 HL API 拉取当前**活跃池** 5 标的闭合 1H K 线写入 `alpha_os.db`（跟随 `pool_symbols` 表），并完成面包度门禁判定与突破评估，彻底解决数据断流问题。
> Telegram 告警 (@XNLH_bot) 已配置 — 信号/开仓/平仓/异常/池装载均有自动实时推送。
> **自动轮换**: 资产池 14 天慢速轮换（数据管线 → AssetScore v2 三层打分 → 七态慢速状态机 → Top 5 生产池安全换防落库）。Rust 接管已就绪但被 T-OPS-07（七态状态机迁移与双轨对账）阻塞，生产当前仍由 Python `quant.universe.run_daily` cron 执行；在此之前不得切换生产 cron。
> **大盘门禁**: 每日 07:15 UTC 由 `/opt/xnlh/bin/xnlh-ops breadth --refresh --write` 自动拉新全宇宙行情并判定落库（2026-09-22 由 12:15 错峰至此，见 §4.4-2）。

---

## 三、文件与运行时架构

- **生产主干 (纯 Rust)**: 
  - 实盘引擎: `/opt/xnlh/bin/xnlh-real` (常驻 systemd)
  - 运维与轮换: `/opt/xnlh/bin/xnlh-ops` (cron 调度)
- **只读观察与辅助层 (Python)**:
  - Web 作战面板: `/opt/xnlh/quant/dashboard/app.py` (端口 5002)
  - 辅助验证与部署: `/opt/xnlh/quant/scripts/`
  - 数据库事实源: `/opt/xnlh/data/trading_log.db` 与 `/opt/xnlh/data/alpha_os.db`
- **历史代码归档**: 历史 Python 生产实盘入口（`quant/run_real.py`、`quant/trading/engine.py`）已于 2026-09-18 随 `PLAN-RUST-CONV-001` 全面退役并由 `archive/README.md` (ARCHIVE-001) 归档声明。

---

## 四、全链路数据流（Python 选股 → Rust 执行）

> **来源**: 2026-09-21 云端 crontab / 日志 / 数据库逐项实测核实（本节即"全链路"唯一版本，与代码冲突时以代码 + 云端实测为准）。

### 4.1 骨干链路

```
[Python 选股链 — 每周二 12:15 UTC, quant/universe/run_daily.py]
  ① hyperliquid_1h.db 增量刷新 (step1.5, fail-closed: 在市标的 ≤36h 否则中止)
  ② 滚动评估 → universe.db (rolling_eval / asset_scores / context_features)
  ③ 七态状态机 + 14D 节流轮换 (step4; 未收敛不盖章 + Telegram)
  ④ 写池: trading_log.db.pool_symbols (step4.5 单事务原子重写, 失败推 Telegram)
  ⑤ 门禁镜像: universe.db.kv + trading_log.db.shadow_state.breadth_gate_state
        │
        ▼  (引擎每整点周期重读 pool_symbols, 热切换, 无需重启)
[Rust 执行链 — 常驻 systemd xnlh-real]
  启动: 装载 pool_symbols (空池 fail-closed 拒启动) + 立即跑一轮完整周期
  每整点: 池内标的 72h 1H 线 → alpha_os.db (记录用, 信号吃内存数据)
          → 面包度门禁 → 断路器 → 逐标的入场信号 → 下单/拒单流水
  每秒: WS 毫秒级出场轨 / REST 兜底轨; 事件账本 → trading_log.db
        │
        ▼
[观测链 — xnlh-ops cron + 只读面板]
  heartbeat 每5min / doctor 每小时 / fills 13:00 / report 21:00 / signals 21:10
  preflight 00:45 & 12:45 / dashboard :5002 (只读, 60s 缓存)
```

### 4.2 交接契约（写者 → 读者）

| 成果物 | 写者 (频率) | 读者 | 契约要点 |
|---|---|---|---|
| `trading_log.db.pool_symbols` | Python `pool_bridge.sync_pool` (周二轮换周) | xnlh-real / heartbeat / dashboard | 单事务 DELETE+重插+行数校验; 改池原子可见; 引擎侧**唯一**改池入口 (人工 `xnlh-ops rotate` 除外, 见 4.4) |
| `alpha_os.db.ohlcv_1h` | 引擎 FeedSync (每小时, 5 标的) / `xnlh-ops breadth --refresh` (每日, 104 标的) / Python `data_refresh.refresh_alpha_os` (周二, 104 标的) | 面包度门禁 / 面板 / 研究 | 三写者均为 INSERT OR REPLACE **幂等**同源数据; WAL + busy_timeout; 引擎写失败不影响当小时交易 (信号判定用内存 K 线) |
| `hyperliquid_1h.db.ohlcv_1h` | Python `data_refresh.refresh_stock_perp` (周二) / `xnlh-ops rotate --full` (人工) | Python 选股 rolling_engine / 面板 / 研究 | 选股唯一数据源; 周频保鲜 + 选股前 fail-closed 新鲜度断言 |
| `universe.db` (symbols 状态 / rolling_eval / asset_scores / context_features / kv) | Python run_daily 各步 | dashboard / `xnlh-ops heartbeat` 兜底解析池 | QUARANTINE/DECAY 绝不入池 (调用方过滤); kv.last_rotation_date 仅收敛时盖章 |
| `trading_log.shadow_state.breadth_gate_state` | `xnlh-ops breadth --write` (每日) + run_daily step46 (周二镜像) | xnlh-real `gate.rs` | 同一 Python 同源算法; 判定 FAIL 时**不覆盖** (fail-closed 保留上周) |
| `signals` / `trades` / `event_log` | xnlh-real (逐笔) | `xnlh-ops signals/fills/report` / 面板 / 对账 | 只出不进: 选股链**不**消费实盘结果, 无反馈环 |

### 4.3 命名换算与时钟归属（跨所/跨系统唯一分歧点）

- HL API 名 `XYZ-SMSN`/`XYZ-SKHX` ↔ 引擎与池侧 base 名 `SAMSUNG`/`SKHYNIX`:
  Python 侧统一走 `SymbolResolver.from_hl_symbol`; Rust 侧由 `hl-client::resolve_hl_api_coin` 与 `sync_pool_symbols` 内置转换。手工写池/改表必须过这两处换算, 字符串替换会把韩股误判/饿死。
- **时钟归属看"底层证券挂牌市场"，不看名字**（原 REG-001 防雷知识，2026-09-21 并入）:
  - `SAMSUNG`(`XYZ-SMSN`) 挂钩 **LSE 上市 GDR**（1 手 ≈ 0.5 股韩股），美元报价；
    严禁拿首尔 KRW 正股价直接对比 HL 盘口。生产分类 = KR（与 KRX 交易时段一致）。
  - `KORU` 底层为 **NYSE Arca 挂牌**的韩国 3x 多头 ETF，但**生产分类判 KR**
    （`KR_STOCK_CODES`，Python/Rust 两侧一致）→ 入场窗 01–03 UTC / EOD 06:00 UTC。
    **用户裁定（2026-09-21）：非问题** —— 韩股这组标的实际跟随美股节奏，两个时段窗口开仓均可；
    维持 KR 分类不改口径（对照：`US_SESSION_OVERRIDE` 仅收录 EWY/EWJ）。
  - 会话分类唯一实现 = Rust `market_calendar.rs` / `signal-builder::classify_session`
    （对齐 Python `quant/config/market_calendar.py` 与 `trading/signal_builder.py`；
    静态表未命中时按 30 天成交量指纹兜底 —— KR 窗 0..6 UTC vs US 窗 13..20 UTC，占比 ≥0.60 判定）。
  - 精度四件套唯一来源 = 交易所 meta（`AssetMeta`）/ `universe.db symbols` 表。
    （历史映射表随文档治理删除，合约字段以代码与交易所数据为准，见 INDEX 去向下表。）
- 数据目录: 云端 `/opt/xnlh/data/` (XNLH_DATA_DIR), 本地 `data/`; Python `config/paths.py` 与 Rust `detect_data_dir()` 同源规则 (根级 data/ 优先, quant/data/ 是历史残副本)。

### 4.4 已知接缝与纪律（2026-09-21 审计）

1. **Rust 选股轮换接管**: 此前 DEC-20260919-03 的不等价问题已修复，`xnlh-ops rotate --full --write` 已就绪，但接管目前被 T-OPS-07（七态状态机迁移与双轨对账）阻塞，在此之前不得切换生产 cron；生产仍由 Python `quant.universe.run_daily` 执行。
2. **周二 12:15 双刷新 — 已解决 (2026-09-22)**: 每日 breadth cron 与周二 run_daily 曾同在 12:15 全宇宙刷新 alpha_os.db。写幂等 + 双双失败非致命 (均告警不中止), 但属计划内浪费。**已错峰: breadth 12:15 → 07:15 UTC** (用户裁定, 韩股 06:00 收盘后一小时; `deploy.py CRON_BREADTH_DAILY` 与云端 crontab 同步落地; 当日已补跑一次判定)。
3. **池热切换首次实战 = 2026-09-29** (下次轮换动作日): 检查项 — 引擎日志应出现 `Dynamic pool rotation detected` 且 FeedSync 标的随之切换; 若无该行而 pool_symbols 已变, 查 `[Engine] Pool reload failed` 留痕 (2026-09-21 新增)。
4. **池加载失败留痕**: pool_symbols 为空时引擎保留旧池继续交易 (fail-safe) 并打日志, 不再静默; 桥接侧空池会推 Telegram。
5. **deploy --full 已与决策对齐**: 云端 cron 全量 9 行纳入 `deploy.py CRON_MANAGED` 并逐字实测一致; 重建/重装不再静默改回 rotate, 亦不再丢失 signals/preflight 等行 (两条 sqlite3 备份行含 `$(date)` 转义风险, 维持人工安装, 已注记)。

---

## 五、服务管理

```bash
# 查看状态
sudo systemctl status xnlh-real xnlh-dashboard

# 启动/停止/重启
sudo systemctl start xnlh-real
sudo systemctl stop xnlh-real
sudo systemctl restart xnlh-real
sudo systemctl restart xnlh-dashboard

# 查看日志
tail -f /opt/xnlh/data/logs/trading.log
tail -f /opt/xnlh/data/logs/dashboard.log

# Telegram 告警测试
curl -s -X POST https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/sendMessage -d chat_id=$TELEGRAM_CHAT_ID -d text=test
```

---

## 六、数据库

| 数据库 | 内容 | 路径 |
|--------|------|------|
| alpha_os.db | **实盘唯一主行情库** — OHLCV 1H (HL 全宇宙 HIP-2 股票; step15 周二保鲜 + 活跃池每周期实时写; 币安遗留已于 09-14/09-15 分库迁出) | `data/alpha_os.db` |
| hyperliquid_1h.db | HL 原生 24/7 全市场权威回测源 (股票代币 + crypto/builder 永续) | `data/hyperliquid_1h.db` |
| trading_log.db | **实盘唯一运行账本** — 交易/信号/持仓/权益/池/条件单 + shadow_state KV | `data/trading_log.db` |
| universe.db | 选股事实源 — symbols / rolling_eval / asset_scores / context_features / kv / daily_reports | `universe/universe.db` |
| binance_tradifi.db | 币安历史归档 (09-14 分库迁出; **只读参考, 严禁混入生产**) | `data/binance_tradifi.db` |
| market_summary.db | 5s L2 深度 1 分钟聚合 (collector → sync_market_data.py) | `data/market_summary.db` |
| shadow_ledger.db | Shadow 账本 (离线脚本 `shadow_breakout.py` 按需生成; 未生成即未启用) | `data/shadow_ledger.db` |
| stock_perp.db | **已退役** — 币安时代选股库, 冻结于 2026-09-08; DATA 门禁已切至 `hyperliquid_1h.db` (T-29), 残留引用仅 session_detect / 面板 / 投研沙盒 | `data/stock_perp.db` |

> 另有 `signal_audit.db`（信号审计）与 `universe_hl.db`（历史遗留）为工具侧小库, 非生产账本。

数据清洗工具: `python data/data_cleaner.py status` / `check` / `clean` / `fetch SNDK`

---

## 七、策略参数 (权威源: strategy_config.py)

### 标的配置

> **2026-08-22 起标的由选股桥接驱动，不再手工配置**: 池成员为**运行账本瞬态数据**，本手册
> 禁止硬编码（见第十节"禁止入档项"）—— 单一事实源 = `trading_log.db: pool_symbols` 表，
> 实时查询 `python quant/scripts/healthcheck.py --quick` 的 POOL 段。
> 节拍: v2 Top5 各 20% 等权, 14 天自动轮换 (周二 12:15 UTC); 轮换链路 = universe.db
> `symbols` 表 PRODUCTION 状态 → pool_bridge 单事务同步至 strategy_config + trading_log.db
> `pool_symbols` 表；精度四件套 (step_size/min_qty/min_cost/tickSize) 由桥接三级回退
> 自动对齐交易所过滤器。引擎为**重启装载制**，轮换后由守卫脚本重启生效（轮换落于
> 韩股 EOD 后、美股开盘前的空仓窗）。历史池演变见 DECISIONS.md / ROADMAP.md。
>
> 历史存档: SNDK 75%/SPCX 25% 双标的时代 (2026-08-16 曾修 SPCX stepSize/minQty 0.001 误配,
> price_precision 统一 tickSize=0.01)。

### 策略参数 (v2.0, 冻结 2026-08-15)

| 参数 | 值 | 说明 |
|------|------|------|
| 因子 | `dual_mode_1h`（显示名 **`momentum_breakout`**） | 1H 开盘动量突破策略（纯突破口径）。`dual_mode_1h` 是**契约 ID**（注册名 / DB 主键 / `alpha_name`，冻结不改），面板、引擎日志、告警与参数指纹统一展示 `momentum_breakout` — 见 DEC-20260915-03 |
| hold_hours | 3 | 持仓时长 (信号持续 3 根 1H bar) |
| enable_sweep | **False** | 模态 A 插针洗盘开关，2026-09-15 退役。此前代码无条件启用、文档误称已停用；现为显式配置项并由 `param_audit` 28/28 硬校验（`ENGINE_INJECT_ALPHA_SWEEP` + `PARITY_SIGNAL_SWEEP`） |
| wick_threshold | 0.38 | 模态 A: 影线占比阈值 (随 Mode A 退役转休眠参数, 供 enable_sweep=True 回放) |
| body_threshold | 0.55 | 模态 B: 实体占比阈值 |
| timeframe | 1h | K 线频率 |
| session | 13:00-20:00 UTC | 美股开盘时段 |
| 入场窗 | 14-16 UTC | 信号触发窗口 |
| EOD | 20:00 UTC | 日内硬清仓 |
| 杠杆 | 2.0x | 全仓模式 |
| 初始资金 | 1000 USDT | Shadow 起始 |
| max_positions | 5 | 最大同时持仓 (= Top5 池容量; 2026-08-23 用户指令: 池内信号全接, 不再静默丢弃) |

### 风控参数

| 参数 | 值 | 说明 |
|------|------|------|
| fixed_sl | 3% | 硬止损 (动态 SL 优先) |
| trailing_sl | 1.5% | 移动止损 |
| take_profit | 8% | 硬止盈 (2026-09-12 调整: 15%→8%, 交易所TP单+引擎兜底, 见 DEC-20260912-02) |
| max_hold_hours | 3 | 持仓最长 3 小时 |
| max_daily_loss | 5% | 日亏限额 |
| max_position_pct | 80% | 单仓占比上限 |
| 连亏熔断 | 6 笔 | 连续亏损达限触发 kill switch, 12h 冷却自动复位 (2026-08-23 由 3 调整, 用户指令) |
| Breadth Gate | 三规则 | 市场广度门禁: B≥45% 且 7d≤-10pp 且 B≤55% → ON 拦新开仓 (2026-09-03 接线, 只拦开仓持仓照管; 详情见下) |
| Holiday Guard | 日历匹配 | 官方休市日历门禁: NYSE/NASDAQ 与 KRX 法定休市日拦截全新开仓 (2026-09-04 接线, 只拦开仓持仓照管, 零外部依赖) |

> 参数变更需同步三处: strategy_config.py → 本表 → DECISIONS.md

### Breadth Gate 运维要点 (2026-09-03 全链路上线)

- **判定节奏 (周频定案)**: 每周二 12:15 UTC run_daily step46 自动判定 (判定+恢复唯一周二窗,
  日检已否决, 见 DEC-20260903-03); 结果写 universe.db kv + 镜像 trading_log.shadow_state
  (键 `breadth_gate_state`, 常量 K_BREADTH_GATE_STATE) + Telegram 周报;
- **触发判据 (2026-09-15 修订, DEC-20260915-01)**: `B >= 45%` 且 **自 7 日内最高 B 回撤 >= 10pp**
  且 `B <= 55%`。原口径 "相对 7 天前下降 >=10pp" 在断崖行情下会整体跳过 —— 单日跌幅可超过
  45~55% 触发区宽度 (10pp) 时, "仍在高位" 与 "跌够 10pp" 两个条件在时间上永不重叠;
  恢复链不变: 触发后先跌破 30% (B_COLD) → 首次回升 → 次日恢复;
- **引擎行为**: `run_cycle` 读镜像, **ON → 判定为 `Closed` (禁止新开仓)**, 每整点在 `/opt/xnlh/data/logs/trading.log` 打 `[Gate] Breadth gate CLOSED: breadth gate ON (day: …, b_now: …, drop: …pp). Skip opening entries.`; 只拦新开仓 (持仓/止损/止盈/EOD 照常); 读状态异常 (`StateUnavailable`: key 缺失 / JSON 损坏 / DB 读失败) → fail-closed 禁止开仓 (已是 Rust 侧 `3cd5ab6` 起的行为); 判定 FAIL → 镜像不覆盖, 沿用上周状态。
  - ⚠ **排查提示**: 引擎 `println!`/`eprintln!` 走 `StandardOutput=append:/opt/xnlh/data/logs/trading.log`, **不进 journald** —— `journalctl -u xnlh-real` 只有 systemd 自身数行, 查 `[Gate]`/`[Breaker]`/`[SL-Guard]` 等引擎日志必须 `grep` 上述文件 (2026-10-02 曾据 journalctl 空结果误判"无日志输出")。
- **看状态**: 面板服务区门禁状态行 / `ssh xnlh-aliyun` 后
  `sqlite3 /opt/xnlh/data/trading_log.db "SELECT value FROM shadow_state WHERE key='breadth_gate_state'"`
  / CLI 复判 `python quant/scripts/check_breadth.py`;
- **当前生效**: **ON — 自 2026-09-10 触发起生效** (2026-09-15 11:02 UTC 写入引擎镜像)。
  2026-09-15 判定: B=32%, 7 日内高点 62%, 回撤 -29pp, 周期最低 B=31% (尚未跌破 30% → 恢复链未启动)。
  实盘停止新开仓, 持仓止损止盈照常;
- **数据依赖**: step15 周二全宇宙 alpha_os 保鲜 (分库后为纯 HL HIP-2 股票池); 若告警"门禁数据将陈旧"→ 先跑
  `python -m quant.universe.data_refresh` 再 `check_breadth.py` 复判。

### Holiday Guard 运维要点 (2026-09-04 上线)

- **职责**: 针对美股 (NYSE/NASDAQ) 与韩股 (KRX) 正股法定休市日 (如下周一 2026-09-07 美国劳动节), 拦截全新信号开仓, 规避加密股票永续在底层闭市死水期的异常插针与滑点;
- **引擎行为**: `quant/config/market_calendar.py` 静态存储休市日历, `engine.py` 在去重后执行过滤, 命中休市的标的标记为 `BLOCKED_HOLIDAY` 并跳过开仓, 存量持仓的移动止损与硬止损不受影响;
- **市场物理隔离**: 美股休市仅拦截美股标的 (如 LITE, ORCL), 韩股标的 (如 SAMSUNG, KORU) 照常交易; 反之亦然。零网络调用, 毫秒级确定性。

---

## 八、信号生成流程 (dual_mode_1h)

```
BarWatch 哨兵唤醒 (新闭合 bar RTT 级 ~100-300ms) + 10s 兜底轮询
    ↓
run_cycle 前置守卫链 (任一命中 → 跳过信号生成, 持仓管理照常):
    ① 连亏熔断挂起 (kill switch)
    ② 未注资守卫 (capital ≤ 0)
    ③ Preflight Gate (每日 13:30 UTC 体检)
    ③b Breadth Gate ON (市场高位急坠周期, 2026-09-03 接线;
       状态源: run_daily step46 周二判定 → trading_log.shadow_state, 周频唯一判定窗)
    ↓
cycle_hook: 直连 fapi.binance.com 拉取活跃池 (pool_symbols 表) 各 40 根 1H K线
    (拉取失败退回旧数据继续运行 fail-open; 连续 3 周期未满额推 Telegram 一次,
     满额自动复位 — run_real._FETCH_FAIL_ALERT_AFTER, 2026-08-29)
    ↓
从 alpha_os.db 取最近 200 根 1H K线
    ↓
调用 build_breakout_opening_signal() (物理同源)
    ↓
计算 EMA9/EMA21, 影线占比, 实体占比, 开盘区间
    ↓
判断 14-16 UTC 窗口内是否触发:
    模态 A (流动性扫荡): 影线 > 38% + 站回 EMA21
    模态 B (放量突破): 实体 > 55% + 突破开盘区间 + 顺 EMA9
    ↓
触发 → 设置方向 (LONG/SHORT) + 动态 SL (极值±0.3%)
    ↓
信号 timestamp = bar 闭合时刻 (非生成时刻, P1-FIX)
    ↓
迟到入场门: bar_age > 65min → 拒入
    ↓
日桶去重: 每日每标的仅限一笔 (反转豁免)
    ↓
Risk Controller 审批 → Order Manager → Exchange
    ↓
Telegram 推送信号/开仓/平仓通知
    ↓
20:00 UTC: EOD 硬清仓 (信号归零)
```

---

## 九、信号逻辑详解

### 模态 A: 流动性扫荡 (Liquidity Sweep)

- **条件**: 当前或前一根 K 线的下影线 (做多) / 上影线 (做空) 占比 > 38%
- **确认**: 收盘价站回 EMA21 上方 (做多) / 下方 (做空)
- **方向**: 收盘 > 开盘 = 多; 收盘 < 开盘 = 空
- **动态 SL**: 做多 = min(当前低, 前低) × 0.997; 做空 = max(当前高, 前高) × 1.003

### 模态 B: 放量突破 (Clean Breakout)

- **条件**: 收盘价突破首根 K 线的开盘区间 (Range High / Low)
- **确认**: 实体占比 > 55% + 收盘在 EMA9 方向侧
- **方向**: 突破 Range High 做多; 突破 Range Low 做空
- **动态 SL**: 做多 = 开盘价 × 0.997; 做空 = 开盘价 × 1.003

### 日桶去重

- `alpha_engine.py` 永远返回真实信号，不做去重
- `engine.py` 的日桶逻辑: 每日每标的仅限一笔新开仓
- 反转信号豁免去重 (已平旧仓, 必须开新仓)
- `last_signal_hour` 在订单 FILLED 后才保存

---

## 十、出场规则

| 出场类型 | 触发条件 | 执行方式 |
|----------|----------|----------|
| 动态 SL | 价格触及极值±0.3% | 引擎检查 (Shadow) / 交易所条件单 (Real) |
| 固定 SL | PnL < -3% | 后备兜底 (防交易所条件单失效) |
| Trailing | 从峰值回撤 1.5% | 引擎每10秒检查 (1H bar 闭合时更新 peak) |
| 超时 | 持仓 > 3h | 引擎市价平仓 |
| EOD | 20:00 UTC | 信号归零, 硬清仓 |

> Shadow 模式: peak 在 1H bar 闭合时更新 (与回测口径一致)
> Real 模式: peak 在 1H bar 闭合时更新, 交易所条件单同时挂出

---

## 十一、RegimeGate (已删除)

OI 门控随 OI 策略全面弃用，`trading/regime_gate.py` 空壳已删除 (仓库中已不存在)。

dual_mode_1h 不需要门控 — 信号本身自带时序过滤 (14-16 UTC 窗口 + 日桶去重)。市场级拦截由 Breadth Gate (第六节) 承担。

---

## 十二、部署流程

**首选: 一键脚本** (2026-08-23 起, 端口 2222):

```bash
python quant/scripts/deploy.py                # 增量: 上传→迁移→MD5→清缓存→重启
python quant/scripts/deploy.py --full --dry-run  # 清空重建预览
python quant/scripts/deploy.py --full         # 停服→备份下行账本→清空→tar整树上传→冒烟→新鲜度门槛→cron→重启
python quant/scripts/healthcheck.py           # 部署后一键体检 (15项, 含云端 MD5 一致性)
```

手动 SCP 备用 (单文件热修, 注意 -p 2222):

```bash
scp -i ~/.ssh/xnlh-new -P 2222 d:/XNLH/quant/trading/xxx.py admin@8.219.7.110:/opt/xnlh/quant/trading/
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110 "sudo systemctl restart xnlh-real"
```

> 引擎为重启装载制: strategy_config/universe 配置改动在下次重启生效 (周二 12:30 守卫自动重启, 或安全时段手动)。

---

## 十三、DCA 定投系统 (独立)

面板地址: http://43.160.193.84:5001/ (⚠ 已随腾讯机停机; DCA 未迁移, 去留待用户拍板)
代码目录: `dca/`

```bash
sudo systemctl status dca
tail -50 /opt/xnlh/dca/logs/dca.log
```

---

## 十四、数据清洗工具

```bash
# 数据状态摘要
python data/data_cleaner.py status

# 质量检查 (全部标的)
python data/data_cleaner.py check

# 清洗修复 (去重/排序/格式统一)
python data/data_cleaner.py clean

# 拉取最新数据
python data/data_cleaner.py fetch SNDK
python data/data_cleaner.py fetch SPCX

# 全流程
python data/data_cleaner.py all
```

7 项质量检查: 重复时间戳 / 时间单调性 / 缺口 >72h / 零负价格 / 价格突变 >30% / OHLC 逻辑 / 时间戳格式

---

## 十五、Telegram 告警

Bot: @XNLH_bot (量化报警)
配置: `/opt/xnlh/.env` 中 `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`

| 事件 | 格式 | 触发时机 |
|------|------|----------|
| 信号生成 | 🟢/🔴 策略信号 | 信号方向非 FLAT 时 |
| 开仓 | 🟢/🔴 实盘开仓 | 订单 FILLED 后 |
| 平仓 | 💰/💸 实盘平仓 | 含盈亏+原因 (SL/Trail/TP/Timeout/EOD/Reversal) |
| 异常 | 🚨 系统报警 | 引擎异常、熔断等 |
| 数据降级 | 🚨 K线拉取连续失败 | 连续 3 周期未满额 (fail-open 退旧数据运行中), 恢复满额自动复位 |

> 未配置 token 时 `alert.py` 静默 `return False`，不阻塞交易流程。

---

## 十六、面板 (terminal_v6) 重构

2026-08-16/17 面板 v5 → v6 全面重构，关键改进:

| 改进 | 说明 |
|------|------|
| 三区制布局 | 作战区 (Equity/Position/Risk/Signal) / 交易区 (Trades/Markets) / 系统区 (Session/System/Logs) |
| 市场面板三合一 | 原 TICKERS + MARKET RADAR + 1H PRICE TREND 合并为 MARKETS 面板 (价格+涨跌+量能+徽章+sparkline) |
| 真 Tab 切换 | 移动端不再锚点跳转，改为 Tab 显隐切换 (战况/交易/日志/系统) |
| Stats Bar 升级 | REALIZED PnL 换为 PROFIT FACTOR (总盈利/总亏损)，信息密度更高 |
| 交易表新增列 | PNL$ 绝对值 + EXIT 出场原因徽章 (SL/TP/TRL/TMO/EOD/SIG/RISK) |
| Phase Bar 合一 | 时段状态 + 倒计时 + 纽约时间合并到顶部 Phase Bar |
| 连亏进度条修复 | 原 v5 硬编码 0 永远空条，v6 按 consecutive_losses/maxCL 动态填充 |
| 空态统一 | 所有面板无数据时显示 `◌ 暂无...` 而非旧数据/假数据 |
| 服务灯真实驱动 | svc 灯全部由 systemd 状态+数据新鲜度驱动 (原硬编码 on) |
| 无障碍 | `prefers-reduced-motion` 支持; 触控目标 ≥40px; `-webkit-` 前缀兼容 |
| pos-container 2列 | 原 3 列但只有 2 标的，修正为 2 列布局 |

---

## 十七、已知限制

1. 冻结参数仅覆盖夏令时数据, 11 月冬令时切换前需用冬季数据重新评估
2. Real 阶段样本不足, 健康评分基于交易胜率而非 IC
3. 选股池 Top5 轮换已缓解单标的集中度; 残余风险 = 韩股窗 3 标的相关性
   (SAMSUNG/SKHYNIX/KORU 同向全接时单时段方向敞口最大 60% 预算, 用户知情接受)
4. 移动止损由引擎轮询检查 (5分钟延迟), 交易所 STOP_MARKET 条件单做兜底;
   SUBMITTED 确认链已闭环 (2026-08-24 P0: clientOrderId 终态复查 + 5 周期超时清理)
5. 美股节假日不过滤 (与回测口径一致)
6. 引擎遗留 P2 观察项见 docs/BUG_AUDIT_20260823.md 第三节 (preflight fail-open /
   entry_price=0 退出禁用 / peak_equity 写失败静默等, 均非资金路径主闸)

---

## 十八、2026-08-24/25 运维与架构增强记录

| 增强模块 | 关键改进 | 状态 |
|---------|---------|------|
| **P1-X 记账补丁** | 修复 `_execute_exit` 的 `entry_time` 被当前时间覆盖导致开平仓时差失真的问题，从持仓记录中恢复真实开仓时间 | ✅ 已部署生效 (`ab1e073`) |
| **日报真实指标计算** | `daily_report.py` 彻底剔除假分数与空字典占位符，新增真实盈亏比（Payoff Ratio）、利润因子、单笔最大赢/亏、出场类型分布（`trailing_sl`/`signal`/`timeout`） | ✅ 已部署生效 (`0b4bcc9`) |
| **Telegram 投递韧性** | `alert.py` 新增 HTML 标签解析失败时自动降级纯文本（Plaintext Fallback）重发机制，确保极端行情与长报文必达 | ✅ 已部署生效 (`0b4bcc9`) |
| **全系统体检门禁** | `healthcheck.py` 维持 13/13 项全绿（本地门禁、SSH、服务状态、标的池、数据源、引擎活性、代码 MD5 100% 一致） | ✅ 13/13 PASS |
| **引擎原生日报** | 维持每天 23:55 UTC 纯确定性账本战报直推 Telegram，零外部 API 依赖，零安全风险 | ✅ 纯净运行中 |
| **Top 5 换血轮换** | 基于 2026-08-25 真实基准日，新增 24H 成交额横截面分位数门禁（`min_volume_percentile=50%`，消灭僵尸标的与滑点风险），剔除 AAOI 与 KODEX200，最终确立高流动性 Top 5: **NBIS, KORU, SAMSUNG, USAR, SKHYNIX** | ✅ 已轮换生效 (2026-08-26) |
| **流动性硬门禁** | `AssetScore v2` 引入 `min_volume_percentile=50%`，一票否决低流动性僵尸盘 | ✅ 已部署生效 |
| **BarWatch 极速调度** | in-flight 流水线哨兵替代 10s 盲睡轮询，新 Bar 到达 RTT 级（~100-300ms）即刻唤醒 | ✅ 已部署生效 (`c5870d7`) |
| **面板直连 WS 跳价** | 浏览器直连 `fstream` 逐笔流，实现真·实时跳价，后台轮询加速至 2s | ✅ 已部署生效 (`9714b47`) |
| **选股内核硬门禁锁死** | 锁死 `context_reorder_range=5.0`（严格杜绝垃圾小盘股跨档逆袭），执行 `min_exp_30d>=0.0` + `min_pf_30d>=1.0` + `min_volume_percentile=50%` + `strong_pool_size=50` | ✅ 已固化部署 (`2026-08-27`) |
| **生产 5 标的池（瞬态）** | 当前池属于**运行账本数据**，本手册禁止硬编码（宪法铁律：瞬态数字入文档即腐坏）— 单一事实源 = `trading_log.db` pool_symbols 表 + `healthcheck.py --quick` POOL 段实时查询。2026-09-12 清理：旧值 SAMSUNG/DRAM/KORU/LITE/ORCL 及作废回测口径 +23.53%（2026-09-01 数字清算已废弃）不再出现 | ✅ 运行时查询 |
| **移动止损全景敏感性** | 证实 1.2%~1.5% 为绝对黄金甜点区间：不开启回撤扩大至 -11.25%，开启后回撤稳在 -1.7%~-4.7%，年化超 +200% | ✅ 固化 1.5% 生产基线 |
| **一键体检 13/13 PASS** | `code_check.py` 6/6 PASS，`healthcheck.py` 13/13 PASS（本地/云端 35 文件 MD5 100% 吻合，引擎活性 0.2min） | ✅ 13/13 PASS |

---

## 十九、云端运维陷阱与传输纪律（原 OPS-001 并入，2026-09-21）

> 来源：OPS_NOTES（OPS-001）+ 2026-09-21 部署实测。**不含运行时数字**。

### 19.1 SSH 与代理
- 主机 `admin@8.219.7.110`，端口 **2222**，密钥 `~/.ssh/xnlh-new`。
- 链路必须走本地代理（Clash/Mihomo，是本机常态路径）；**必须显式传 ProxyCommand**。
  代理端口在 **7897（Clash）/ 10808（v2rayN）** 间轮换（2026-09-22 用户裁决：两个客户端各用一口、
  一次只开一个）。**2026-09-22 起 ssh_config 不再硬编码端口** —— 两段 Host 的 ProxyCommand 均指向
  `~/.ssh/xnlh-proxy-pick.sh %h %p`：自动选口（缓存命中或仅一口在听 → 零成本直用；多口歧义 → 真读
  SSH banner 深探测辨"半死"；全无 → direct 兜底或明确报错），切换客户端无需改配置；healthcheck /
  部署脚本不受影响（另有内置双端口探测，作第二道）。手工探测：
  ```bash
  nc -z 127.0.0.1 <7897|10808>                                              # SOCKS 口是否在监听 (毫秒级)
  timeout 9 nc -X 5 -x 127.0.0.1:<PORT> 8.219.7.110 2222 < <(sleep 12) | head -c 4   # 读出 SSH- = 数据通道真通
  ```
  注意：`nc -z` 通**不代表**数据通道活着 —— 实测遇过「TCP 可连但 banner 交换卡死」的半死线路（换节点即愈）。
- **scp 必须加 `-O`**（OpenSSH 9.x 默认 SFTP，经 nc 代理链路必断，报
  `Connection closed by UNKNOWN port 65535`）。两个部署脚本已内置**代理双端口实测探测**
  （`XNLH_SSH_PROXY` 环境变量可覆盖）。
- git 推拉走 WSL（Windows 本机 git 无代理会失败）。**2026-09-22 实测修正**：仓库本地
  `.git/config` 的 `core.sshCommand` 曾是**坏配置**（引用未安装的 `connect` 命令 + 死端口 10808），
  会静默覆盖 `~/.ssh/config` 导致 push 必败（报 `exec: connect: not found`）——**已移除**；
  现在 WSL 内 `git push` 直接可用（走 `~/.ssh/config` 的 github.com 段：ssh.github.com:443 + nc 7897）。
  报错仍失败时：先查 `git config --get core.sshCommand` 是否被重新塞了坏值，再查代理端口 7897/10808。

### 19.2 WSL 桥接陷阱（`wsl bash -l -c '...'`）

| 现象 | 绕法 |
|:---|:---|
| shell 变量被吃掉（`$A` 变空） | 值写死，或拆成多条独立命令 |
| 多层嵌套引号不可靠 | 正文用 `printf > file` + `curl -d @file`；或落临时脚本执行 |
| 命令带括号报语法错误 | echo 内容去括号 |
| `$(...)` 在多层引号内不执行 | 独立命令分步取结果 |

### 19.3 传文件到云端
- **必须去 CR**：`tr -d "\r" < 本地文件 | ssh ... "cat > 远端路径"`；否则云端文件为 CRLF，
  **MD5 永远对不上**。
- 比对云端/本地时**两边都去 CR**，否则每行都"不同"、误判为巨大差异；
  推送被中断（如 429）后必须复核，不能假设成功。

### 19.4 引擎日志特性
- `xnlh-real` 的 stdout/stderr 都 append 到同一个 `trading.log`：stdout 块缓冲、stderr 无缓冲 →
  **日志顺序不可信**（eprintln 会插到 println 后面），排查时序必须考虑错位。
- 不走 journald（`journalctl -u xnlh-real` 为空），看文件；已配 logrotate（周轮转 / 留 4 份 / compress），
  **必须 `copytruncate`**（systemd append 持有句柄）；**不能写 `su admin admin`**（文件属主是 root）。

### 19.5 巡检命令（需 HL 凭证时先 `cd /opt/xnlh && set -a && . ./.env && set +a`）

| 命令 | 用途 |
|:---|:---|
| `./bin/xnlh-ops doctor` | 交叉体检（交易所实况 vs 引擎状态）；`--strict` 非零退出供监控 |
| `./bin/xnlh-ops fills --since-days 7` | 成交对账，以 `userFills` 为准标 `[已记账]/[漏记]` |
| `./bin/xnlh-ops report --push` | 交易日报 |
| `./bin/xnlh-ops cancel-all` | 列出全 DEX 挂单（`--execute` 才真撤；已自带 .env 加载）|
| `./bin/xnlh-ops reconcile` | 持仓/挂单链上对账（cloid 精确归属引擎 SL）|
| `./bin/xnlh-ops signals --days N` | 信号健康观测（口径 = `status='EXECUTED'`）|
| `./bin/xnlh-ops preflight` | 盘前自检 8 项只读（全绿压一行）|

crontab 时间表见 §二（heartbeat 5min / doctor :30 / breadth 07:15 / fills 13:00 / report 21:00 /
signals 21:10 / preflight 00:45+12:45 / 选股 周二 12:15）。

### 19.6 部署
- **Rust**：`python quant/scripts/deploy_rust_binary.py`（脏树拒绝 + 构建 + SHA256 强一致 + 自动重启 + 代理探测）。
- **Python**：`python quant/scripts/deploy.py`（增量打包 + MD5 前置校验 + `-O` + 代理探测；
  `--no-restart-real` 只同步不重启引擎）。
- 部署后必须验证：服务 active、日志无 panic/429、`xnlh-ops doctor` 0 问题、持仓与 SL 完好。

### 19.7 一条纪律：凡改 API 调用数量，必须先算 QPS

2026-09-19 事故：`get_positions` 的 DEX 数由 2 改 10，主循环 1s 一轮 → 660 次/分钟 → CloudFront 429。
后果不止日志报错：xyz 查询失败 = 引擎看不见持仓，且退避重试形成"失败→重试→更多请求"雪崩。
**编译器能挡类型错误，挡不住设计意图层面的错误。**

### 19.8 系统库升级会连锁自动重启服务（needrestart）—— 自有单元已豁免

Ubuntu 24.04 自带 needrestart，apt 钩子 `apt-pinvoke -m u` 走 Ubuntu 模式（`restart='a'`）：
**任何库升级（unattended-upgrade 每日 ~06:12 UTC）都会自动重启用到该库的服务**。
2026-09-22 06:12 `libexpat1` 升级连锁重启 xnlh-dashboard / xnlh-market-collector / ssh；
`xnlh-real` 链接 libssl/libcrypto/libc/libgcc —— 未来 openssl/glibc 安全更新存在同款暴露面。

**已豁免**：云端 `/etc/needrestart/conf.d/xnlh-exempt.conf`（仓库副本 `quant/services/xnlh-needrestart-exempt.conf`）
—— `$nrconf{override_rc}` 正则=>0，三个 xnlh 单元不再自动重启，**重启改为人工择机**
（代价：不再自动吃到库安全修复）。**回滚 = 删除该文件**。差分实测：inode 替换制造真实触发后
重放钩子 —— 两 Python 单元进候选列表但被 deferred，同轮 ssh/polkit/tuned 照常重启。

排查"服务神秘重启"先看 `/var/log/apt/history.log` 的 Start-Date 与
`systemctl show <unit> -p ExecMainStartTimestamp`，别先疑代码。

**人工补吃补丁（择机，豁免的另一半）**：
- 检测哪些自有单元在跑旧库：`needrestart -b -r l | grep xnlh`（有输出 = 需要重启才吃到补丁）。
- 重启配方——采集器/面板任意时刻可做（采集器代价 = 一个 ~90s 优雅停机缺口，丢 ≤10s 缓冲）；
  **实盘引擎只在空仓窗口做**，重启后必须 `./bin/xnlh-ops doctor` 核对 SL 重挂与账本：
  ```bash
  sudo systemctl restart xnlh-market-collector xnlh-dashboard   # 任意时刻
  sudo systemctl restart xnlh-real && ./bin/xnlh-ops doctor     # 仅空仓时
  ```
- 注：`needrestart -r l` 里带 "待重启" 标记的系统服务（dbus/getty/logind/unattended-upgrades 等）
  是**默认灰名单**，按设计永不自动重启 —— 那些标记是显示层常态，不是问题。



