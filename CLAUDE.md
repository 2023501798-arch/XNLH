---
doc_id: CON-001
title: XNLH 平台全局宪法与架构总则
type: constitution
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-29T02:50:00Z
supersedes: null
related:
  - AGENTS.md
  - quant/docs/SYSTEM_MANUAL.md
  - quant/docs/STATUS.md
---

# XNLH — 模块化多资产量化交易与投研平台

> **现行生产基线**: 纯 Rust 生产双引擎 (`xnlh-real` + `xnlh-ops`) 负责云端实盘撮合与定时运维；Python 负责离线因子投研沙盒、只读监控大屏与周二选股打分；Go (`xnlh-ctl`) 负责机动运维、代码部署与应急管控。

---

## 一、三线架构与分工

| 层次 | 核心载体 | 进程/调度 | 职责边界 |
|---|---|---|---|
| **Rust 生产核心** | `quant-rs/` (`xnlh-real`, `xnlh-ops`) | `xnlh-real.service` (常驻)<br/>`xnlh-ops` (cron 调度) | **实盘撮合与交易风控**：每小时整点拉 K 线、Dual-Mode 1H 突破下单、保本损挂单、超时平仓；每日 07:15 面包度计算、每 5min 心跳、链上逐笔对账。 |
| **Python 分析与看盘** | `quant/` (`dashboard/`, `universe/`, `research/`) | `xnlh-dashboard.service` (端口 5002)<br/>`run_daily.py` (周二 12:15 cron) | **数据展示与选股打分**：Web 作战大屏纯只读渲染；每周二 12:15 UTC 跑全市场数据保鲜与 AssetScore v2 打分，按 14 天周期写入新标的池。 |
| **Go 机动管控** | `quant-go/` (`xnlh-ctl`) | 单静态二进制 (15MB)<br/>手动按需调用 | **外部运维工具箱**：零私钥全系统秒级体检 (`check`)、跨 DEX 链上资产审计 (`account`)、数据库差分核对 (`diff`)、安全快照拉取 (`sync`) 与应急轻量面板 (`serve`)。 |

---

## 二、数据库读写权限表 (严格物理隔离)

生产环境数据库位于云端 `/opt/xnlh/data/`（WAL 模式），遵循绝对的读写隔离契约：

| 数据库 | 数据表 | 写入方 (独占) | 只读方 | 职责与约束 |
|---|---|---|---|---|
| **`trading_log.db`** | `trades`, `equity`, `position_snapshots`, `shadow_state` | **Rust `xnlh-real`** | Python 看板、`compare_trades.py`、Go `xnlh-ctl` | 生产交易账本、持仓与风控快照。任何 Python 模块**严禁写入**这些表。 |
| **`trading_log.db`** | `pool_symbols` | **Python `run_daily.py`**<br/>*(注: 待 Rust rotate 接管)* | Rust `xnlh-real`、Python 看板、`heartbeat` | 当前生效的交易资产池 (5 标的)。仅在双周二换池时单事务原子覆写。 |
| **`alpha_os.db`** | `ohlcv_1h` (池内 5 标的) | **Rust `xnlh-real`** | Python 看板、策略信号计算 | 每小时整点拉取闭合 1H K 线，保障实盘数据时效。 |
| **`alpha_os.db`** | `ohlcv_1h` (全市场 90+ 标的), `breadth_gate_state` | **Rust `xnlh-ops breadth`** | Rust `xnlh-real` (开盘前读取门禁状态) | 每日 07:15 UTC 全市场拉新，计算 20 日线宽度并写入门禁。 |
| **`universe.db`** | `symbols`, `rolling_eval`, `asset_scores`, `kv` | **Python `run_daily.py`** | `xnlh-ops rotate` (只读对账)、看板 | 选股引擎内部状态机与历史打分台账。 |

> **面板隔离铁律**: `quant/dashboard/app.py` 必须使用 `mode=ro` 挂载所有 SQLite 数据库；systemd 限制看板内存 `MemoryMax=512M`，防止外部 HTTP 流量抢占系统资源。

---

## 三、资金安全与风控客观事实

### 1. 资金权限边界
- **Master 钱包**: 资金离线冷存，**不在云端存放私钥**。
- **Agent 临时钱包**: 云端仅注入授权的 Agent 私钥。**无提现/转账权限**，消除了直接盗币风险；但持有开平仓权限，为防止恶意对倒或穿仓，依赖下方硬编码风控限制。

