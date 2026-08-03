# XNLH AlphaOS 量化系统补充说明书 (System Operation Manual)

> 文档版本：V13.0 (2026-08-04 V13修复: sync_dashboard_state双写/乱码注释修复/信号去重逻辑/日志合理化/面板显示修复)  
> 适用于：实盘运行期、日常运维、全量回测与多 Agent 协作  
> 运行环境：Windows Local / Linux Cloud VPS (单进程独占锁)

---

## 一、 系统架构与日常运维规范 (System Architecture)

### 1. 强进程安全锁 (Single Instance Process Lock)
- **独占文件锁**：实盘引擎（`quant/run_real.py`）与 Shadow 引擎（`quant/run_shadow.py`）最前端包含文件锁机制（`real_engine.lock` / `shadow_engine.lock`），从根源杜绝多进程并发开仓或重复挂单。
- **时区统一**：系统内部数据库、日志、信号计算与消息路由 **100% 统一为标准 UTC 时间**。
- **日常运维检查**：
  * 打开 Dashboard 看板：`http://43.160.193.84:5002`；
  * 检查状态栏显示 `REAL ENGINE` 绿灯即正常；
  * 查看 `DRAWDOWN` bar 确认回撤在 10% 安全线以内。
  * **OI 数据健康检查**: `python validation/check_oi_values.py` 确认 oi_value/oi ratio 合理。

### 2. 当前运行模式：实盘 (Real)

```
服务器: 43.160.193.84 (ubuntu user, SSH key: ~/.ssh/xnlh-new)
systemd 服务:
  xnlh-real       实盘交易引擎 (每10秒轮询)
  xnlh-data       数据采集 (每5分钟)
  xnlh-dashboard  Web面板 (端口5002)
  dca             DCA定投 (暂停)

实盘配置:
  交易所: Binance Futures (1x杠杆, 全仓模式)
  因子: oiv_chg_6h (OI 6小时变化率)
  Universe: BTC, HYPE, ZEC
  信号: 20%分位阈值 (80th=LONG, 20th=SHORT)
  出场: TP=5%, Trail=4%, SL=5%, MaxHold=24h
  起始资金: 547.4 USDT (2026-08-02 上线)
```

### 3. 日志路径

| 日志 | 路径 |
|------|------|
| 交易引擎 | `/opt/xnlh/data/logs/trading.log` |
| 面板 | `/opt/xnlh/data/logs/dashboard.log` |
| 数据采集 | `/opt/xnlh/data/logs/datacollect.log` |
| 备份 | `/opt/xnlh/data/logs/backup.log` |

---

## 二、 核心交易参数与风控硬指标 (Core Parameters & Risk Limits)

| 配置维度 | 参数规格 | 说明 |
| :--- | :--- | :--- |
| **交易标的与权重** | `BTC: 30.0%`, `HYPE: 33.4%`, `ZEC: 36.6%` | 6H K 线周期，持仓量（OI）因子驱动 |
| **固定止损** | `fixed_sl = 0.05` (5%) | 极端行情硬熔断兜底 |
| **移动止损** | `trailing_sl = 0.04` (4%) | 从高点回撤 4% 锁住浮盈 |
| **目标止盈** | `take_profit = 0.05` (5%) | 主力核心利润驱动器 |
| **交易成本** | `fee = 0.0005`, `slippage = 0.0001` | 双边 0.05% Taker + 0.01% 滑点 |
| **最大回撤** | `10%` | 超过触发 Kill Switch 自动停机 |
| **最大日亏** | `5%` | 超过触发 Kill Switch |
| **冷却期** | `12 小时` | 熔断后自动冷却 12h 复位 |

### 面板回撤计算逻辑 (2026-08-02 修正)

```
INITIAL_CAPITAL = 547.4  (实盘起始资金, 固定常量)
current_equity = equity 表最新记录 (由引擎每10秒更新, 含已实现+未实现盈亏)
display_peak = max(INITIAL_CAPITAL, current_equity)
drawdown_pct = (display_peak - current_equity) / display_peak
```

