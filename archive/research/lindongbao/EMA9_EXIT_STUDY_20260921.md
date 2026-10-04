# EMA9_EXIT_STUDY — '跌破 EMA9 出场 + 无 EOD 截断' 变体实验 (2026-09-21)

- **脚本**: `quant/research/lindongbao/ema9_exit_study.py`
- **命题**: 没有 EOD 截断, 用 close 跌破 EMA9 作为出场判定 (多头; 空头镜像)
- **设计**: 入场检测与生产逐位同源; 仅替换持有/出场规则。C/D 引擎保险丝 max_hold=0。
- **数据**: /mnt/d/XNLH/data/alpha_os.db | 最新 bar ts=2026-09-17 13:00:00
- **补丁自检**: 变体 builder 调用 180 次

| 臂 | 总收益 | MDD | 夏普 | 卡玛 | 交易 | 平均持仓(bar) | 最大持仓(bar) | 越过收盘笔数 | 出场构成 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| A 基线(窗口3+EOD) | +23.05% | -8.38% | 4.88 | 11.69 | 102 | 2.07 | 3 | 0 | signal_exit 47, trailing_sl 36, fixed_sl 9, fixed_sl_same_bar 8 |
| C ema9+EOD截断 | +17.87% | -8.06% | 3.90 | 8.92 | 102 | 2.56 | 6 | 26 | trailing_sl 47, signal_exit 33, fixed_sl 11, fixed_sl_same_bar 8 |
| D ema9 无EOD | +17.15% | -10.29% | 2.86 | 6.65 | 103 | 3.54 | 15 | 26 | trailing_sl 59, signal_exit 17, fixed_sl 11, fixed_sl_same_bar 8 |

> 门禁 OFF 对照: A 基线(窗口3+EOD) → +16.75% / MDD -8.73% / 持仓 2.16–3 bar; C ema9+EOD截断 → +11.39% / MDD -10.14% / 持仓 2.83–6 bar; D ema9 无EOD → +13.20% / MDD -10.29% / 持仓 4.38–22 bar

### 样例对照 (门禁 ON)

**A 基线(窗口3+EOD)** 前 8 笔:

- XYZ-USAR 进 2026-06-09T15:00 → 出 2026-06-09T17:00 · 2bar · trailing_sl
- XYZ-USAR 进 2026-06-11T16:00 → 出 2026-06-11T19:00 · 3bar · signal_exit
- XYZ-USAR 进 2026-06-12T16:00 → 出 2026-06-12T19:00 · 3bar · signal_exit
- XYZ-USAR 进 2026-06-17T15:00 → 出 2026-06-17T18:00 · 3bar · signal_exit
- XYZ-USAR 进 2026-06-18T17:00 → 出 2026-06-18T17:00 · 0bar · fixed_sl_same_bar
- XYZ-USAR 进 2026-06-19T15:00 → 出 2026-06-19T18:00 · 3bar · signal_exit
- XYZ-USAR 进 2026-06-22T15:00 → 出 2026-06-22T18:00 · 3bar · signal_exit
- XYZ-ORCL 进 2026-06-09T15:00 → 出 2026-06-09T17:00 · 2bar · trailing_sl

**C ema9+EOD截断** 前 8 笔:

- XYZ-USAR 进 2026-06-09T15:00 → 出 2026-06-09T17:00 · 2bar · trailing_sl
- XYZ-USAR 进 2026-06-11T16:00 → 出 2026-06-11T21:00 · 5bar · signal_exit
- XYZ-USAR 进 2026-06-12T16:00 → 出 2026-06-12T21:00 · 5bar · signal_exit
- XYZ-USAR 进 2026-06-17T15:00 → 出 2026-06-17T18:00 · 3bar · trailing_sl
- XYZ-USAR 进 2026-06-18T17:00 → 出 2026-06-18T17:00 · 0bar · fixed_sl_same_bar
- XYZ-USAR 进 2026-06-19T15:00 → 出 2026-06-19T21:00 · 6bar · signal_exit
- XYZ-USAR 进 2026-06-22T15:00 → 出 2026-06-22T21:00 · 6bar · signal_exit
- XYZ-ORCL 进 2026-06-09T15:00 → 出 2026-06-09T17:00 · 2bar · trailing_sl

**D ema9 无EOD** 前 8 笔:

- XYZ-USAR 进 2026-06-09T15:00 → 出 2026-06-09T17:00 · 2bar · trailing_sl
- XYZ-USAR 进 2026-06-11T16:00 → 出 2026-06-11T23:00 · 7bar · take_profit
- XYZ-USAR 进 2026-06-12T16:00 → 出 2026-06-13T02:00 · 10bar · signal_exit
- XYZ-USAR 进 2026-06-17T15:00 → 出 2026-06-17T18:00 · 3bar · trailing_sl
- XYZ-USAR 进 2026-06-18T17:00 → 出 2026-06-18T17:00 · 0bar · fixed_sl_same_bar
- XYZ-USAR 进 2026-06-19T15:00 → 出 2026-06-19T22:00 · 7bar · signal_exit
- XYZ-USAR 进 2026-06-22T15:00 → 出 2026-06-22T23:00 · 8bar · force_close
- XYZ-ORCL 进 2026-06-09T15:00 → 出 2026-06-09T17:00 · 2bar · trailing_sl

## 边界与注意

- 入场完全同源; 差异只在持有/出场。C/D 的'跌破 EMA9'在**bar 收盘**判定 (无前视)。
- D 无任何截断 → 持仓可跨夜/周末; 回测对非交易时段(薄盘)按常规费率滑点近似, 实盘实价会差。
- 样本 7 周期 (≈3.5 个月); 方向性证据, 非统计显著。变更实盘 = 单独发布 + C-09 哈希同步。
