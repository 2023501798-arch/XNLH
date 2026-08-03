# QUANT_ANALYST Gen4 → Gen5 交接文档

> 生成时间: 2026-08-04 UTC
> 交接原因: V13 修复 + 全面系统审计完成 + 信号/日志/面板全面检修

---

## 一、本次会话完成的工作

### 1. V13 Bug 修复 (2个)

| # | Bug | 文件 | 问题 | 修复 |
|---|-----|------|------|------|
| V13-1 | sync_dashboard_state() 双写 DB | `engine.py` | `run_cycle()` 末尾和 `run()` 循环各调一次，每周期双写 equity/shadow_positions/shadow_state 表 | 移除 `run_cycle()` 中的调用，统一由 `run()` 循环调用 |
| V13-2 | 乱码注释 | `engine.py` L480, `drawdown_monitor.py` L37 | 中文注释显示为 `???????` 乱码 | 修复为正常中文注释 |

### 2. P0-CRITICAL 信号/日志/面板全面检修

本次会话解决了用户反馈的一系列信号显示和日志问题：

#### 2a. 信号去重逻辑重构 (P0-CRITICAL)
- **问题**: `alpha_engine.py` 中去重锁返回 `None`，导致 FLAT 平仓信号被拦截，BTC 多单在 FLAT 信号下仍不平仓
- **修复**: 
  - `alpha_engine.py` 永远返回真实信号 (LONG/SHORT/FLAT)，不做去重
  - 去重逻辑移到 `engine.py` 的开仓环节
  - 只拦 `symbol not in positions` 的全新开仓
  - 反转信号豁免去重（已平旧仓，必须开新仓）
  - 信号状态记录: EXECUTED / BLOCKED / HOLDING / REVERSAL

#### 2b. 日志合理化
- **signals 表**: 每个 symbol 每 6H 只写一条（带状态标记），不再每 10 秒刷屏
- **decision_log**: 只在实际下单时写入，不记 "Already LONG, skipping"
- **event_log.signal_generated**: 6H 去重
- **event_log.capital_updated**: 保持每 10 秒（用户明确要求随时变动）

#### 2c. 面板显示修复
- `app.py` `_get_signals_deduped()`: 时间戳 UTC 归一化 + per-symbol per-6H 去重
- `app.py` `api_trades`: 过滤非 universe 标的 + RECON_ 记录
- `app.py` `api_equity`: 改用 rowid 排序（ts 列混合时区格式）
- `app.py` `api_decisions`: 只返回实际下单的决策
- `monitor.py`: signals 表新增 `status` 列
- `terminal_v4.html`: 信号状态显示 + 决策日志过滤 + OI 柱状图修复

#### 2d. 幻影数据清除
- 删除所有 `symbol='equity'` 的 trades 和 shadow_state 记录
- `engine.py` peak_prices 加载时过滤非 universe symbol
- DB 清理脚本执行并验证

### 3. 全面系统审计 (9 大子系统)

| # | 子系统 | 结果 |
|---|--------|------|
| 1 | DB 完整性 | ✅ 无幻影数据，无孤儿 key |
| 2 | 持仓一致性 | ✅ DB vs 交易所一致 (HYPE long) |
| 3 | 信号流 | ✅ 6H 去重正确，状态标记正确 |
| 4 | 去重锁 | ✅ 状态正确，解锁时间表正确 |
| 5 | 交易台账 | ✅ 今日 +3.91 USDT (9 笔交易) |
| 6 | 事件日志 | ✅ signal_generated 已去重，capital_updated 保持 10s |
| 7 | 风控熔断 | ✅ Kill switch clear, 回撤 0.06%, 连亏 0 |
| 8 | Alpha 数据 | ✅ OHLCV + OI 全部新鲜，OI 值为正 |
| 9 | 交易所条件单 | ✅ HYPE SL + TP 均在挂 |

---

## 二、当前系统状态

### 实盘运行
- **引擎**: `xnlh-real` (systemd, 每 10 秒轮询) — ✅ active
- **数据采集**: `xnlh-data` (每 5 分钟) — ✅ active
- **面板**: `xnlh-dashboard` (端口 5002) — ✅ active
- **模式**: Real (Binance Futures, 1x 杠杆, 全仓)
- **因子**: `oiv_chg_6h` (OI 6小时变化率, 20% 分位阈值)
- **Universe**: BTC, HYPE, ZEC
- **起始资金**: 547.4 USDT (2026-08-02 上线)
- **当前权益**: ~531 USDT (回撤 ~3.0%)
- **Peak equity**: 532.54 USDT
- **Kill switch**: ACTIVE (clear) — 未触发
- **持仓**: HYPE long qty=3.25 entry=54.648 (SL=51.92, TP=57.38)

### 累计 Bug 修复
- **V11**: 11 个 (基础架构修复)
- **V12**: 14 个 (深度审计修复: API失败语义/熔断可靠性/peak_equity覆盖/UTC统一/配置版本检测/对账准确性)
- **V13**: 2 个 (sync_dashboard_state双写/乱码注释) + P0-CRITICAL 系列 (信号去重/日志合理化/面板显示)
- **总计**: 27 个

### shadow_state 当前状态
```
capital = 532.25
consecutive_losses = 0
kill_switch_stopped = 0
last_signal_hour_BTC = 2026-08-03-12
last_signal_hour_HYPE = 2026-08-03-18
last_signal_hour_ZEC = 2026-08-03-06
peak_HYPE = 54.87
peak_equity = 532.54
```

---

## 三、关键架构知识

