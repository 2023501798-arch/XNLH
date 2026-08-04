# 🚨 XNLH 量化系统 - 下任模型接管指南与防呆避坑手册 (Agent Onboarding & Gotchas)

> **致接手的 AI 助手 / 下任模型：**  
> 本手册是本量化系统最高级别的操作法则与防呆避坑指南。前任模型曾在临界点判定、数据求交集以及盲目给结论上踩过严重血泪坑。**你在接管并回答用户的任何问题前，必须 100% 严格遵守以下铁律！违者将导致实盘资金遭受无谓损失！**

---

## ⛔ 至高无上铁律 (System Holy Directives)

### 1. 信号代码绝对物理同一 (Single Source of Truth)
- **铁律**：回测引擎与实盘引擎的信号生成代码，**必须是同一个函数、同一个文件**。一旦出现“复制粘贴再改改”的念头，立刻警觉！
- **物理位置**：全系统唯一的信号生成函数位于 [`trading/signal_builder.py`](file:///d:/XNLH/quant/trading/signal_builder.py) 中的 `build_signal()`。
- **禁忌**：严禁在 `alpha_engine.py` 或 `backtest/engine.py` 里单独写自研的分位数或重采样逻辑！

### 2. 严禁凭空猜想，必须靠数据脚本说话 (Zero Guessing & No Assumptions)
- **铁律**：在向用户做出任何诸如“完全没问题”、“实盘与回测 100% 对齐”的结论前，**你必须先在云端/本地运行诊断脚本，拿着客观数据说话！**
- **严禁**：仅凭看代码几行就空口保证。先跑 `scripts/full_system_audit.py` 和 `scripts/verify_local_cloud_md5.py`！

### 3. 全系统纯净 UTC 时区 (Pure UTC Timezone)
- **铁律**：系统内部只有一个时区：**UTC**。任何时候看到 `+08:00` 或“北京时间”出现在数据库字段里，就是一个待修复的 Bug。
- **格式**：数据库写入的时间戳字符串必须全量带有 `+00:00` 后缀（如 `2026-08-02T06:00:00+00:00`）。

### 4. 先本地修改，后 SCP 上传云端并校验 MD5 (Local-First & Parallel Sync)
- **铁律**：云上服务器与本地必须保持平行。**先在本地完成代码修改，再 SCP 上传云端！**
- **必备动作**：每次修改代码并上传后，必须运行 `python d:\XNLH\quant\scripts\verify_local_cloud_md5.py` 确认本地与云端 MD5 100% 一致！

### 5. 实盘第一行永远是获取进程锁 (Process Lock First)
- **铁律**：`run_real.py` 的第一行代码永远是获取 `real_engine.lock` 文件锁。没有锁，就绝对不要启动进程！

---

## 💥 历史经典血坑与防呆排查清单 (Gotchas & Anti-Patterns)

### 坑点 1：Pandas 6H 重采样的时间戳 `label='left'` 误判
- **避坑**：Pandas `resample('6h')` 默认是 `label='left'`（00:00~06:00 算出的 Bar 时间戳叫 `00:00:00`，要在 `06:00:00` 节点才真正闭合）。
- **注意**：在整点轮询（如 00:00:05）时，上一根刚闭合的 6H 棒名字叫 `18:00:00`（昨日 18:00~24:00）。切勿误把 `00:00:00` 刚开始的棒扔掉或错算！

### 坑点 2：OHLCV 与 Open Interest 必须做 `how='inner'` 交叉求交集
- **避坑**：计算 6H 持仓量变化率时，**必须同时传入价格 K 线 (OHLCV) 与持仓量 (OI) 做 `d6.join(o6, how='inner')`！**
- **原因**：若只读单表，会因为交易所缺失某些分钟的持仓量而导致 6H 时间轴索引少几行，造成 `rolling(24)` 划窗起点被错位平移！

### 坑点 3：`shadow_state` 中的数据类型转换
- **避坑**：数据库 `shadow_state` 表中的 `kill_switch_stopped` / `consecutive_losses` 字符串解析时，**必须统一用 `float(val)` 转型判断！**
- **原因**：SQLite 数据库可能会存成 `'0.0'` 或 `'0'`。直接做 `val == '0'` 字符串精确匹配会导致误判！

### 坑点 4：CCXT `openInterestValue` 字段语义变化 (OI 数据 Bug)
- **避坑**：CCXT `fetch_open_interest()` 返回的 `openInterestValue` 字段在某些版本返回**代币数量**而非 **USDT 价值**！必须校验 `oi_value / oi` ratio 是否约等于当前价格。
- **检测方法**: 运行 `python validation/check_oi_values.py`，正常 ratio 应为：BTC ~62000, HYPE ~52, ZEC ~480。如果 ratio ≈ 1.0 说明两列存了相同的值（bug）。
- **历史教训**: 2026-07-12 起 CCXT 字段语义变化，`oi_value` 存了代币数量，导致因子输入完全错误，实盘 45 笔交易胜率仅 31%（vs 回测 70.7%）。

### 坑点 5：ZEC OI 数据列互换
- **避坑**：ZEC 历史数据（7/13 之前）的 `oi` 和 `oi_value` 列曾写反，`oi` 存了 USDT 价值，`oi_value` 存了代币数量。ratio (oi_value/oi) < 0.01 即为异常。
- **修复**: 已在服务器 `alpha_os.db` 上执行 SQL swap 修复 28,381 行。备份在 `/opt/xnlh/data/alpha_os.db.bak_zec_fix_20260803_205522`。

### 坑点 6：验证系统与实盘参数不同步
- **避坑**：验证系统 (`pipeline.py`, `run_all.py`) 的参数 (lookback, threshold, TP/SL) 和数据源必须与实盘 (`strategy_config.py`) **完全一致**！
- **历史教训**: 之前验证系统用 `binance_metrics.db`，实盘用 `alpha_os.db`，验证通过不代表实盘没问题。参数也全部对不上，验证形同虚设。

### 坑点 7：信号去重锁不能拦 FLAT 平仓信号
- **避坑**：去重锁 (`last_signal_hour_{SYMBOL}`) **只能拦全新开仓**，绝对不能拦 FLAT 平仓信号和反转信号！
- **历史教训**: 旧逻辑在 `alpha_engine.py` 中做去重，返回 `None` → 引擎收不到 FLAT 信号 → 持仓无法平仓 → 资金裸奔。用户发现 BTC 多单在 FLAT 信号下仍不平仓，愤怒。
- **正确逻辑**: `alpha_engine.py` 永远返回真实信号 (LONG/SHORT/FLAT)。去重在 `engine.py` 的开仓环节做，只拦 `symbol not in positions` 的全新开仓。反转信号 (`_reversed_symbols`) 豁免去重。

### 坑点 8：日志不能每 10 秒刷屏
- **避坑**：`signals` 表、`decision_log` 表、`event_log` 中的 `signal_generated` 事件，必须做 6H 级别去重！
- **正确逻辑**: 
  - `signals` 表: 每个 symbol 每 6H 只写一条 (带 EXECUTED/BLOCKED/HOLDING/REVERSAL 状态)
  - `decision_log`: 只在实际下单时写入 (不记 "Already LONG, skipping")
  - `event_log.signal_generated`: 6H 去重
  - `event_log.capital_updated`: 保持每 10 秒 (用户要求随时变动)

### 坑点 9：幻影 'equity' 数据污染
- **避坑**：引擎可能意外将 `equity` 作为 symbol 写入 trades/peak_prices/shadow_state 表，导致面板显示错误交易和持仓
- **修复**: 
  - `engine.py`: peak_prices 加载时过滤非 universe symbol
  - `app.py`: api_trades 过滤 `symbol IN ('BTC','HYPE','ZEC')`
  - DB 清理: 删除所有 `symbol='equity'` 的 trades 和 shadow_state 记录

### 坑点 10：sync_dashboard_state() 不能双写
- **避坑**：`sync_dashboard_state()` 只能在 `run()` 循环中调用一次，不能在 `run_cycle()` 末尾也调用
- **历史教训**: 旧代码在 `run_cycle()` 末尾和 `run()` 循环各调一次，每周期双写 equity/shadow_positions/shadow_state 表

### 坑点 11：last_signal_hour 必须在订单成交后才保存 (P1-F)
- **避坑**：`_save_last_signal_hour()` **必须在订单 FILLED 之后**调用，不能在去重检查通过后就预存
- **原因**：如果预存后下单失败（风控拒绝、交易所报错、余额不足），信号锁已写入，本 6H 周期内无法重试
- **正确逻辑**：用 `_pending_signal_symbols` 集合暂存通过去重的 symbol，在 `order.status == FILLED` 后才 `_save_last_signal_hour`

### 坑点 12：check_exits 必须独立 try/except (P1-C)
- **避坑**：`check_exits()` **必须与 `run_cycle()` 在不同的 try/except 块中**，确保 `run_cycle()` 抛异常时 `check_exits()` 仍执行
- **原因**：如果两者在同一个 try 块内，`run_cycle()` 异常会导致 `check_exits()` 被跳过，持仓的 TP/SL/Trail 无人监控
- **正确逻辑**：`run_cycle()` 独立 try/except + `check_exits()` 独立 try/except + `sync_dashboard_state()` 独立 try/except

---

## 🛠️ 运维与诊断工具箱 (Standard Command Chest)

当用户提出质疑或系统发生任何异样时，**依次执行以下 4 个标准脚本**：

1. **本地与云端代码 MD5 一致性校验**：
   ```powershell
   python d:\XNLH\quant\scripts\verify_local_cloud_md5.py
   ```
2. **OI 数据正确性检查** (新增, 必跑！)：
   ```powershell
   cd d:\XNLH\quant; python validation\check_oi_values.py
   ```
3. **5-Gate 因子验证** (新增)：
   ```powershell
   cd d:\XNLH\quant; python validation\run_factor_validation.py
   ```
4. **9-Gate 回测审计** (新增)：
   ```powershell
   cd d:\XNLH\quant; python validation\strategy\run_all.py
   ```
5. **云端系统全量死角与服务审计**：
   ```powershell
   ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "/opt/xnlh/.venv/bin/python /opt/xnlh/scripts/full_system_audit.py"
   ```
6. **回测与实盘信号镜像比对**：
   ```powershell
   cd d:\XNLH\quant; python validation\verify_btc_signal.py
   ```

---

## 🏢 Agent Hub 岗位职责与代际接棒

你当前作为 **`QUANT_ANALYST` (量化分析师兼系统守护者)** 岗位的接棒 Agent，在每次对话轮次或处理任务时：
- 请使用 `python agent_hub_cli.py heartbeat --agent-id <YOUR_AGENT_ID>` 记录上下文健康度；
- 在进行重大重构或即将达到对话上限时，运行 `python agent_hub_cli.py retire --agent-id <YOUR_AGENT_ID>` 自动将本指南和最新的活动任务无缝移交给下一代 Agent！

**死守上述规则，保持绝对客观、真实、严谨！**

---

## 📉 回测七坑与 v1.2 方法论修复 (2026-08, 接棒必读)

> **背景**: 2026-08 审计发现回测系统存在系统性乐观偏差，是历史上"回测胜率 70.7% vs 实盘 31%"同类问题的根源。以下修复已落地，**任何新因子/新策略验证必须使用 v1.2 口径**，禁止回退旧参数。

### 已修复的七个致命陷阱

| # | 陷阱 | 旧口径 (乐观) | v1.2 口径 (已落地) |
|---|------|--------------|-------------------|
| 1 | `max_hold` 单位错配 | 24 根 6H bar = **144h** | `max_hold_hours=24` → 4 根 bar，与实盘一致 |
| 2 | 费率按 Maker 计 | 双边 0.02% | taker 0.05% / maker 0.02% 分腿 (SL/超时/信号出场=taker, TP=maker) |
| 3 | 资金费缺失 | 0 | `funding_rate_per_8h=0.0001` 保守不利假设 (待接入真实历史数据) |
| 4 | 权益只在平仓跳变 | MDD 低估、Sharpe 虚高 | 逐 bar 盯市权益 + 真·双轨对账 (flat bar 收敛 <0.5%) |
| 5 | WF 不做优化 | IS 段仅作 warmup | IS 网格寻优 → OOS 应用 + IS→OOS 衰减追踪 |
| 6 | 信号三份实现分叉 | 回测分位窗口排除当前 bar | 统一调用 `trading/signal_builder.build_signal` (与实盘 rolling 含当前 bar 一致) |
| 7 | Gate 门槛失效 | Gate4/7 同义反复恒过、Gate9 std<2 恒过 | 独立重算对账、所有扰动组 PF>1 且 Sharpe>0、最小交易数≥100 |

### 铁律补充 (回测侧)

1. **绩效数字必须标注方法论版本**：引用任何回测结论时注明 `v1.2` 或旧版；旧版数字一律不得作为实盘决策依据。
2. **新增因子必须过 `validation/pipeline.py` 全部 5 Gate** (含真 WF-O)，且 OOS 交易数 ≥ 100。
3. **`walk_forward(signal_func)` 会自动跑因果性探针**——篡改尾部数据前部信号变化即判定前视函数，结果作废。
4. **组合级结论必须用 `backtest/portfolio_engine.py`** (三标的共享保证金 + 扫尾仓 + kill switch)，单币回测不得外推为组合绩效。
5. 修复前后对照存档在 `docs/backtest_methodology_v1.2.md`；守护测试在 `tests/test_backtest_fixes.py` (CI 必跑)。

**注意**: v1.2 口径下绩效数字会显著低于旧版——这是挤掉虚高，不是修复引入的错误。
