# 量化分析师 (QUANT_ANALYST) 岗位交接与延续手册 (Gen 1 -> Gen 2)

- **前任 Agent ID**: `QUANT_ANALYST_G1`
- **接棒代数**: Gen 2
- **交接生成时间**: 2026-08-02 22:00 UTC
- **交接原因**: 上下文压缩次数超限

---

## 1. 活跃进行中任务

### [P0] 实盘引擎运行监控
- **状态**: IN_PROGRESS
- **进展**: `xnlh-real` 服务已在服务器 (43.160.193.84) 上以 10 秒间隔稳定运行
- **当前权益**: 529.07 USDT (起始 547.40, 回撤 3.35%)
- **当前持仓**: ZEC LONG 0.411 @ 470.77 (开仓时间: 2026-08-02T21:39:01 UTC)
- **下一信号窗口**: UTC 00:00 (北京 08:00)
- **关键指标**: 61 笔已平仓交易, 29 胜 32 负, 胜率 47.5%, 已实现 PnL = -5.33 USDT

### [P1] 面板 DRAWDOWN 显示修正
- **状态**: COMPLETED (2026-08-02)
- **进展**: 已将 `INITIAL_CAPITAL = 547.4` 固定为实盘起始资金, 回撤计算改为 `max(547.4, current_equity)` 基准
- **验证**: API 返回 `drawdown_pct: 3.35%`, `peak_equity: 547.4`, `current_equity: 529.07`

### [P2] 信号日志时序对齐与面板审计
- **状态**: COMPLETED (2026-08-02)
- **进展**: 修复 5 个时序/数据交换问题: FLAT 信号洪水 (P0-24), 信号时间戳语义 (TS-01), 面板时间戳归一化 (TS-02), SQL 列名错误 (TS-03), RECON 交易过滤 (TS-04)
- **关键文件**: `engine.py`, `alpha_engine.py`, `app.py`, `signal_builder.py`

---

## 2. 已完成里程碑

1. **Shadow -> Real 平滑切换** (2026-08-02): 停止 `xnlh-shadow`, 清除 `last_signal_hour` 锁, 启动 `xnlh-real`
2. **全系统 30+ 文件逐行审计**: 发布生产就绪报告
3. **回测引擎审计**: SLTPEngine 代码审查, 无致命 Bug
4. **信号物理同源验证**: `backtest_cli.py` 和 `alpha_engine.py` 共享同一 `build_signal()` 函数
5. **面板 DRAWDOWN 修正**: 固定基础资金 547.4, 修正回撤计算逻辑
6. **Shadow 余额计算 Bug 修复**: `shadow_exchange.py` FLAT 分支 `free` 余额计算
7. **控制台菜单 Bug 修复**: `control.py` 重复 `elif` 条件
8. **面板服务监控修正**: 增加 `xnlh-shadow` 到监控列表
9. **P0-13 信号时间戳去重修复**: `signal_builder.py` 双格式去重, 7月回测从 -2.5% 修正为 +5.35%
10. **P0-24 FLAT 信号洪水修复**: `engine.py` 数据库级去重, 防止 signals 表暴涨
11. **TS-01~04 时序对齐修复**: 信号时间戳语义、面板归一化、SQL 列名、RECON 过滤
12. **凭证脱敏**: SYSTEM_MANUAL.md 和本交接文档移除硬编码 API 密码

---

## 3. 岗位经验与注意事项

### 3.1 系统当前架构

```
服务器: 43.160.193.84 (ubuntu user, SSH key: ~/.ssh/xnlh-new)
服务:
  xnlh-real       实盘交易引擎 (每10秒轮询, systemd 管理)
  xnlh-data       数据采集 (每5分钟, systemd 管理)
  xnlh-dashboard  Web面板 (端口5002, systemd 管理)
  dca             DCA定投 (暂停)

实盘配置:
  引擎: engine.py (mode='real')
  交易所: Binance Futures (1x杠杆, 全仓)
  因子: oiv_chg_6h (OI 6小时变化率)
  Universe: BTC, HYPE, ZEC
  信号: 20%分位阈值 (80th=LONG, 20th=SHORT)
  出场: TP=5%, Trail=4%, SL=5%, MaxHold=24h
  起始资金: 547.4 USDT (2026-08-02)

日志路径:
  /opt/xnlh/data/logs/trading.log    交易引擎日志
  /opt/xnlh/data/logs/dashboard.log  面板日志
  /opt/xnlh/data/logs/datacollect.log 数据采集日志
```

### 3.2 信号生成时序 (重要!)

