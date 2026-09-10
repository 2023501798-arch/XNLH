# XNLH 项目任务总看板与模型交接港 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港 (Handover Dock)  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-09-09 16:00 CST (08:00 UTC)

---

## 📍 一、模型交接港与即时运行断点 (Active Handover Dock)

> **给接管者（无论是新模型、新会话还是用户本人）的 30 秒冷启动说明**：  
> 接管本项目时，**先读本节**。本节记录当前系统最真实的物理状态、正在运行的窗口、以及下一步最精准的开工指令。

### 1. 生产实盘当前系统状态与观测方法
- **运行宿主**: 阿里云新加坡独立服务器 (`admin@8.219.7.110:2222`)，`xnlh-real` + `xnlh-dashboard` active
- **账户净值与持仓**: 瞬态数据直接通过标准运维体检命令实时拉取，文档严禁沉淀静态账本快照：
  ```bash
  python quant/scripts/healthcheck.py --quick  # 查看净值、持仓、数据保鲜与池状态
  python quant/scripts/compare_trades.py      # 查看最近逐笔实盘成交与对账单
  ```
- **标的池与轮换**: 由 `quant/universe/` 驱动的 14 天全自动滚动轮换池，单一事实源存储于 `trading_log.db: pool_symbols` 表
- **风控并发门禁**: **`max_positions=5`** (已完成热修与白盒测试，支持 5 标的满额并发)
- **市场大盘门禁**: `Breadth Gate` (周频大盘宽度判定，ON 拦截开仓，OFF 正常放行) 与 `Holiday Guard` 自动值守
- **告警与监控**: 实时作战面板 `:5002` + Telegram Bot (`@XNLH_bot`) 开平仓与异常全自动推送

### 2. 额度与开工战术排期
- **周额度现状**: 剩余 **`21%`**，将于 **周五上午 (约 09-11 08:00 CST) 100% 满血复活刷新**。
- **今晚 (周三晚)**: **彻底停火封板**，不消耗任何 token，云端无人值守运行。
- **明晚 (周四晚)**: **使用剩余 21% 额度推进轻量离线任务** (T-13 Toast 还原、T-14 参数审计脚本、T-15 Rust 死日期数据化)。
- **周五下午 (用户下课)**: **满额度打大仗**，执行 Phase 7 Hyperliquid 测试网端到端真机演练。
- **周六 (美股周末休市)**: **执行 20 分钟生产集中割接 SOP**，落户自托管 L1。

### 3. 下次会话开工入口命令
```bash
# 1. 验证本地代码与测试门禁 (WSL 环境)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"

# 2. 查看当前任务看板
# 优先执行看板中的 P0/P1 轻量待办任务 (T-13 / T-14 / T-15)
```

---

## 🎯 二、任务全景矩阵 (Task Matrix)

