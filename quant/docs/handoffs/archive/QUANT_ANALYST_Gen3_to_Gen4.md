# QUANT_ANALYST Gen3 → Gen4 交接文档

> 生成时间: 2026-08-03 UTC  
> 交接原因: OI 数据 bug 修复 + 验证体系重建 + 全量回测复验完成

---

## 一、本次会话完成的工作

### 1. OI 数据 Bug 修复（最关键）

#### Bug 1: `oi_value` 存了代币数量而非 USDT 价值
- **影响范围**: 服务器 `alpha_os.db` 中 7/12 起的所有 OI 数据
- **根因**: CCXT `fetch_open_interest()` 返回字段语义变化，`openInterestValue` 字段在某些版本返回代币数量而非 USDT 价值
- **修复**: `alpha_os/live_data.py` 增加 `oi_val <= 0` 校验；`signal_builder.py` 增加 `o6 = o6[o6 > 0]` 过滤
- **状态**: 服务器数据采集已修复，7/13 起新数据正确

#### Bug 2: ZEC 历史 `oi` 与 `oi_value` 列互换
- **影响范围**: ZEC 在 `alpha_os.db` 中 7/13 之前的全部 28,381 行
- **根因**: 早期数据采集脚本对 ZEC 的字段映射错误（`oi` 和 `oi_value` 写反了）
- **修复**: 在服务器上执行 SQL swap，将 ZEC 7/13 之前的 `oi` 和 `oi_value` 交换
- **二次修复**: 7/12 当天 06:00~23:00 的 18 行因后续数据采集覆盖，需要单独二次 swap
- **验证**: 全部 28,381 行 ratio (oi_value/oi) 均 > 400，符合 ZEC 价格 ~$400-500 的预期
- **备份**: `/opt/xnlh/data/alpha_os.db.bak_zec_fix_20260803_205522`

#### 数据同步
- 修复后的 `alpha_os.db` (44MB) 已从服务器 SCP 到本地 `d:\XNLH\data\alpha_os.db` 和 `d:\XNLH\quant\data\alpha_os.db`
- 修复脚本: `validation/fix_zec_oi.py`, `validation/fix_zec_remaining.py`
- 验证脚本: `validation/check_oi_values.py`

### 2. 验证体系同步与修复

#### 5-Gate 因子验证 (`validation/pipeline.py`)
- **参数同步**: lookback=24, threshold=20, TP=5%, SL=5%, Trail=4% — 与 `strategy_config.py v1.1` 对齐
- **数据源统一**: 改用 `alpha_os.db`（与实盘同源）
- **Gate2 修复**: 改用 80/20 分位收益计算，价格检查容差改为百分比
- **WF 参数调整**: `wf_is_bars`, `wf_oos_bars`, `wf_step` 适配可用数据量

#### 9-Gate 回测审计 (`validation/strategy/run_all.py`)
- **数据源**: 改用 `alpha_os.db`
- **参数同步**: 与实盘完全对齐
- **Bug 修复**: `gate3_execution` (非 `gate3_exec`)、Gate8 `bars_per_year=1460`(6H)
- **结果**: 8/9 通过，Gate 9 (参数稳定性) 因 trailing SL 标准差较大未通过

#### 交易引擎验证 (`validation/trading/run_all.py`)
- **T4/T6/T8 实现**: 从空壳改为实际逻辑
- **T4**: 回放最近一天信号
- **T6**: 崩溃恢复测试
- **T8**: Shadow 一致性检查

#### 测试校准 (`validation/test_pipeline.py`)
- 修正 import 路径 (`UnifiedPipeline` 替代 `validate_alpha`)
- 随机游走数据的 momentum IC 期望值修正为 ≈0

### 3. 5-Gate 因子验证结果（正确数据）

| 标的 | Gate1 统计 | Gate2 经济 | Gate3 稳健 | Gate4 衰减 | Gate5 独立 | 结论 |
|------|-----------|-----------|-----------|-----------|-----------|------|
| BTC | IC=0.20 ✅ | Qspread=2.0% ❌ Mono=False | WF=25/25 ✅ | HL=12h ✅ | N/A ✅ | **REJECT 4/5** |
| HYPE | IC=0.27 ✅ | Qspread=5.2% ✅ Mono=True | WF=5/5 ✅ | HL=24h ✅ | N/A ✅ | **PROCEED 5/5** |
| ZEC | IC=0.27 ✅ | Qspread=7.1% ✅ Mono=True | WF=1/1 ✅ | HL=24h ✅ | N/A ✅ | **PROCEED 5/5** |