- 当前权益低于 547.4 时，回撤 = (547.4 - current) / 547.4
- 当前权益高于 547.4 时，回撤 = 0（创新高不回撤）

---

## 三、 标准化回测 CLI 与零缺陷回测引擎 (Backtest CLI & Engine)

### 1. 通用回测工具 (`backtest_cli.py`)
```bash
# 2026年 1-7 月全量复利与每月独立对账
python backtest_cli.py --start 2026-01-01 --end 2026-07-31 --mode both --by-symbol

# 14 个月跨年全量对账 (2025.06 - 2026.07)
python backtest_cli.py --start 2025-06-01 --end 2026-07-31 --mode both

# 打印每一笔交易明细
python backtest_cli.py --start 2026-07-24 --end 2026-07-31 --verbose
```

### 2. 14 个月全量回测真实数据 (2025.06.01 ~ 2026.07.31, ZEC修复后)
- **初始本金**：$547.00 USDT
- **14 个月复利终值**：**$173,434.97 USDT** (**+31,606.58%** 账户总增值)
- **总交易笔数**：`1,178 笔`
- **整体胜率**：`70.7%` (833 胜 / 345 负)
- **最大回撤**：~19% ($207,994 → ~$168K, 2026-06~07)
- **注**: 旧版回测($283K)因 OI 数据 bug (ZEC oi/oi_value 互换) 和滑点模型不真实已废弃
- **Per-Symbol**: BTC +162% (WR 71.5%), HYPE +2,235% (WR 71.2%), ZEC +406% (WR 66.8%)

### 2b. 延长回测 (2025.06.01 ~ 2026.08.03, 含修复后数据)
- **终值**：$169,164.17 (+30,825.81%)
- **7月**：-5.56% (101笔, 胜率 45.0%)
- **8月3天**：-2.66% (10笔, 胜率 20.0%)
- **结论**：7-8月回撤在数据修复后依然存在，策略本身在该阶段回撤

### 3. 信号物理同源
- 回测引擎 (`backtest/engine.py`) 与实盘引擎 (`trading/alpha_engine.py`) 共享同一个 `build_signal()` 函数
- 物理位置：`trading/signal_builder.py`
- 严禁在别处写独立的分位数或重采样逻辑

### 3b. 验证体系状态 (2026-08-03 重建)
- **5-Gate 因子验证**: `validation/run_factor_validation.py` — 参数已与实盘同步
- **9-Gate 回测审计**: `validation/strategy/run_all.py` — 8/9 通过 (Gate 9 参数敏感性)
- **T-Gate 引擎验证**: `validation/trading/run_all.py` — T4/T6/T8 已实现
- **数据源**: 全部使用 `alpha_os.db` (与实盘同源)
- **5-Gate 结果**: BTC REJECT(4/5, Gate2不单调), HYPE PROCEED(5/5), ZEC PROCEED(5/5)

---

## 四、 信号生成时序 (Signal Generation Timeline)

### 6H K线节点
```
UTC 00:00, 06:00, 12:00, 18:00 (北京 08:00, 14:00, 20:00, 02:00)
```

### 信号生成流程
1. 引擎每 10 秒执行 `run_cycle()`
2. Alpha Engine 从 `alpha_os.db` 读取 1H OHLCV + OI 数据
3. 调用 `build_signal()` 重采样为 6H，**丢弃未闭合的当前 bar**
4. 用已闭合的上一根 6H bar 计算因子值和分位数
5. 如果因子值触及 20%/80% 分位阈值 -> 生成 LONG/SHORT 信号
6. 信号去重锁: `shadow_state.last_signal_hour_{SYMBOL}` 确保**每个标的**在每个 6H 周期只开仓一次 (per-symbol)

