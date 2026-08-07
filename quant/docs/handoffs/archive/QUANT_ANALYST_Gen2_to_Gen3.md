# QUANT_ANALYST Gen2 → Gen3 交接文档

> 生成时间: 2026-08-03 UTC  
> 交接原因: 全量代码审理完成，修复 6 个 Bug，系统进入干净观察期

---

## 一、本次会话完成的工作

### 全量代码审理 (9 个模块)

| 模块 | 文件 | 行数 | 状态 |
|------|------|------|------|
| 交易引擎 | `trading/engine.py` | 1644 | ✅ 审理完毕，修复 4 个 Bug |
| 信号引擎 | `trading/alpha_engine.py` | 114 | ✅ 审理完毕，修复 1 个 Bug |
| 信号构建 | `trading/signal_builder.py` | 60 | ✅ 审理完毕，无问题 |
| 风控 | `trading/risk.py` | 183 | ✅ 审理完毕，修复 1 个 Bug |
| 交易所适配 | `trading/exchange.py` | 494 | ✅ 审理完毕，修复 1 个 Bug |
| 监控日志 | `trading/monitor.py` | 331 | ✅ 审理完毕，修复 1 个 Bug |
| 数据采集 | `alpha_os/live_data.py` | 313 | ✅ 审理完毕，已修复 (上一会话) |
| 回测引擎 | `backtest/engine.py` + `backtest_cli.py` | 922+312 | ✅ 审理完毕，无问题 |
| 面板 | `dashboard/app.py` | ~880 | ✅ 审理完毕，已修复 (上一会话) |

### 修复的 Bug 清单

#### P0 — 资金安全/信号正确性

1. **BUG-4: 信号锁全局拦截** (最严重)
   - **文件**: `alpha_engine.py` + `engine.py`
   - **问题**: `last_signal_hour` 是全局 key (`shadow_state.last_signal_hour`)，不区分 symbol。HYPE 先开仓设了锁后，ZEC 在同一 6H 周期检查时也被拦住。
   - **影响**: 导致赚钱的 ZEC SHORT 信号被拦截（本可盈利 ~2%）
   - **修复**: 改为 per-symbol key: `last_signal_hour_{SYMBOL}`
   - **涉及函数**: `_load_last_signal_hour()`, `_save_last_signal_hour()`, `run_cycle()`, `AlphaEngine._compute_signal()`

2. **P0-2: fee_total 口径错误**
   - **文件**: `engine.py` `_execute_exit()`
   - **问题**: `fee_total=exit_order.fee` 只记录了 exit 单边手续费，但 PnL 计算时扣了双边（entry + exit）
   - **影响**: 面板和日报显示的 fee 不准确，实际 PnL 影响微小
   - **修复**: 改为 `fee_total=fee_total`（已计算好的双边总和）

#### P1 — 健壮性

3. **P1-4: log_trade 时区崩溃**
   - **文件**: `monitor.py` `log_trade()`
   - **问题**: `trade.entry_time.replace(tzinfo=...)` 如果 entry_time 是字符串会抛 AttributeError
   - **修复**: 增加 `isinstance(str)` 检查，先 `fromisoformat` 转换

4. **P1-5: get_positions 缺 entry_time**
   - **文件**: `exchange.py` + `risk.py`
   - **问题**: CCXT `fetch_positions()` 返回的 position dict 没有 `entry_time`，timeout 检查只靠 DB 查（可能失败）
   - **修复**: `get_positions` 增加 `entry_time` 字段（从 CCXT `timestamp` 取）；`risk.py` 增加 `int/float` 毫秒时间戳处理

5. **P1-6: hold_hours 时区错误** (3 处)
   - **文件**: `engine.py`
   - **问题**: `datetime.now()` 返回 naive datetime，与 UTC datetime 相减会抛 TypeError
   - **修复**: 统一为 `datetime.now(timezone.utc)` + 安全转换函数

---

## 二、当前系统状态

### 实盘运行
- **引擎**: `xnlh-real` (systemd, 每 10 秒轮询)
- **模式**: Real (Binance Futures, 1x 杠杆, 全仓)
- **因子**: `oiv_chg_6h` (OI 6小时变化率, 20% 分位阈值)
- **Universe**: BTC, HYPE, ZEC
- **出场**: TP=5%, Trail=4%, SL=5%, MaxHold=24h
- **起始资金**: 547.4 USDT (2026-08-02)