**关键发现**: BTC Gate2 失败 — 分位收益不单调，Qspread 仅 2.0%。因子对 BTC 全历史(4.5年)有统计显著性(IC=0.20)，但经济意义不够强。

### 4. 全量回测结果（正确数据）

#### 2025.06.01 → 2026.07.31 (14个月)
- **终值**: $173,434.97 (+31,606.58%)
- **总交易**: 1,178 笔，胜率 70.7% (833W/345L)
- **ZEC 修复影响**: 终值从 $174,731 降到 $173,435 (-0.7%)，影响极小

#### 延长到 2026.08.03
- **终值**: $169,164.17 (+30,825.81%)
- **7月**: -5.56% (101笔，胜率 45.0%)
- **8月3天**: -2.66% (10笔，胜率 20.0%)
- **结论**: 7-8月回撤不是纯 bug 导致，策略本身在该阶段也在回撤

#### Per-Symbol 分解
| 标的 | 权重 | 交易数 | 胜率 | 独立收益 |
|------|------|--------|------|---------|
| BTC | 30.0% | 428 | 71.5% | +161.95% |
| HYPE | 33.4% | 497 | 71.2% | +2,235.27% |
| ZEC | 36.6% | 262 | 66.8% | +405.56% |

---

## 二、当前系统状态

### 实盘运行
- **引擎**: `xnlh-real` (systemd, 每 10 秒轮询)
- **模式**: Real (Binance Futures, 1x 杠杆, 全仓)
- **因子**: `oiv_chg_6h` (OI 6小时变化率, 20% 分位阈值)
- **Universe**: BTC, HYPE, ZEC
- **起始资金**: 547.4 USDT (2026-07-24 上线)
- **实盘统计 (7/24~8/3 bug期间)**: ~64 笔，胜率 ~31%，PnL ~-9.61 USDT
- **数据修复后信号**: 8/3 06:00 UTC BTC LONG (OI chg +1.86% > 80th +1.04%)

### 数据层状态
- **服务器 `alpha_os.db`**: ✅ 已修复 (OI bug + ZEC swap)
- **本地 `alpha_os.db`**: ✅ 已同步 (`d:\XNLH\data\alpha_os.db` + `quant\data\alpha_os.db`)
- **备份**: `/opt/xnlh/data/alpha_os.db.bak_zec_fix_20260803_205522`

### 代码部署状态
- **本地**: 所有验证系统修复已完成
- **服务器**: 数据采集 (`live_data.py`) 已在前一会话修复并部署
- **信号过滤**: `signal_builder.py` 已加 `o6 > 0` 过滤，需确认服务器版本

### 验证系统状态
- **5-Gate**: ✅ 参数同步，数据源统一，全部可运行
- **9-Gate**: ✅ 8/9 通过 (Gate 9 参数敏感性问题)
- **T-Gate**: ✅ T4/T6/T8 已实现

---

## 三、未解决问题与下一步

### 高优先级

1. **BTC 是否应留在 Universe 中？**
   - BTC Gate2 失败 (不单调, Qspread=2%)
   - 但回测中 BTC 仍盈利 (+162%)，只是 edge 弱于 HYPE/ZEC
   - **建议**: 不要急于移除。先用正确数据观察实盘 2-4 周，看 BTC 信号是否与回测一致
   - **禁忌**: 禁止事后加过滤器（CLAUDE.md 规则 3）

2. **Gate 9 参数敏感性**
   - Trailing SL 参数变化对回测结果影响较大
   - **建议**: 做 parameter sweep，评估不同 trailing (2%~6%) 的收益/回撤曲线

3. **7-8月回撤原因**
   - 数据修复后回测仍显示 7-8月回撤
   - 可能原因: 市场环境变化、因子衰减、或样本内过拟合
   - **建议**: 分析 7-8月的信号特征，看是否与之前月份有结构性差异

### 中优先级

4. **实盘 vs 回测信号匹配率**
   - 数据修复后（8/3起）的实盘信号需要逐 bar 与回测比对
   - **建议**: 每个完整 6H 周期后运行 `validation/verify_btc_signal.py`

5. **验证系统持续运行**
   - **建议**: 设置定期 (每周) 自动运行 5-Gate + 9-Gate 的 cron

### 低优先级

6. **`monitor.py` 性能优化** — 每个 log 方法开关一次 SQLite 连接
7. **Shadow trailing 与回测不一致** — Shadow 已停用

---

## 四、关键架构知识（本次新增）