### 关键时间线 (以 UTC 12:00 为例)
```
UTC 12:00  →  06:00-12:00 这根 6H bar 闭合
UTC ~12:05 →  数据采集器拉取 11:00 的小时 bar
UTC ~12:10 →  交易引擎轮询时拿到新数据, 重算信号
             →  如果触及阈值 -> 自动开仓
             →  如果没触及 -> FLAT, 继续等下一节点
```

---

## 五、 多 Agent 无限轮换与交接架构 (`agent_hub/`)

```
quant/agent_hub/
├── db.py          # 持久化表: agents, tasks, messages, archives
├── registry.py    # Agent注册表与任务分配 API
├── bus.py         # 点对点通信消息总线
├── handoff.py     # 岗位交接手册 Markdown 自动生成器
├── lifecycle.py   # 上下文监控、旧 Agent 归档退休与新 Agent 接手
└── HANDOFF_GUIDE.md  # Agent 接管指南与防呆手册
```

- **工作流**：当 Agent 上下文压缩计满 30 次时，自动触发交接流程
- **交接文档**：`docs/handoffs/<role_id>_Gen<N>_to_Gen<N+1>.md`
- **当前交接文档**：`docs/handoffs/QUANT_ANALYST_Gen3_to_Gen4.md` (2026-08-03)

---

## 六、 面板代码部署路径 (重要!)

```
面板服务配置: /etc/systemd/system/xnlh-dashboard.service
ExecStart: /opt/xnlh/.venv/bin/python -u /opt/xnlh/dashboard/app.py

代码同步时必须同时更新两个位置:
  /opt/xnlh/dashboard/app.py         <- 服务实际加载的路径
  /opt/xnlh/quant/dashboard/app.py   <- Git 仓库路径

修改代码后必须:
  1. rm -rf /opt/xnlh/dashboard/__pycache__
  2. sudo systemctl restart xnlh-dashboard
  3. 验证: curl -s http://localhost:5002/api/risk_status -u <ADMIN_USER>:<ADMIN_PASS>
```

---

## 七、 标准诊断命令

```bash
# 查看实盘引擎日志
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "tail -30 /opt/xnlh/data/logs/trading.log"

# 查看服务状态
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "systemctl is-active xnlh-real xnlh-data xnlh-dashboard"

# 查看信号锁状态 (per-symbol)
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"SELECT key,value FROM shadow_state WHERE key LIKE 'last_signal_hour_%';\""

# 查看当前权益
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1;\""

# 查看风险状态 API (凭证在服务器 .env 文件中, 切勿硬编码)
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "curl -s http://localhost:5002/api/risk_status -u \$(grep ADMIN_USER /opt/xnlh/.env | cut -d= -f2):\$(grep ADMIN_PASS /opt/xnlh/.env | cut -d= -f2)"

# 查看仓位监控 API
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "curl -s http://localhost:5002/api/position_monitor -u \$(grep ADMIN_USER /opt/xnlh/.env | cut -d= -f2):\$(grep ADMIN_PASS /opt/xnlh/.env | cut -d= -f2)"
```

---

## 八、 锁仓纪律与 SOP 规范 (Governance)

1. **拒绝短期过拟合**：实盘磨损期完全符合回测中的短时震荡分布，严禁在磨损期情绪化修改参数。
2. **两端平行**：任何代码修改必须先在本地完成测试，验证通过后再上传云端 VPS。
3. **禁止修改 archive 目录**。
4. **禁止跳过验证直接上线策略**。
5. **禁止事后加过滤器** — 必须作为新假设重新验证。
6. **禁止用 IC 正负判断交易方向** — 用分位收益曲线验证。

---

## 九、 已修复 Bug 清单 (截至 2026-08-04)

### V13 修复 (2026-08-04)

