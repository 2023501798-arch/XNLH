---
doc_id: MOD-014
title: XNLH 脚本资产架构与职责分类图谱
type: module
status: active
owner: quant-team
created_utc: 2026-09-24T04:30:00Z
updated_utc: 2026-09-24T04:30:00Z
supersedes: null
related:
  - quant/docs/TASK_BOARD.md
  - quant/docs/GO_OPS_CONTRACT.md
  - quant-go/README.md
---

# XNLH 脚本资产架构与职责分类图谱 (`quant/scripts/`)

> **核心原则**: 
> 1. **严禁混淆职责**：日常高频交互与运维收拢至 Go 单二进制（`quant-go/bin/xnlh-ctl`）；
> 2. **异构判官神圣不可替代**：跨语言物理同源对账、顶层门禁体检必须留在 Python，绝不向 Go 转移，杜绝自指偏见；
> 3. **部署契约保护**：已被 Go 接管的 Python 脚本在未完全脱敏前作为备用对照组保留，严禁擅自物理删除导致 `deploy.py` 硬断链。

---

## 快速导航与生杀分类矩阵

| 分类 | 数量 | 核心职责 | 推荐操作路径 | 演进状态 |
| :--- | :--- | :--- | :--- | :--- |
| **A 类：不可动摇的独立第三方判官** | 7 | 跨模块、跨语言物理对账与顶层门禁 | `python quant/scripts/code_check.py` | 永久保留在 Python |
| **B 类：量化研究与基准回测引擎** | 7 | 策略研发、离线走步检验与风险仿真 | `python quant/scripts/backtest_hl_baseline.py` | 核心研究资产 |
| **C 类：已由 Go 接管的旧运维脚本** | 5 | 状态体检、链上审计、成交对账、部署发布 | **一律改用 `quant-go/bin/xnlh-ctl <cmd>`** | 存量备用 / 对照组 |
| **D 类：系统初始化与演练修复工具** | 10 | 数据库初始化、测试网演练、数据补录 | 极低频场景下按需调用 | 稳定维护 |
| **E 类：已退役归档历史脚本** | 2 | 一次性历史迁移与过期逻辑 | 存放于 `quant/scripts/archive/` | 封存不执行 |

---

## 一、A 类：不可动摇的独立第三方判官与门禁 (7 个)

这类脚本是全系统的“最高法院”，其价值在于**用 Python 作为独立第三方裁判，核验 Rust 撮合引擎与 Go 运维工具的正确性**。坚决不移植到 Go，避免自指偏见。

1. **`code_check.py`** (一键检验总门禁):
   - 聚合 12 道强门禁（盲测、四库完整性、语法 AST、F821、参数白盒、单测、契约、Rust 物理撮合、Ops 对账、Go 构建单测）；
   - **纪律**：任何代码变更提交 Git 前必须 12/12 PASS。
2. **`compare_rust_py.py`** (双引擎逐笔物理同源撮合对账):
   - 基于同一套输入驱动 Python 回测与 Rust 引擎，逐笔对账入场、出场、价格、持仓与盈亏，要求 0 discrepancy。
3. **`verify_ops_parity.py`** (生产双端 100% 对账门禁):
   - 验证 Python 与 Rust 在运维指标、面包度计算与判定上的严格等价性。
4. **`param_audit.py`** (白盒参数一致性与跨端同源审计):
   - 50/50 项白盒参数逐项核验，杜绝硬编码与默认值断链。
5. **`verify_integration.py`** (选股到交易全链集成门禁):
   - 端到端验证从选股输出到撮合装载的完整数据流。
6. **`rust_contract_audit.py`** (Rust 契约与实盘域静态审计):
   - 扫描 Rust 代码库的契约红线违规与未处理错误。

7. **`verify_live_universe_parity.py`** (选股宇宙与生产池 live parity 核验):
   - 交叉核验 Python 选股侧判据与 Rust `universe-engine` 在同一输入下的宇宙/池判定一致性；`T-FIX-22` (signal-builder 时间戳去重) 的 parity 依据之一。
   - ⚠ **尚未接入 `code_check.py` 13 道门禁** — 两个前置未解: ① 本地 `data/` 为陈旧快照 (`T-OPS-22` 已登记未治理), 据其推断线上会得出错误结论; ② WSL `/mnt/d` 上 SQLite 读 `alpha_os.db` 报 `disk I/O error` (`T-OPS-20` 已登记, 拷至 `/tmp` 才可读)。在此之前接入只会产生假红/假绿, 违背 A 类"最高法院"定位。
   - 故本条目属"**已登记、未验收**": 有台账与职责, 但**不得**作为放行依据; 接入单独立项并先解 `T-OPS-20`。
