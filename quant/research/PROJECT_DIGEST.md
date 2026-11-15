# XNLH 项目总纲（接手速览）

> 2026-11-15 整理。一页看懂：这是什么、有什么可复用、踩过哪些坑、现在什么状态。
> 详细台账见 `REGISTRY.md`（候选与失败）、`../docs/DECISIONS.md`（决策）、`README.md`（研究纪律）。

---

## 1. 这是什么 / 现在什么状态

- **Hyperliquid 上的预测市场与链上交易系统**。
- **2026-11-09 起整体停止交易与量化**，转向闲鱼卖服务。代码、数据、文档保留；交易引擎（Rust `xnlh-real`）已停。
- 服务器：阿里云新加坡 `8.219.7.110`（录制器/采集器/面板仍在跑，见 `../docs/STATUS.md`）。

---

## 2. 可复用资产

### 代码
| 位置 | 用途 |
|---|---|
| `quant/research/pm_pricing.py` | 结果合约定价：到期高于、触碰上下 + 实际/指数加权波动率。公式稳定，别乱改 |
| `quant/research/pm_data.py` | 读取链上录制器写下的数据 |
| `quant/scripts/onchain_recorder.py` | 只读链上录制器（盘口/成交/标记价/结算） |
| `quant/scripts/` | pull_backups、sync_candles_1m、watch（巡检）等 |
| `quant/hl/` | HL 客户端与元数据 |
| `quant/dashboard/` | 只读 Flask 面板 |
| `quant/core/ config/ services/` | 会话、告警、crontab 等基础设施 |
| `quant-rs/` | Rust 交易引擎：hl-client / quant-core / telegram / xnlh-ops，约 1.3 万行，交易若重启可直接用 |
| `contracts/` | 资产编号 + 市场日历单一来源（生成 Python / Rust 两边的表） |

### 数据（`data/research/raw/`，1.7 G，带 manifest + SHA256SUMS，可复现）
| 数据 | 大小 | 备注 |
|---|---|---|
| hyperliquid/onchain | 660 M | HL 结果合约盘口/成交/结算录制，交易所查不到历史，**不可再生** |
| polymarket/5m | 537 M | Polymarket 5 分钟全量 |
| polymarket/week · daily | 172 M | 周/日合约 |
| hyperliquid/trend | 148 M | **C-20261108-TREND 盲测用，封存到 2026-11-28，评估前禁止读取** |
| hyperliquid/subhourly.db | 121 M | XYZ 5m/15m 百万行 |
| binance BTC/ETH 1m | 76 M | 可从 data.binance.vision 重拉 |

### 文档 / 经验
- `REGISTRY.md`：所有试过的候选（含失败）+ 数字更正台账 —— **最值钱的一页**。
- `../docs/DECISIONS.md`：几十条设计决策（背景 / 为什么 / 回退）。
- `README.md`：9 条研究纪律。
- `PM_BLUEPRINT.md` / `PLATFORM_VISION.md`：玩法蓝图 / 平台六层远景。
- `AGENTS.md` / `CLAUDE.md` / `GEMINI.md` / `README.md`：行为边界 / 系统结构 / 编码规范。

---

## 3. 设计理念（可复用）

- **平台六层**：数据 → 研究 → 策略 → 组合风控 → 执行 → 运维；跟着策略长出来，不提前建。
- **三原则**：故障隔离（一策略出事只停它）、回测与实盘同一套代码、资金跟业绩走。
- **研究纪律**：先写规格再读数据并冻结；登记所有候选（含网格点、重定义）；盲测集切分；摩擦优先（扣真实费后评估）；单一盲测判定；不做参数搜索、不事后拟合。
- **行为边界**：生产默认只读；写入/部署/回滚逐条授权；主干合入需用户显式批准；钱 / 钱包 / 架构改动逐条确认。

---

## 4. 走过的坑与结论（关键负结果，别重蹈）

- **突破策略（2026-11-08 退役）**：实盘 -6.13%；优势只在 7 月中以前；突破后 3h 顺向 +0.113% < 往返成本 0.160%。永久放弃，不设复查。
- **158 因子多重检验**：五关全过 ≠ alpha（158 个里 p<0.02 随机冒出 ≈3 个）。Bonferroni 门槛 0.05/158。
- **Polymarket 5m/15m/daily**：complete-set 0/9802、掷硬币全负；日频模型校准≈市场、无增量；15m 缺 Chainlink TWAP 未验。
- **HL 二元结果市场**：5 分钟切片价差中位 11.6c（60s 观测）/ 38c（300s 观测），价差 ≤2c 仅 ~3%；盘口只在最后 ~15 分钟出现；扣费无 edge、流动性不可玩。2026-11-09 叫停。
- **链上套利（2026-11-11 实测）**：
  - CEX-DEX 资金费率套利真实可做，但 700U 本金净收益约 **1–3 美元/月**（收益随本金线性，本金小=钱少）。
  - 主网原子 MEV：EigenPhi 案例 $15.8K 营收 → 5.6 ETH 小费给 builder → searcher 只留 $1.5K（**90% 被构建者拿走**）；散户受 gas 地板 + 竞争 + 基础设施所限，不可行。
  - 低 gas 链主流币跨 DEX：700U 名义滑点 > 价差，实测 12 组全负。长尾币 / 清算 / 新池上线未排除。
- **费率实证**：代币股票 xyz 往返 1.728 bps（61 笔）；加密永续 8.64 bps（未逐笔验证）。

---

## 5. 工程踩坑（本机环境）

- 执行基线已转 **Windows 原生**（`AGENTS.md` 5f16b2e4，Python 3.12.10 在 PATH）；**WSL 已由用户主动清空弃用**。项目代码在 `D:\XNLH`。
- **代理只绑 `127.0.0.1`**（v2rayN 10808 / 反重力 7897 / Claude 7896）；原 WSL 环境因此够不到代理（已随 WSL 弃用而作废）。
- 本机跨境链路：HL 直连可用，但 POST 大响应常被掐 —— **`requests` + 浏览器 UA 可通**，`urllib` 不稳定。Binance 451、Bybit 403（地区封锁）。DexScreener / GeckoTerminal / DeFiLlama 可用。
- 数据分层 `raw/`（只增不改）/ `normalized/`（可重建）/ `derived/`（模型输出）；raw 带 manifest + SHA256SUMS。
- 部署纪律：四要素报备（SHA / diff 为空 / sha256 / 前基线）+ 回退；原子替换走 stage + `mv -T`；门禁 13/13。

---

## 6. 当前状态与接手须知（2026-11-15）

- **WSL 已由用户主动清空弃用**（2026-11-15），执行基线切到 Windows 原生（commit `5f16b2e4`）。
- 目前可用：Windows `git` 2.55、`node` v24、原生 `python` 3.12.10（在 PATH）。
- **本地分支已清**（仅 `main`）；145 个历史分支打成 bundle：`D:\XNLH-backup\branches-archive-20261115.bundle`（46 M，可 `git fetch <bundle>` 恢复）。
- 归档 worktree：`D:\XNLH-backup\orphaned-worktrees-20261115\`（2.4 G）。
- 项目内旧 `.venv`、`scratch/`、缓存已清；仓库 6.6 G → 1.8 G。
- 生产服务器照旧：交易引擎停，录制器 / 采集器 / 面板在跑。
- 保留的 git 标签：`pre-restructure-20261108`（整理前全部归档）、`v2.4-multi-agent-baseline`、`v3.0-5d-macro-sector-swing`。