| 编号 | 优先级 | 任务分类 | 核心目标与交付物 | 依赖与前置 | 推荐开工窗口 | 状态 |
|:---|:---:|:---|:---|:---|:---:|:---:|
| **T-13** | **P2** | UI 修缮 | `panel.css` 补齐原版 Toast 样式，消除顶部大白字并恢复毛玻璃胶囊动画 | 无 | 周三晚间 | `[DONE]` |
| **T-14** | **P0** | 架构治理 | 编写 `param_audit.py` 运行时白盒审计 (26项)，挂入 `code_check.py` 杜绝参数断链 | 无 | 周三晚间 | `[DONE]` |
| **T-15** | **P1** | 架构治理 | 将 `quant-rs` 硬编码日期抽离为 `breadth_gate_windows.json` 静态数据 | 无 | 周三晚间 | `[DONE]` |
| **T-01** | **P0** | 环境就绪 | 新加坡云端 `.venv` 安装 `hyperliquid-python-sdk` / `eth-account` | 无 | 周五下午 | `[TODO]` |
| **T-02** | **P0** | 环境就绪 | `deploy.py` 自动收编 `quant/hl/*.py` 文件并纳入部署计划与全量校验 | 无 | 周三晚间 | `[DONE]` |
| **T-03** | **P0** | 流动性门禁 | 编写 `audit_hl_liquidity.py` 审核 HL 主网 L2 深度，产出滑点合格白名单 | 无 | 周三交付/周四实测 | `[DONE]` (09-10 实测 5/5 PASS) |
| **T-04** | **P0** | 交易执行 | 适配 HL 协议层 $10 USD 最小名义与 `szDecimals` 向下截断防废单 | 无 | 周三晚间 | `[DONE]` |
| **T-05** | **P1** | 数据流 | 改造 `run_real.py` 支持按 `EXCHANGE_TYPE` 切换 HL K 线源 | 无 | 周三晚间 | `[DONE]` |
| **T-06** | **P1** | 哨兵管线 | 为 HL 标的实现 `BarWatch` 闭合 bar 纳秒级唤醒机制 | 无 | 周三晚间 | `[DONE]` |
| **T-07** | **P1** | 选股桥接 | 改造 `pool_bridge.py` 接入 `SymbolResolver` 解析 HL 精度四件套 | 无 | 周三晚间 | `[DONE]` |
| **T-08** | **P0** | 账本管理 | SCP 下行备份币安历史数据库，云端就地初始化 500U 空 `trading_log.db` | 割接停服 | 周六割接 | `[TODO]` |
| **T-10** | **P0** | 端到端演练 | 运行 `testnet_rehearsal_hl.py` 在 HL Testnet 完成小额真机开仓平仓全闭环 | T-01~T-04 | 周三交付/周五实测 | `[SCRIPT_READY]` |
| **T-11** | **P0** | 测试网演练 | 生成 Agent 钱包，在 Testnet 完成开仓、止损、保本、平仓端到端闭环 | T-01~T-10 | 周五下午 | `[TODO]` |
| **T-12** | **P0** | 主网点火 | 用户网页授权 Agent 公钥，入金，解除物理锁，开启 HL **Trade #1** | T-11 | 周六割接 | `[TODO]` |
| **T-16** | **P2** | 架构治理 | 增量式解耦 `engine.py` 持久化状态访问代码至 `state.py`，全量对账防漂移 | T-12 (上线后) | 割接后下周 | `[TODO]` |
| **T-17** | **P1** | 研发沙盒 | 确立 `quant/research/` 规范与四道门禁，交付标准因子测试沙盒 `factor_lab.py` | 无 | 待办储备 | `[DONE]` (09-09) |

---

## 🚀 三、本周头号战役：周六 Hyperliquid 集中割接方案 (Saturday Go-Live)

### 核心设计原则
1. **资产绝对自托管 (Self-Custody)**: Master 钱包（冷钱包/硬件钱包）离线保管资金所有权，生产服务器仅持有无提币权的 Agent 签名私钥。
2. **极简零侵入账本**: 彻底否决前端增加下拉框与 `?db=` 路由的多账本过度设计。云端历史库拉回本地永久留存，云端就地初始化空库从 Trade #1 起步，前端零修改直接平滑展示新曲线。
3. **周二轮换节拍不动**: 股票池自动轮换保持周二 12:00 UTC，割接时不改动定时任务。

### 周六 20 分钟标准割接 SOP (2026-09-12 美股休市期间)
```bash
# 【步骤 1: 关停币安服务并归档 (5 分钟)】
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110
sudo systemctl stop xnlh-real
cp /opt/xnlh/data/trading_log.db /opt/xnlh/data/backup/trading_log_binance_final_20260912.db
# 本地终端拉取备份归档:
scp -i ~/.ssh/xnlh-new -P 2222 admin@8.219.7.110:/opt/xnlh/data/backup/trading_log_binance_final_20260912.db ./quant/data/

# 【步骤 2: Agent 钱包生成与网页授权 (5 分钟)】
python quant/scripts/hl_setup_agent.py --new
# 控制台输出 Agent Address 与私钥
# 用户打开 https://app.hyperliquid.xyz/trade，连接 Master 钱包，点击 Approve Agent 授权公钥

# 【步骤 3: 云端就地初始化空账本与环境切换 (5 分钟)】
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110
# 写入实际入金净值 (如 500 USDC):
python /opt/xnlh/quant/scripts/init_trading_db.py --capital 500.0 --db /opt/xnlh/data/trading_log.db --clean
# 修改 .env 配置:
# EXCHANGE_TYPE=hyperliquid
# HL_AGENT_PRIVATE_KEY=0x...
# HL_MASTER_ADDRESS=0x...

# 【步骤 4: 启动服务与终检验收 (5 分钟)】
sudo systemctl start xnlh-real
python quant/scripts/healthcheck.py
# 确认 13/13 PASS，面板展示 Trade #0，资金 500U 待机就绪
```

---

## 🎨 四、UI 修缮与视觉细节规范 (Phase 8 - T-13)