---

## 二、B 类：量化研究与基准回测引擎 (7 个)

利用 Python 丰富的科学计算与回测生态，负责策略收益评估与风险包络仿真。

1. **`backtest_hl_baseline.py`** (Hyperliquid 官方生产基准回测):
   - 真实 HL 1H 行情、真实费率、Plan C 保本损、8% 止盈、Breadth 门禁；当前基准线：+21.21% ($500 -> $606.04)。
2. **`risk_envelope_sim.py`** (做空与风险包络蒙特卡洛仿真):
   - 评估策略极端行情下的最大回撤与回撤修复周期。
3. **`oos_parity.py`** (样本外走步对齐核验):
   - 检验样本外数据对齐与因子收益跨期衰减。
4. **`compare_equity_curves.py`** (资金曲线可视化比对):
   - 绘制不同策略版本资金曲线与回撤区间的对比图。
5. **`verify_universe_gates.py`** (四道硬门禁全景实证核验):
   - 验证选股池晋升与淘汰的四道硬约束。
6. **`backtest_perf_snapshot.py`** (回测性能快照生成工具)
7. **`compare_rolling_rust_py.py`** (滚动评估双端比对工具)

---

## 三、C 类：已由 Go 接管的存量运维脚本 (5 个)

这类脚本的功能已完全由 `quant-go/bin/xnlh-ctl` 接管，性能提升 15~400 倍。
**因 `deploy.py` 白名单引用目前保留原位作为对照组，日常运维请一律使用对应的 Go 命令**：

| Python 脚本 | 现状与痛点 | 新 Go 命令 (`xnlh-ctl`) | 提升幅度 |
| :--- | :--- | :--- | :--- |
| **`healthcheck.py`** | 冷启动慢 (~60s 全量) | `xnlh-ctl check` | **30ms (> 400 倍)** |
| **`audit_hl_account.py`** | 单线程串行请求 (~20s) | `xnlh-ctl account` | **1.5s (> 15 倍)** |
| **`audit_hl_liquidity.py`**| 缺乏滑点三道门禁 | `xnlh-ctl liquidity` | **4s (闭环 G1 缺陷)** |
| **`compare_trades.py`** | 格式简陋、速度慢 (~12s) | `xnlh-ctl trades` | **24ms (> 400 倍)** |
| **`deploy.py`** | 无代理嗅探、冷启动慢 | `xnlh-ctl deploy` | **18ms (81项逐字吻合)** |

---

## 四、D 类：系统初始化与应急数据工具 (10 个)

极低频调用的环境配置与测试网演练脚本：
- **`init_trading_db.py`**：初始化空交易数据库表结构；
- **`_server_migrate.py`**：云端生产机数据库表迁移脚本（受 `deploy.py` 保护）；
- **`backfill_hl_history.py`**：历史 1H 行情补录脚本；
- **`testnet_rehearsal_hl.py`**：Hyperliquid 测试网下单与对账演练；
- **`market_collector.py`**：云端行情轮询采集器（存量在用）；
- **`check_breadth.py`**：快速查询当前市场面包度指标；
- **`fresh_start_audit.py`**：冷启动前空仓与断路器开闸审计；
- **`hl_setup_agent.py`**：Hyperliquid Agent 钱包初次授权；
- **`shadow_breakout.py`**：影子突破信号本地调试；
- **`sync_market_data.py`**：多源行情数据库同步。

---

## 五、E 类：已归档历史脚本 (`quant/scripts/archive/`)

已退役或一次性脚本，永久移入归档目录，不在日常开发视野内：
- `split_databases.py`：2026-08 历史分库一次性迁移脚本；
- `test_monday_signal_order.py`：历史周一信号顺序单次测试脚本。

---

## 六、新建 worktree 后补 gitignored 资产四步

① `ln -sfn` 链接 `data/*.db` 与 `quant/universe/universe.db`；  
② `trading_log.db` 若是残留实体文件，改成软链；  
③ `cargo build --release --bin xnlh-real --bin xnlh-ops --bin backtest-cli`；  
④ 复跑 `python quant/scripts/code_check.py` 必须 13/13 PASS。