### 代码部署状态
- **本地**: 所有修复已在 `d:\XNLH\quant\trading\` 完成
- **服务器**: **尚未部署** — 需要 SCP 上传后重启 `xnlh-real`
- **关键变更文件**:
  - `trading/alpha_engine.py` — per-symbol 信号锁
  - `trading/engine.py` — per-symbol 信号锁 + fee_total + hold_hours
  - `trading/risk.py` — int/float 时间戳处理
  - `trading/exchange.py` — get_positions 增加 entry_time
  - `trading/monitor.py` — log_trade 安全时区处理
  - `scripts/clear_signal_lock.py` — 更新清理脚本

### 部署步骤
```bash
# 1. 本地确认无 linter 错误
# 2. SCP 上传
scp -i ~/.ssh/xnlh-new quant/trading/alpha_engine.py ubuntu@43.160.193.84:/opt/xnlh/trading/
scp -i ~/.ssh/xnlh-new quant/trading/engine.py ubuntu@43.160.193.84:/opt/xnlh/trading/
scp -i ~/.ssh/xnlh-new quant/trading/risk.py ubuntu@43.160.193.84:/opt/xnlh/trading/
scp -i ~/.ssh/xnlh-new quant/trading/exchange.py ubuntu@43.160.193.84:/opt/xnlh/trading/
scp -i ~/.ssh/xnlh-new quant/trading/monitor.py ubuntu@43.160.193.84:/opt/xnlh/trading/

# 3. 清理旧的信号锁 (旧的全局 key)
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"DELETE FROM shadow_state WHERE key='last_signal_hour';\""

# 4. 重启引擎
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sudo systemctl restart xnlh-real"

# 5. 验证
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "systemctl is-active xnlh-real"
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "tail -20 /opt/xnlh/data/logs/trading.log"
```

---

## 三、审理中发现但未修复的问题 (低优先级)

### P2 — 代码质量 (不影响正确性)

1. **`monitor.py` 每个 log 方法开关一次 SQLite 连接** — 高频调用时性能差。建议未来改为连接池或批量写入。
2. **Shadow 模式 trailing 与回测不一致** — Shadow 用实时价格更新 peak，回测用 `prev_h`/`prev_l`。Shadow 已停用，不影响实盘。
3. **`run_cycle` 中有两套平仓逻辑** — FLAT 信号平仓和 `_execute_exit` 逻辑重复但不完全一致。建议未来统一。

### 已知差异 (设计内)

4. **回测 SL/TP 用 bar 数据，实盘用交易所条件单** — 这是设计决策，不是 bug。回测检查 `l <= stop_price`，实盘靠交易所 STOP_MARKET 单。差异在于回测可能有 gap fill，实盘条件单也有 gap 风险但执行机制不同。
5. **回测 trailing 用 `prev_h`/`prev_l`，实盘用 6H bar 的 `high`/`low`** — 逻辑等价（都是用已闭合 bar 的极值），数据源相同。

---

## 四、关键架构知识

### 信号生成管道 (物理同源)
```
alpha_os.db (1H OHLCV + OI)
    ↓
signal_builder.build_signal()  ← 唯一入口, 回测+实盘共享
    ↓
6H resample → pct_change → rolling quantile → signal
    ↓
alpha_engine._compute_signal()  ← 去掉未闭合 bar
    ↓
per-symbol 去重锁检查 (trades + shadow_state)
    ↓
AlphaSignal (LONG/SHORT/FLAT)
```

### 信号去重锁 (双层保护)
1. **第一层**: `trades` 表查询 — 同一 symbol + signal_period 不能有非 reconciliation 的开仓记录
2. **第二层**: `shadow_state.last_signal_hour_{SYMBOL}` — 防止引擎在写入 trade 记录前崩溃重启后补仓

### 出场机制 (实盘)
- **TP/SL**: 交易所条件单 (STOP_MARKET + LIMIT reduceOnly)
- **Trailing**: 引擎在 6H bar 闭合时更新 peak，`risk.py` 检查回撤
- **Timeout**: 引擎从 DB 查 entry_time，`risk.py` 检查持仓时长
- **外部平仓对账**: `check_exits()` 检测仓位消失 → `_reconcile_external_exit()` 从交易所拉 trade 记录

---

## 五、下一步建议

1. **立即部署** — 将修复后的代码 SCP 到服务器并重启 `xnlh-real`
2. **观察 UTC 06:00 信号窗口** — 验证 per-symbol 信号锁是否正常工作
3. **观察 1-2 周** — 确认实盘信号与回测信号匹配率
4. **匹配 → 增加资金；不匹配 → 暂停排查**

---

## 六、维护上下文

- **CLAUDE.md**: 已更新信号去重锁描述为 per-symbol
- **SYSTEM_MANUAL.md**: 已更新至 V9.0，加入全部新修复的 Bug
- **clear_signal_lock.py**: 已更新为清理 per-symbol key
- **记忆**: 需要更新 per-symbol 信号锁的信息

---

> 守住纪律，信任概率。