| # | Bug | 文件 | 问题 | 修复 |
|---|-----|------|------|------|
| **V13-1** | **sync_dashboard_state() 双写 DB** | `engine.py` | `run_cycle()` 末尾和 `run()` 循环各调一次 sync_dashboard_state(), 每周期双写 equity/shadow_positions/shadow_state 表 | 移除 `run_cycle()` 中的调用, 统一由 `run()` 循环调用 |
| **V13-2** | **乱码注释** | `engine.py` L480, `drawdown_monitor.py` L37 | 中文注释显示为 `???????` 乱码 | 修复为正常中文注释 |
| **P0-CRITICAL** | **信号去重逻辑错误** | `alpha_engine.py` + `engine.py` | 去重锁在 alpha_engine 中返回 None, 导致 FLAT 平仓信号被拦截, 持仓无法平仓 | 去重移到 engine.py 开仓环节, alpha_engine 永远返回真实信号 |
| **P0-15** | **FLAT 信号洪水** | `engine.py` | 每 10 秒写 FLAT 信号到 DB, signals 表暴涨 | DB 级去重, 同一 6H 周期只写一次 |
| **P0-20** | **面板信号去重** | `app.py` | 面板显示重复信号, 时间戳格式不统一 | 统一 UTC 归一化 + per-symbol per-6H 去重 |
| **P0-21** | **面板交易记录幻影** | `app.py` | 面板显示 'equity' 幻影交易和 reconciliation 记录 | 过滤非 universe 标的 + 过滤 RECON_ 记录 |
| **P0-22** | **面板权益排序错误** | `app.py` | equity 表 ts 列混合时区格式, 字符串排序错误 | 改用 rowid 排序 |
| **P0-24** | **decision_log 刷屏** | `engine.py` | 每 10 秒写 decision_log, 包括 "Already LONG, skipping" 也写 | 决策日志延迟到实际下单时记录 |
| **P0-25** | **event_log signal_generated 刷屏** | `engine.py` | 信号每 10 秒写 event_log | 6H 去重, 每个 symbol 每 6H 只写一条 |
| **capital_updated** | **保持每 10 秒记录** | `engine.py` | 用户要求随时变动资金记录 | 保持原样, 每 10 秒写入 event_log |

### V12 修复 (2026-08-04)