### [T-13] Web 面板 Toast 开平仓提示样式还原 `[DONE]`
- **背景**: 单文件拆分为 `panel.css` (commit `c646f76`) 时，漏拆了 `#toast-container` 与 `.toast` 样式，导致开平仓提示沦为顶部大白字。
- **完成状态**: 已全量补齐至 `quant/dashboard/static/css/panel.css`，恢复毛玻璃背景 (`backdrop-filter: blur(12px)`)、开仓绿边、平仓红边、信息蓝边与滑入滑出弹性动画。

---

## 🛠️ 五、架构治理与参数一致性工程 (Phase 9 - T-14 ~ T-16)

### 1. [T-14] 统一参数一致性审计脚本 (`param_audit.py`) `[DONE]`
- **权威锚点**: `quant/backtest/presets.py` 的 `DUAL_MODE_V20` 与 `quant/trading/strategy_config.py` 的 `CURRENT_VERSION`。
- **工作机制**: 纯只读脚本，以默认实参实例化各层对象，白盒校验 26 项运行参数：
  - `RiskController().max_positions == 5`
  - `RiskController().default_sl == 0.03`
  - `RiskController().default_trailing == 0.015`
  - `RiskController().default_be_threshold == 0.015` (修复了默认值 0.0 漏读缺陷)
  - `RiskController().default_timeout == 3`
  - `SLTPEngine(**DUAL_MODE_V20)` 对应参数全等
  - 实盘、回测、影子模式三端参数 100% 同源对齐
- **接入门禁**: 已作为第 5 道硬门禁正式挂入 `quant/scripts/code_check.py`，任何参数断链直接阻断提交。

### 2. [T-15] Rust 回测死日期数据化剥离 `[DONE]`
- **工作机制**: 将 `quant-rs/crates/portfolio-engine/src/rolling.rs` 内的 `is_in_breadth_gate` 硬编码日期区间移出至 `quant-rs/crates/portfolio-engine/data/breadth_gate_windows.json`，支持 `BreadthGateWindow` 结构化解析与包含匹配，并在 `rolling.rs` 中提供独立单元测试。
- **验证**: `cargo test -p portfolio-engine` 4 passed；`compare_rust_py.py` 逐笔微观物理对账 100% 吻合。

### 3. [T-16] 主引擎持久化状态层增量解耦
- **工作机制**: 严禁大拆大建。首批仅把 `engine.py` 内部分散的 `_save_peak_price`、`_save_order`、`_load_state` 等数据库样板提取至 `state.py`，保持接口签名不变。每次搬迁后执行 `compare_trades.py` 验证 100% 逐比特同源。

---

## 🔬 六、独立量化研究模块与标准沙盒 (Research Sandbox - T-17)

- **物理边界**: `quant/research/` 拥有完全独立的依赖和命名空间，**严禁被 `quant/trading/` 反向引用**。
- **研究纪律**: 任何新策略/新因子必须在 `quant/research/` 跑通四道准入门禁：
  1. **IC 均值 > 0.03 且 IC_IR > 0.5**；
  2. **14 天全自动滚动回测 Sharpe > 1.5, MDD < 12%**；
  3. **与现有 dual_mode_1h 动量收益序列相关性 < 0.3 (低相关有效对冲)**；
  4. **两周影子运行零异常**。
- **标准交付物**: 研究通过后，统一按 `@FactorRegistry.register` 封装为独立插件文件放入 `quant/trading/factors/`，不触碰撮合引擎主流程。

---

## ✅ 七、已完成关键里程碑归档 (Done Milestones)

- **`2026-09-09`** | **[T-02, T-05, T-06] 实盘入口多态改造、BarWatch HL 哨兵流水线与部署清单收编**:
  - `quant/scripts/deploy.py` 自动收编全部 `quant/hl/*.py` 模块并纳入部署计划，`deploy.py --dry-run` 验证包含 8 个 HL 核心文件；
  - `quant/trading/bar_watch.py` 接入 Hyperliquid `candleSnapshot` 过去 3 小时轻量在途查询，精准解析闭合时间戳与 forming 价格，维持纳秒级事件唤醒；
  - `quant/run_real.py` 改造 `fetch_realtime_klines` 支持 Binance 与 Hyperliquid 双路并发拉取并落库 `alpha_os.db: ohlcv_1h`；启动入口根据 `EXCHANGE_TYPE` 动态路由鉴权、哨兵与引擎实例；
  - 交付专属单测 `test_bar_watch.py` 与 `test_run_real_hl.py`，全量门禁升级至 166 个单测全部通过 (`code_check.py` 7/7 PASS)。