### 2. 现役风控参数与硬限制 (`quant-rs/bins/xnlh-real/src/config.rs` & `breaker.rs`)
- **单标的仓位硬顶**: `WEIGHT_PER_ASSET = 0.20`（单笔名义上限为总资金的 20%，严格等权）。
- **累计最大回撤熔断**: `MAX_DRAWDOWN_LIMIT = 0.10`（高位回撤 ≥10% 自动熔断停机，写入 `shadow_state` 并推 Telegram 告警）。
- **单日亏损熔断**: `DAILY_LOSS_LIMIT = 0.05`（单日亏损 ≥5% 自动熔断停机）。
- **连续亏损熔断**: `CONSECUTIVE_LOSS_LIMIT = 6`（连续亏损 6 笔自动熔断停机）。
- **熔断冷却期**: `COOLDOWN_HOURS = 12`（熔断后强制冷却 12 小时方可重置）。
- **战术出场控制**:
  - 交易所保本损 Trigger 挂单（Plan C：浮盈 +1.5% 触发，挂在成本价 +0.2% 缓冲处）；
  - 固定硬止损 3%（`FIXED_SL = 0.03`）；
  - 动态跟踪止损 1.5%（`TRAILING_SL = 0.015`）；
  - 止盈 8%（`TAKE_PROFIT = 0.08`）；
  - 最大持仓时间 3 小时（`MAX_HOLD_HOURS = 3`，超时市价强平）；
  - 当日收盘强平（`EOD`，杜绝休市隔夜跳空风险）。

---

## 四、资产池选拔与轮换机制 (AssetScore v2)

1. **执行调度**: 每周二 12:15 UTC 由 crontab 调度 `run_daily.py` 启动评估流水线。
2. **打分模型**: 三维复合打分（长期趋势 40% + 近期健康度 35% 带 T-74 小样本豁免 + 波动率/ATR 25%）。
3. **轮换周期**: 依托七态慢速状态机（`UNSEEN` → `QUALIFIED` → `SHADOW` → `PRODUCTION` → `DECAY` → `QUARANTINE`），**以 14 天（双周）为实际生效换防周期**。未满 14 天仅做数据保鲜与打分更新，不改动生产池。

---

## 五、标准化常用命令 (禁止手搓临时脚本)

所有本地命令必须在 **WSL (Ubuntu-24.04)** 下执行：

```bash
# 1. 全系统一键健康体检 (14 项全绿标准: 本地门禁/云端服务/时效/代码MD5)
python quant/scripts/healthcheck.py --quick

# 2. 本地全量代码规范与测试门禁 (13 道门禁全通)
python quant/scripts/code_check.py

# 3. 实盘与回测逐笔同源对账
python quant/scripts/compare_trades.py --limit 15

# 4. 链上全 DEX 持仓与挂单逐笔对账 (纯只读)
python quant/scripts/audit_hl_account.py

# 5. 代码与配置部署上云 (仅更新 Python 文件与静态资源，不重建实盘引擎)
python quant/scripts/deploy.py --no-restart-real

# 6. Rust 生产二进制编译与部署上云 (带备份/冒烟/回退保护)
python quant/scripts/deploy_rust_binary.py

# 7. 本地与云端数据库状态差分核对 (Go 单静态工具)
quant-go/bin/xnlh-ctl diff
```

---

## 六、开发铁律与禁止事项

1. **严禁在 Windows PowerShell / CMD 直接跑 Python/测试脚本**：必须经由 `wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && <cmd>"`。
2. **严禁在生产库上执行破坏性 DDL/DML**：实盘交易账本只允许由引擎在运行时写入，排查问题只用只读连接。
3. **严禁私钥或敏感配置硬编码入库**：私钥仅存放在 `.env` 并受 `.gitignore` 保护，只读审计脚本一律使用公钥地址。
4. **严禁事后拟合加过滤器**：任何针对历史走势临时起意的过滤条件，必须先过 14 天无前视滚动回测检验，证伪严禁上线。
5. **部署必须先本地后云端**：严禁在云端服务器直接 `git pull` 或手动改动生产代码；必须本地测试通过后通过标准部署脚本同步。