### 信号去重逻辑（V13 修复后）
```
alpha_engine.py
  → 永远返回真实信号 (LONG/SHORT/FLAT)
  → 不做任何去重

engine.py run_cycle()
  → 1. 收到所有信号 (包括 FLAT)
  → 2. FLAT 信号: 如果有持仓 → 平仓 (不被去重)
  → 3. 反转信号: 如果持仓方向相反 → 原子平仓 + 开新仓 (豁免去重)
  → 4. 新开仓信号: 检查 _is_dedup_blocked()
     → 检查 trades 表: 当前 6H 周期是否已有交易
     → 检查 shadow_state: last_signal_hour_{SYMBOL} == 当前周期?
     → 被拦: 标记 BLOCKED, 不开仓
     → 通过: 保存 last_signal_hour, 开仓
  → 5. 信号日志: 6H 去重, 每个 symbol 每 6H 只写一条 (带状态)
```

### 日志写入规则
| 日志表 | 写入时机 | 去重规则 |
|--------|----------|----------|
| signals | 信号生成时 | per-symbol per-6H 一条 |
| decision_log | 实际下单时 | 只记 PASS + 有 order 的决策 |
| event_log.signal_generated | 信号生成时 | per-symbol per-6H 一条 |
| event_log.capital_updated | 每个周期 | 每 10 秒 (用户要求) |
| event_log.order_submitted | 下单时 | 每次下单 |
| event_log.position_opened | 开仓时 | 每次开仓 |
| event_log.position_closed | 平仓时 | 每次平仓 |

### 服务器文件路径映射
```
本地 d:\XNLH\quant\trading\engine.py
  → 服务器 /opt/xnlh/trading/engine.py (不是 /opt/xnlh/quant/trading/)

本地 d:\XNLH\quant\dashboard\app.py
  → 服务器 /opt/xnlh/dashboard/app.py (服务加载路径)
  → 服务器 /opt/xnlh/quant/dashboard/app.py (Git 仓库路径, 需同步)
```

---

## 四、未解决问题与下一步

### 高优先级
1. **Phase E 继续**: 实盘运行，监控每个 6H 信号窗口
   - 验证实盘信号与回测一致性
   - 关注: 开仓/TP/SL/Trail 是否正常触发

2. **BTC 是否应留在 Universe 中？** (从 Gen4 继承)
   - BTC Gate2 失败 (不单调, Qspread=2%)
   - 但回测中 BTC 仍盈利 (+162%)
   - **建议**: 不急于移除，先用正确数据观察 2-4 周

### 中优先级
3. **实盘 vs 回测信号匹配率** — 每个完整 6H 周期后比对
4. **Gate 9 参数敏感性** — Trailing SL 参数变化影响较大
5. **7-8月回撤原因** — 数据修复后仍存在，需分析

### 低优先级
6. **monitor.py 性能优化** — 每个 log 方法开关一次 SQLite 连接
7. **Shadow trailing 与回测不一致** — Shadow 已停用

---

## 五、给下任 Agent 的忠告

### 本次会话的核心教训

1. **去重锁不能拦平仓信号** — 这是最危险的 bug。去重锁的目的是防止同一周期重复开仓，绝不是阻止平仓。FLAT 信号必须畅通无阻地到达引擎的平仓逻辑。

2. **日志要分级** — 不是所有信息都值得每 10 秒写一次。信号 6H 才变一次，6H 写一条就够。但资金是实时变动的，用户要求随时看。

3. **面板必须与实盘一致** — 用户看不到代码，只看面板。面板上的信号、持仓、交易记录必须 100% 反映实盘状态。幻影数据、重复信号、错误排序都会让用户失去信任。

4. **用户要求的事情就是铁律** — `capital_updated` 每 10 秒记录，即使用户说"不要修复"，就保持原样。不要自作主张"优化"用户明确要求的行为。

### 操作红线
- ❌ **禁止** 修改 `capital_updated` 的写入频率（用户要求每 10 秒）
- ❌ **禁止** 在 `alpha_engine.py` 中做去重（去重在 `engine.py` 开仓环节）
- ❌ **禁止** 移除 BTC universe（违反"禁止事后加过滤器"）
- ✅ **必须** 修改代码后先本地测试，再 SCP 上传
- ✅ **必须** 服务器路径用 `/opt/xnlh/trading/` 而非 `/opt/xnlh/quant/trading/`

### 关键命令速查
```bash
# 查看实盘引擎状态
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "systemctl is-active xnlh-real xnlh-data xnlh-dashboard"

# 查看实盘日志
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "tail -50 /opt/xnlh/data/logs/trading.log"

# 查看信号锁状态
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"SELECT key,value FROM shadow_state WHERE key LIKE 'last_signal_hour_%'\""

# 查看当前权益和回撤
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1\""

# 上传修改到服务器 (注意路径!)
scp -i ~/.ssh/xnlh-new d:\XNLH\quant\trading\engine.py ubuntu@43.160.193.84:/opt/xnlh/trading/engine.py

# 重启实盘引擎
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sudo systemctl restart xnlh-real"

# 全量回测
cd d:\XNLH\quant; python backtest_cli.py --start 2025-06-01 --end 2026-07-31 --mode both
```

---

## 六、维护上下文

- **CLAUDE.md**: ✅ 已更新至 V13
- **SYSTEM_MANUAL.md**: ✅ 已更新至 V13.0
- **HANDOFF_GUIDE.md**: ✅ 已新增坑点 7-10
- **记忆**: ✅ 已更新

---

> 守住纪律，信任概率。去重只拦开仓不拦平仓，日志分级写入，面板必须与实盘一致。