- **`2026-09-09`** | **[T-03 & T-10] 流动性审计与测试网演练脚本交付 (`SCRIPT_READY`)**:
  - 交付 `quant/scripts/audit_hl_liquidity.py`，实现 Spread (<=20bps)、前 5 档深度 (>=$2000)、$1000 市价滑点 (<=0.15%) 三道硬门禁体检与白名单导出；
  - 交付 `quant/scripts/testnet_rehearsal_hl.py`，完整覆盖 S0-S5 测试网开平仓、保本撤挂单原子对齐与清场闭环，dry-run 离线走查 9/9 PASS；
  - 纳入全系统门禁 (`code_check.py` 7/7 PASS, 131 文件语法全部通过)，待周五下午云端环境就绪后正式上机实测。
- **`2026-09-09`** | **[T-04 & T-07] Hyperliquid 精度桥接与最小名义门禁落地**:
  - `quant/trading/pool_bridge.py` 接入 `SymbolResolver`，实现根据 `EXCHANGE_TYPE` 动态解析 HL L1 官方 `szDecimals`、`step_size`、`price_precision` 与 `$10.0` 最小名义门禁；
  - `quant/hl/broker.py` `submit_order` 前置植入 `$10.0` 最小名义硬拦截与数量截断保护，杜绝协议层废单与网络重试风暴；
  - 交付回归单测 `test_provision_hyperliquid_mode` 与 `test_broker_submit_order_min_notional_rejection`，`code_check.py` 7/7 PASS (161 单测全绿)。
- **`2026-09-09`** | **[T-15] Rust 滚动回测大盘门禁死日期数据化解耦**:
  - 将 `quant-rs/crates/portfolio-engine/src/rolling.rs` 内的硬编码日期抽离为 `data/breadth_gate_windows.json`；
  - 引入 `BreadthGateWindow` 结构体动态匹配回测日期窗口与触发原因；
  - `cargo test -p portfolio-engine` 4 单测通过，`compare_rust_py.py` 物理同源对账全绿。
- **`2026-09-09`** | **[T-13 & T-14] 参数一致性白盒审计门禁与 Web 面板 Toast 修复**:
  - 交付 `quant/scripts/param_audit.py`，白盒审计覆盖 26 项风控/撮合/回测核心参数，排查并纠正 `RiskController` 默认保本门槛未同步策略配置的断链问题；
  - 正式将 `PARAM_AUDIT` 作为第 5 道硬门禁接入 `quant/scripts/code_check.py`，全量门禁升级至 7/7 PASS；
  - 恢复 `quant/dashboard/static/css/panel.css` 的 Toast 悬浮胶囊毛玻璃动效与多色边框。
- **`2026-09-09`** | **[T-17] 独立量化研发沙盒规范与 Factor Lab 交付**:
  - 确立 `quant/research/` 与生产撮合环境的单向解耦规则，定义量化准入四道硬门禁 (Gate 1 IC/IR、Gate 2 滚动盲测、Gate 3 低相关正交、Gate 4 两周影子运行)；
  - 交付生产级因子体检工具 `quant/research/factor_lab.py`，完成 `dual_mode_1h` (IC +0.0317, IR +2.42, 100% 胜率) 与内置反转因子 `rsi_14` 的实证体检与 Markdown 报告导出闭环。
- **`2026-09-09`** | **[P0-HOTFIX] 风控并发上限配置动态注入打通** (commit `327751e`, `ca8ff7e`):
  - 修复 `RiskController` 默认值 2 且漏读 `risk_params['max_positions']` 导致 Top 5 动态池只能同时持仓 2 只标的的断链缺陷；
  - 补充无手动赋值的自动加载回归测试，本地 158 单测全绿，云端部署 MD5 强一致校验通过，`healthcheck.py` 13/13 PASS 闭环。
- **`2026-09-08`** | **首次 14 天股票池全自动轮换闭环** (commit `603261e`):
  - 新池 `ARM, MRVL, NBIS, SAMSUNG, SNDK` 全自动装载生效；Breadth Gate 自动判定收敛至 OFF (58.56%)。
- **`2026-09-08`** | **Plan C 三段式保本损定案与实证核验**:
  - +1.5% 启动保本锁，回测净值从 +9.07% 提升至 +16.53% (币安费率) / +32.97% (HL 费率)，成为系统抗磨损标准防线。