- 引擎每 10 秒轮询一次 `run_cycle()`
- Alpha Engine 使用 6H K线, 节点为 UTC 00:00, 06:00, 12:00, 18:00
- **当前 bar 未闭合时会被丢弃** (`d6.iloc[:-1]`), 只用已闭合的上一根 bar
- 信号去重锁: `last_signal_hour` 存于 `shadow_state` 表, 每个 6H 周期只允许开仓一次
- 数据采集器每 5 分钟拉一次, 6H bar 闭合后约 5-10 分钟数据才到位

### 3.3 面板代码部署路径 (容易踩坑!)

```
面板服务配置: /etc/systemd/system/xnlh-dashboard.service
ExecStart: /opt/xnlh/.venv/bin/python -u /opt/xnlh/dashboard/app.py
                                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
                                    注意: 是 /opt/xnlh/dashboard/ 不是 /opt/xnlh/quant/dashboard/

代码同步时必须同时更新两个位置:
  /opt/xnlh/dashboard/app.py         <- 服务实际加载的路径
  /opt/xnlh/quant/dashboard/app.py   <- Git 仓库路径
```

### 3.4 已修复的 Bug 清单

| # | Bug | 文件 | 问题 | 修复 |
|---|-----|------|------|------|
| P0-13 | 信号时间戳去重 | `signal_builder.py` | OHLCV 与 OI 表时间戳格式不一, 重叠期信号不确定 | 双格式时间戳去重后 inner join |
| P0-24 | FLAT 信号洪水 | `engine.py` | 每10秒写入 FLAT 导致 signals 表暴涨 | 数据库级去重, 同一 6H 周期只写一次 |
| TS-01 | 信号时间戳语义 | `alpha_engine.py` | 时间戳用 Bar 标签而非生成时刻 | 改为 `datetime.now(timezone.utc)` |
| TS-02 | 面板时间戳归一化 | `app.py` | signals 表混合 CST/无时区时间戳 | 新增 `_normalize_ts_to_utc()` 统一 UTC |
| TS-03 | 面板 SQL 列名错误 | `app.py` | `api_ws_data` 访问不存在的 `oi` 列 | 改为 `oi_value` |
| TS-04 | 面板 RECON 过滤 | `app.py` | `api_trades` 未过滤 RECON 交易 | 增加 `NOT LIKE 'RECON_%'` |
| 旧-01 | Shadow 余额计算 | `shadow_exchange.py` | FLAT 分支余额膨胀 | `free += freed_margin + pnl` |
| 旧-02 | 控制台菜单 | `control.py` | 重复 `elif` | 修正分支判断 |
| 旧-03 | 面板监控 | `app.py` | 不监控 shadow | 增加 `xnlh-shadow` |
| 旧-04 | 回撤计算 | `app.py` | base_capital 读旧值 | 固定 `INITIAL_CAPITAL=547.4` |
| 旧-05 | 信号去重锁 | DB | 残留阻塞信号 | 手动 SQL 清除 |

### 3.5 关键诊断命令

```bash
# 查看实盘引擎日志
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "tail -30 /opt/xnlh/data/logs/trading.log"

# 查看服务状态
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "systemctl is-active xnlh-real xnlh-data xnlh-dashboard"

# 查看信号锁状态
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"SELECT key,value FROM shadow_state WHERE key='last_signal_hour';\""

# 查看当前权益
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "sqlite3 /opt/xnlh/data/trading_log.db \"SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1;\""

# 查看风险状态 API (凭证在服务器 .env 文件中, 切勿硬编码)
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "curl -s http://localhost:5002/api/risk_status -u \$(grep ADMIN_USER /opt/xnlh/.env | cut -d= -f2):\$(grep ADMIN_PASS /opt/xnlh/.env | cut -d= -f2)"

# 重启面板 (修改代码后必须)
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "rm -rf /opt/xnlh/dashboard/__pycache__ && sudo systemctl restart xnlh-dashboard"
```

### 3.6 下一步计划

```
Phase E (当前): 实盘运行, 监控每个6H信号窗口
  - UTC 00:00 (北京 08:00): 下一个信号窗口
  - 目标: 验证实盘信号与回测一致性
  - 关注: 开仓是否正常, TP/SL/Trail 是否触发

Phase F: 实盘跑2-4周后评估
  - 对比实盘 vs 回测的信号匹配率
  - 评估实际 PnL vs 预期 PnL
  - 如果一致 -> 增加资金; 如果不一致 -> 暂停排查
```

---

*本交接手册由 Gen 1 Agent 生成, 包含完整现场与接棒依据。*