### OI 数据正确性校验
```
正确数据特征:
  oi (代币数量): 小数, 如 BTC ~111,000
  oi_value (USDT价值): 大数, 如 BTC ~$6.98B
  ratio = oi_value / oi ≈ 当前价格

错误数据特征 (7/12~7/13 bug):
  oi_value ≈ oi (两列相同, ratio ≈ 1.0)  → 存了代币数量
  ZEC: oi 和 oi_value 互换 (ratio < 0.01)  → 列映射错误
```

### 数据流路径
```
CCXT fetch_open_interest()
    ↓
live_data.py → alpha_os.db.open_interest 表
    ↓ 列: symbol, ts, oi, oi_value
signal_builder.build_signal()
    ↓ 使用 oi_value 列计算 oiv_chg_6h
    ↓ 过滤: o6 = o6[o6 > 0]
alpha_engine._compute_signal()
    ↓ 丢弃未闭合 bar
    ↓ rolling(24).quantile(0.80/0.20)
LONG / SHORT / FLAT
```

### 修复脚本位置
- `validation/fix_zec_oi.py` — ZEC 历史 swap 主修复
- `validation/fix_zec_remaining.py` — ZEC 残留 18 行修复
- `validation/check_oi_values.py` — OI 数据正确性检查
- `validation/verify_btc_signal.py` — BTC 信号逐步验证
- `validation/check_zec_oi_history.py` — ZEC OI 历史分析

---

## 五、给下任 Agent 的忠告

### 本次会话的核心教训

1. **数据层是地基** — 策略再好，数据错了全白搭。OI bug 导致 45 笔实盘交易用了错误因子输入，亏损 -9.61 USDT。验证系统本该拦住，但验证参数和数据源都跟实盘不一致，形同虚设。

2. **验证系统必须与实盘物理同源** — 不只是信号代码同源（`build_signal()`），数据源、参数、频率也必须一致。之前验证用 `binance_metrics.db`，实盘用 `alpha_os.db`，验证通过不代表实盘没问题。

3. **BTC 因子 edge 弱** — 不要被复利回测的数字迷惑。BTC 贡献 +162% 看着不错，但在 HYPE/ZEC 带动的复利效应下，BTC 本身的因子 edge 其实很弱 (Gate2 不单调)。这不会在总收益曲线上显示，但会在 BTC 独立表现上暴露。

4. **回撤不一定是你做错了什么** — 7-8月回撤在数据修复后依然存在。有时候策略就是在某些市场环境下不 work。区分"bug导致"和"策略本身回撤"很重要。

### 操作红线

- ❌ **禁止** 移除 BTC universe（违反"禁止事后加过滤器"规则）— 必须作为新假设重新验证
- ❌ **禁止** 在没有数据支撑的情况下修改任何参数
- ✅ **必须** 每周运行 5-Gate + 9-Gate 验证
- ✅ **必须** 每个完整 6H 周期后检查实盘信号与回测一致性
- ✅ **必须** 修改代码后先本地测试，再 SCP 上传，MD5 校验

### 关键命令速查

```bash
# 5-Gate 因子验证
cd d:\XNLH\quant; python validation/run_factor_validation.py

# 9-Gate 回测审计
cd d:\XNLH\quant; python validation/strategy/run_all.py

# BTC 信号验证
cd d:\XNLH\quant; python validation/verify_btc_signal.py

# OI 数据检查
cd d:\XNLH\quant; python validation/check_oi_values.py

# 全量回测
cd d:\XNLH\quant; python backtest_cli.py --start 2025-06-01 --end 2026-07-31 --mode both --by-symbol

# 服务器实盘日志
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "tail -30 /opt/xnlh/data/logs/trading.log"

# 服务器 OI 数据检查
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "/opt/xnlh/.venv/bin/python3 -c \"import sqlite3; c=sqlite3.connect('/opt/xnlh/data/alpha_os.db'); print(c.execute('SELECT ts,oi,oi_value FROM open_interest WHERE symbol=\\\"BTC\\\" ORDER BY ts DESC LIMIT 3').fetchall())\""
```

---

## 六、维护上下文

- **CLAUDE.md**: 已更新实盘统计和 OI bug 修复记录
- **SYSTEM_MANUAL.md**: 需要更新回测数据 (旧版 $283K 已废弃) + 新增 OI bug 记录
- **HANDOFF_GUIDE.md**: 需要新增 OI 数据校验坑点
- **记忆**: 需要更新 OI bug 修复后的系统状态

---

> 守住纪律，信任概率。数据是地基，验证是护栏。