| # | Bug | 文件 | 问题 | 修复 |
|---|-----|------|------|------|
| **ORD-1** | **TP订单重提交死循环** | `engine.py` | **`_verify_stop_orders` 只查 STOP_MARKET 单(params={'stop':True}), TP是 LIMIT 单不在结果中, 导致每10秒检测TP"消失"并重提交, 交易所ReduceOnly拒绝, 无限循环** | **同时查 stop orders 和 regular orders, 合并 ID 集合检查; 添加交易所→本地DB同步逻辑** |
| **ORD-2** | **CCXT type 大小写** | `engine.py` + `exchange.py` | **代码用 `o.get('type')=='LIMIT'` 但 CCXT 返回小写 `'limit'`, 导致 TP 检测和取消逻辑全部失效** | **统一用 `str(o.get('type','')).lower()=='limit'` 大小写无关比较** |
| **ORD-3** | **SL存在时跳过TP提交** | `engine.py` | **`_submit_stop_orders_for_existing_positions` 有任何止损单就跳过整个标的, TP不会被补交** | **改为逐类型(SL/TP)分别检查交易所是否存在, 只提交缺失的** |
| **ORD-4** | **启动对账只查STOP不查LIMIT** | `engine.py` | **`_reconcile_stop_orders_on_startup` 只通过 `params={'stop':True}` 查条件单, TP(LIMIT)不在结果中 → 每次重启都误删TP本地记录** | **同时查 stop + regular orders, 合并 ID 集合检查** |
| **ORD-5** | **cancel_order_by_id 不支持STOP_MARKET** | `exchange.py` | **`cancel_order_by_id` 不传 `params={'stop':True}`, 无法取消 STOP_MARKET 条件单** | **先尝试常规取消, 失败后尝试 stop params** |
| **ORD-6** | **cancel_order 同样不支持STOP** | `exchange.py` | **`cancel_order(Order)` 方法同样不处理 STOP_MARKET** | **同上, 先常规后 stop** |
| **TIMEZONE-1** | **kill switch stopped_at 时区** | `drawdown_monitor.py` | **`_load_state` 中 `datetime.fromisoformat()` 可能返回 naive datetime, 与 `datetime.now(timezone.utc)` 相减抛 TypeError, 熔断冷却期自动复位失败** | **naive datetime 补 `replace(tzinfo=timezone.utc)`** |
| **SQL-1** | **面板 SQL 注入风险** | `dashboard/app.py` | **5处使用 f-string 拼接 SQL, 虽然输入来自交易所而非用户, 但仍是安全隐患** | **全部改为参数化查询** |
| **HEALTH-1** | **Data=WARNING 假阳性** | `health.py` | **`datetime.now(timezone.utc)` (aware) 与 `datetime.fromisoformat()` (naive) 相减抛 TypeError, 被 catch 后标记 STALE** | **naive datetime 补 `replace(tzinfo=timezone.utc)`** |
| **OI-1** | **oi_value 存代币数量** | `live_data.py` | **7/12起 CCXT openInterestValue 字段返回代币数量而非 USDT价值, 导致因子输入完全错误** | **增加 oi_val<=0 校验; signal_builder 加 o6>0 过滤; 服务器数据已修复** |
| **OI-2** | **ZEC oi/oi_value 互换** | `alpha_os.db` | **ZEC 7/13之前 28,381行 oi和oi_value列写反, ratio<0.01** | **SQL swap 修复, 二次修复18行残留, 全部验证通过** |
| **VAL-1** | **验证参数不一致** | `pipeline.py` + `run_all.py` | **验证系统 lookback/threshold/TP/SL 与实盘不一致, 数据源用 binance_metrics.db 而非 alpha_os.db** | **全部同步至 strategy_config.py v1.1, 数据源统一为 alpha_os.db** |
| **VAL-2** | **验证门空壳** | `trading/run_all.py` | **T4/T6/T8 验证门只有函数名, 无实际逻辑** | **实现 T4(回放)/T6(崩溃恢复)/T8(Shadow一致性)** |
| **RISK-1** | **实盘无SL/TP后备** | `risk.py` | **real/paper模式只检查trailing_sl和timeout, fixed_sl/tp完全依赖交易所条件单, 无后备** | **新增引擎级fixed_sl和take_profit后备检查, 交易所条件单失效时兜底** |
| **P1-7** | **entry_time 时区错误** | `engine.py` | **entry_time为CCXT毫秒时间戳时, fallback用datetime.now()(无时区), 在UTC+8服务器产生北京时间, 导致entry_time比exit_time晚8h** | **增加int/float处理(毫秒→UTC), 所有datetime.now()统一为datetime.now(timezone.utc)** |
| **RISK-2** | **get_positions API失败返回{}非None** | `exchange.py` | **API异常时返回空dict而非None, 引擎`if positions is None`保护失效→空仓误判→撤销所有SL/TP→重复开仓** | **返回None使引擎abort保护生效** |
| **RISK-3** | **重启覆盖peak_equity** | `engine.py` | **启动时用当前余额直接覆盖已从DB恢复的peak_equity→10%回撤熔断永远不可能跨重启触发** | **改用`max(已恢复值, 当前余额)`** |
| **RISK-4** | **熔断冷却被绕过** | `drawdown_monitor.py` | **`elif not should_stop and self.is_stopped: reset()`——权益短暂反弹即自动恢复交易, 12h冷却形同虚设** | **删除elif分支, 熔断只能通过冷却计时器或手动reset()复位** |
| **RISK-5** | **real模式不恢复peak_prices** | `engine.py` | **peak_prices恢复逻辑只在shadow分支, real/paper重启后trailing peak退化为入场价→移动止损被实质性放宽** | **恢复逻辑提到if/else外, 所有模式都执行** |
| **RECON-1** | **启动对账按PnL=0平账** | `engine.py` | **本地有记录但交易所无仓位时直接写`exit_price=entry_price`(PnL=0), 真实亏损被记为0→胜率/盈亏统计失真** | **改为先从交易所获取真实成交价, 获取不到标记pending_reconciliation** |
| **RECON-2** | **对账去重死代码** | `engine.py` | **事件data不含exchange_trade_id, `data LIKE '%exchange_trade_id%'`去重永不生效** | **在事件data中加入exchange_trade_id字段** |
| **CONFIG-1** | **策略配置版本陷阱** | `strategy_config.py` | **`_ensure_current_version`只在版本号不存在时INSERT, 改参数不升版本号→DB旧配置不更新→参数修改静默不生效** | **用MD5 hash比较配置内容, 内容变化时UPDATE** |
| **UTC-1** | **models.py全用naive datetime** | `models.py` | **AlphaSignal/PortfolioTarget/TradeIntent/Order的timestamp/created_at用`datetime.now`(naive本地时间)→多处aware-naive相减崩溃** | **全部改为`datetime.now(timezone.utc)`** |
| **UTC-2** | **health.py order_time时区崩溃** | `health.py` | **`datetime.fromisoformat(ts)`返回naive, 与`datetime.now(timezone.utc)`相减抛TypeError→订单执行监控不工作** | **naive时补`replace(tzinfo=timezone.utc)`** |
| **UTC-3** | **strategy_config.py naive datetime** | `strategy_config.py` | **StrategyVersion.created_at用`datetime.now`(naive)** | **改为`datetime.now(timezone.utc)`** |
| **SHADOW-1** | **shadow capital未float转型** | `shadow_exchange.py` | **`shadow_state.value`是TEXT列, 读出为str→`balance['free']/['total']`变成str→`str+int`抛TypeError** | **`float(row[0])`转型** |
| **SHADOW-2** | **shadow free=total不扣保证金** | `shadow_exchange.py` | **带仓重启后free被高估(持仓价值双计)→权益虚增、sizing失真** | **`free = total - sum(持仓占用保证金)`** |
| **CODE-1** | **.seconds跨天边界错误** | `engine.py` | **用`.seconds`而非`.total_seconds()`, 跨天边界语义错误** | **改为`.total_seconds()`** |
| **CODE-2** | **顶格续行误导** | `engine.py` | **2处参数续行顶格写在第0列, 极具误导性** | **修正缩进对齐** |
| P0-13 | 信号时间戳去重 | `signal_builder.py` | OHLCV 与 OI 表时间戳格式不一 | 双格式时间戳去重后 inner join |
| P0-24 | FLAT 信号洪水 | `engine.py` | 每10秒写 FLAT, signals表暴涨 | DB级去重, 同一6H周期只写一次 |
| BUG-4 | 信号锁全局拦截 | `alpha_engine.py` + `engine.py` | `last_signal_hour` 全局key误拦 | 改为 per-symbol key |
| P0-2 | fee_total 口径错误 | `engine.py` | 只记exit fee, PnL扣双边 | 改为 `fee_total=fee_total` |
| P1-4 | log_trade 时区崩溃 | `monitor.py` | 字符串直接 `.replace()` 崩 | `isinstance(str)` 检查 |
| P1-5 | get_positions 缺 entry_time | `exchange.py` + `risk.py` | CCXT position 无 entry_time | 增加 entry_time 字段 |
| P1-6 | hold_hours 时区错误 | `engine.py` (3处) | naive datetime 与 UTC 相减异常 | 统一 `datetime.now(timezone.utc)` |
| K线片段化 | OHLCV INSERT OR IGNORE | `live_data.py` | 只存前5分钟价格 | 改为 `INSERT OR REPLACE` |
| 对账误拦 | reconciliation signal_period | `engine.py` | 对账阻塞正常信号 | 从实际开仓时间计算 |
| 面板信号偏差 | 未闭合 bar 过滤 | `app.py` | 面板取未闭合bar | 增加 bar 闭合过滤 |
| TS-01~04 | 面板时间戳/SQL/RECON | `app.py` | 多个面板数据问题 | 统一UTC/SQL列名/RECON过滤 |

---

> **结语**：守住纪律，信任概率，把时间还给自己。
