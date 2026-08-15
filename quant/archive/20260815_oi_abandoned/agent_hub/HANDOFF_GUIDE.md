# XNLH Agent 接管指南与防坑手册

> 活跃版本 | 仅保留代码层面仍需警惕的坑点
> 已修复的历史坑点见 `docs/archive/gotchas.md`

---

## 五条铁律

1. **信号代码绝对物理同一** — 回测与实盘共享 `trading/signal_builder.py` 的 `build_signal()`, 严禁复制粘贴
2. **严禁凭空猜想** — 任何结论必须先跑诊断脚本, 拿数据说话
3. **全系统 UTC 时区** — 任何 `+08:00` 出现在数据库字段里就是 Bug
4. **先本地后云端** — 先本地改, 再 SCP 上传, 最后 MD5 校验
5. **进程锁优先** — `run_real.py` 第一行永远是获取 `real_engine.lock`

---

## 代码层面坑点 (仍需警惕)

### 坑1: Pandas 6H 重采样 `label='left'`
整点轮询时, 上一根刚闭合的 6H bar 名字是前一个时间戳, 不要误丢。

### 坑2: OHLCV 与 OI 必须 `how='inner'` 交叉
不 join 会导致 rolling 窗口起点错位。

### 坑3: `shadow_state` 数据类型转换
`kill_switch_stopped` 等字段必须用 `float(val)` 转型, SQLite 可能存成 `'0'` 或 `'0.0'`。

### 坑7: 去重锁不能拦 FLAT
`alpha_engine.py` 永远返回真实信号, 去重在 `engine.py` 开仓环节做, FLAT 和反转信号豁免。

### 坑9: 幻影 'equity' 数据污染
`peak_prices` 加载时过滤非 universe symbol; `app.py` 的 `api_trades` 过滤 `symbol IN ('BTC','HYPE','ZEC')`。

### 坑10: sync_dashboard_state 不能双写
只在 `run()` 循环调用一次, 不能在 `run_cycle()` 末尾也调。

### 坑11: last_signal_hour 必须在订单成交后保存
用 `_pending_signal_symbols` 暂存, `order.status == FILLED` 后才 `_save_last_signal_hour`。

### 坑12: check_exits 必须独立 try/except
`run_cycle()` 异常时 `check_exits()` 仍须执行, TP/SL 不可中断。

### 坑13: RegimeGate 检查必须在反转之前
`engine.py` 中 RegimeGate 检查在反转平仓之前执行。若在之后执行: 不达标标的先平旧仓 → 门控拦新仓 → 裸奔 FLAT。正确顺序: FLAT平仓 → RegimeGate检查 → 反转 → 去重 → 下单。

### 坑14: IC 计算失败不能存 0
`_calc_ic()` 中 spearmanr 返回 NaN 时必须存 None, 不能存 0。真实 IC=0 和计算失败 IC=0 混淆会导致无法区分。`_check_criteria()` 用 `ic_7d is not None and ic_7d > IC_THRESHOLD` 防御 None。

---

## 标准诊断命令

```powershell
# 1. MD5 一致性
python d:\XNLH\quant\scripts\verify_local_cloud_md5.py

# 2. OI 数据正确性
cd d:\XNLH\quant; python validation\check_oi_values.py

# 3. 5-Gate 因子验证
cd d:\XNLH\quant; python validation\run_factor_validation.py

# 4. 9-Gate 回测审计
cd d:\XNLH\quant; python validation\strategy\run_all.py

# 5. 云端系统审计
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "/opt/xnlh/.venv/bin/python /opt/xnlh/scripts/full_system_audit.py"

# 6. 系统实时状态
python d:\XNLH\quant\scripts\generate_living_state.py
```

---

## Agent Hub 岗位职责

当前作为 `QUANT_ANALYST` 岗位接棒 Agent:
- 使用 `python agent_hub_cli.py heartbeat --agent-id <ID>` 记录健康度
- 重大重构或达对话上限时运行 `python agent_hub_cli.py retire --agent-id <ID>` 自动交接

---

## 回测七坑 (v1.2 方法论, 接棒必读)

| # | 陷阱 | v1.2 修复 |
|---|------|-----------|
| 1 | max_hold 单位错配 | `max_hold_hours=24` → 4 根 bar |
| 2 | 费率按 Maker | taker 0.05% / maker 0.02% 分腿 |
| 3 | 资金费缺失 | `funding_rate_per_8h=0.0001` |
| 4 | 权益只在平仓跳变 | 逐 bar 盯市 + 双轨对账 |
| 5 | WF 不做优化 | IS 网格寻优 → OOS 应用 |
| 6 | 信号三份实现分叉 | 统一调用 `build_signal` |
| 7 | Gate 门槛失效 | 扰动组 PF>1 且 Sharpe>0, 最小交易≥100 |

**铁律**: 新因子必须过 5 Gate + OOS ≥100 笔; 绩效数字标注 `v1.2`; v1.2 口径下数字低于旧版是挤掉虚高, 不是错误。
