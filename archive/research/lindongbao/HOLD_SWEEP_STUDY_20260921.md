# HOLD_SWEEP_STUDY — 持仓时长双旋钮扫描 (2026-09-21)

- **脚本**: `quant/research/lindongbao/hold_sweep_study.py`
- **口径**: 生产同源滚动回测 (v2 三层 / 14D / Top5 / 纯 Mode B / HL 费率)
- **数据**: /mnt/d/XNLH/data/alpha_os.db | 最新 bar ts=2026-09-17 13:00:00

## 机制 (先读这个)

持仓时长由两个旋钮共同约束:
1. **信号侧 `hold_hours`** —— `signal_builder.py:192-197` 在建仓 bar 起**连续 N 根 bar**
   上逐 bar 写 `sig≠0`, 且被 `hour < EOD_HOUR` (韩<6 / 美<20) 与同日约束**截断**;
   引擎在信号归零后出场 (signal_exit) → **这才是决定持仓时长的旋钮**。
2. **引擎侧 `max_hold`** —— 超时强平**保险丝** (`engine.py:320`, 仅当其它出场均未触发
   时兜底)。max_hold ≥ 信号窗时永不触发 → 死旋钮。

## 扫描一: 引擎 max_hold (信号 hold_hours 固定 = 3)

| max_hold | 总收益 | MDD | 夏普 | 交易 | 平均持仓(bar) | 最大持仓(bar) | 出场构成 |
|---|---:|---:|---:|---:|---:|---:|---|
| 2 | +10.67% | -9.04% | 2.08 | 102 | 1.61 | 2 | timeout 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |
| 3 | +23.05% | -8.38% | 4.88 | 102 | 2.07 | 3 | signal_exit 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |
| 4 | +23.05% | -8.38% | 4.88 | 102 | 2.07 | 3 | signal_exit 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |
| 6 | +23.05% | -8.38% | 4.88 | 102 | 2.07 | 3 | signal_exit 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |
| 9 | +23.05% | -8.38% | 4.88 | 102 | 2.07 | 3 | signal_exit 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |

> 门禁 OFF 对照: 2→+4.41%; 3→+16.75%; 4→+16.75%; 6→+16.75%; 9→+16.75%

## 扫描二: 信号 hold_hours (引擎保险丝松开到 9 = 非约束)

| hold_hours | 总收益 | MDD | 夏普 | 交易 | 平均持仓(bar) | 最大持仓(bar) | 越过收盘笔数 | 出场构成 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 3 | +23.05% | -8.38% | 4.88 | 102 | 2.07 | 3 | 0 | signal_exit 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |
| 4 | +15.82% | -8.51% | 3.41 | 102 | 2.41 | 4 | 13 | trailing_sl 44, signal_exit 35, fixed_sl 13, fixed_sl_same_bar 8 |
| 6 | +15.82% | -8.38% | 3.38 | 102 | 2.66 | 6 | 29 | trailing_sl 47, signal_exit 29, fixed_sl 15, fixed_sl_same_bar 8 |
| 8 | +15.82% | -8.38% | 3.38 | 102 | 2.66 | 6 | 29 | trailing_sl 47, signal_exit 29, fixed_sl 15, fixed_sl_same_bar 8 |

> 门禁 OFF 对照: 3→+16.75%/-8.73%; 4→+8.91%/-11.93%; 6→+8.53%/-11.69%; 8→+8.53%/-11.69%

### 样例对照 (门禁 ON, 前 8 笔)

| # | H=3 持仓(bar) | H=3 出场类型 | H=6 持仓(bar) | H=6 出场类型 | 标的/入场 |
|---|---:|---|---:|---|---|
| 1 | 2 | trailing_sl | 2 | trailing_sl | XYZ-USAR 2026-06-09T15:00 |
| 2 | 3 | signal_exit | 5 | signal_exit | XYZ-USAR 2026-06-11T16:00 |
| 3 | 3 | signal_exit | 5 | signal_exit | XYZ-USAR 2026-06-12T16:00 |
| 4 | 3 | signal_exit | 3 | trailing_sl | XYZ-USAR 2026-06-17T15:00 |
| 5 | 0 | fixed_sl_same_bar | 0 | fixed_sl_same_bar | XYZ-USAR 2026-06-18T17:00 |
| 6 | 3 | signal_exit | 6 | signal_exit | XYZ-USAR 2026-06-19T15:00 |
| 7 | 3 | signal_exit | 6 | signal_exit | XYZ-USAR 2026-06-22T15:00 |
| 8 | 2 | trailing_sl | 2 | trailing_sl | XYZ-ORCL 2026-06-09T15:00 |

## 边界与注意

- 回测引擎**无 EOD 强平逻辑**; 信号层的 EOD 截断 (`hour < EOD_HOUR`) 已内嵌在信号窗里。
  因此'越过收盘'的持仓在回测里允许存在 (薄盘段滑点假设偏乐观), 实盘会被 EOD 先平。
- 样本仅 7 个周期 (≈3.5 个月); 档间差异以方向性为度, 不构成统计显著结论。
- 本报告为研究证据, 不构成实盘参数修改建议; 变更 = 单独发布 + C-09 哈希同步 + 观察期冻结解除。
