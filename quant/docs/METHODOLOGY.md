---
doc_id: MET-001
title: XNLH 量化方法论、验证体系与工程卫生准则
type: method
status: active
owner: quant-team
created_utc: 2026-08-16T00:00:00Z
updated_utc: 2026-09-11T06:30:00Z
supersedes: null
related:
  - quant/docs/BACKTEST_ARCHITECTURE.md
---

# METHODOLOGY.md — 方法论、设计规范与代码卫生准则

> 最后更新: 2026-08-30 (整合 HYGIENE.md 仓库工程准则; dual_mode_1h v2.0 冻结体系)

---

## 一、回测方法论

### dual_mode_1h 回测规范

| 项目 | 要求 |
|------|------|
| 数据 | alpha_os.db ohlcv_1h 表, 时间戳格式 `YYYY-MM-DD HH:MM:SS` (UTC) |
| 标的 | universe 选股池驱动的动态池 (等权配置，由 14D 自动轮换管理) |
| 数据验证 | 回测前必须运行 `python quant/data/data_cleaner.py check` 确认无异常 |
| 信号函数 | `quant/trading/signal_builder.py` `build_dual_mode_opening_signal()` (物理同源) |
| 费率 | Taker 0.05% (开仓+平仓均市价) |
| 滑点 | 0.03% 单边 (止损腿 ×3 劣价放大) — 与 backtest/presets.py 冻结值一致 |
| 费用口径 | perp 主链 (presets/engine/exchange/shadow) = 0.0005 taker + 0.0003 滑点 |
| 杠杆 | 2.0x (CROSS 全仓保证金) |
| 保本损 (Plan C) | 最高浮盈 $\ge 1.5\%$ 启动保本锁，止损线抬升至成本价 $+0.2\%$ (覆盖双边费用与滑点) |
| 跟踪止盈 | 浮盈 $\ge 2.5\%$ 激活 1.5% 动态回撤跟踪止盈 (止损线永不低于保本线) |
| 持仓 | hold_hours=3 (信号持续 3 根 1H bar) |
| EOD | 20:00 UTC (美股) / 06:00 UTC (韩股) 强制平仓 |
| 去重 | 日桶: 每日每标的仅限一笔, 反转豁免 |

### 关键审计点

| ID | 检查项 | 要求 |
|----|--------|------|
| M1 | 时间戳正确性 | 必须为 UTC, 严禁出现 +8h 偏移 (历史血坑) |
| M2 | 信号因果性 | 严禁用未来数据计算当前 bar 信号 |
| M3 | 逐 bar 盯市 | 权益曲线按每根 1H bar 更新, 非仅平仓时刻 |
| M4 | 费率分腿 | 开仓 Taker 0.05% + 平仓 Taker 0.05% |
| M5 | EOD 执行 | 20:00 UTC (美股) / 06:00 UTC (韩股) 必须硬平仓 |
| M6 | 动态 SL | 极值 ±0.3%, 不能用固定百分比替代 |
| M7 | 日桶去重 | 同一日同一标的不能重复开仓 (反转除外) |
| M8 | Plan C 保本锁 | 浮盈触及 1.5% 后强制锁死保本线，杜绝盈利转亏损的震荡慢刀磨损 |

---

## 二、策略验证体系

### 策略验证流程

```text
假设 → 回测 (全量) → 参数扫描 (108组) → 交叉验证 → Shadow → 实盘
```

### 参数稳健性扫描

- 在冻结参数周围 ±20% 范围内网格扫描
- 要求: 参数平原 (非尖峰), 邻近参数绩效不低于最优的 70%
- 当前冻结参数: hold=3, wick=0.38, body=0.55 (108 组扫描确认平原中心)

### 铁律

1. 回测前必须验证数据质量 (`data_cleaner.py check`)
2. 信号必须走 `build_dual_mode_opening_signal()`, 不能另写一份
3. 参数变更必须重新跑 108 组扫描
4. 新标的必须独立回测 + 交叉验证
5. Shadow / 实盘观察阶段不少于 30 笔交易才能评估

---

## 三、数据治理与清洗

### 数据清洗 (data_cleaner.py 7 项质量检查)
1. **重复时间戳 (DUP)**
2. **时间单调性 (ORDER)**
3. **缺口 >72h (GAP, 允许周末停盘)**
4. **零/负价格 (PRICE)**
5. **价格突变 >30% (SPLIT, 拆股预警)**
6. **OHLC 逻辑 (high >= low >= open/close)**
7. **时间戳格式 (统一 `YYYY-MM-DD HH:MM:SS`)**

---

## 四、仓库卫生与工程准则 (原 HYGIENE.md 规范)

### 1. 核心工程铁律
- **禁止修改 `archive/`** — 归档目录只读
- **禁止提交 `.env`** — API Key 等敏感信息
- **禁止提交大文件** — >10MB 文件用 `.gitignore`
- **禁止恢复已弃用模块** — OI/LLM/selection 模块已全面弃用, 严禁反向恢复
- **时间戳规范** — 所有 DB 时间戳必须为 UTC, 格式 `YYYY-MM-DD HH:MM:SS`
- **嵌套目录规范** — 禁止 `quant/quant/` 等嵌套副本

### 2. 参数变更三处同步
| # | 文件 | 内容 | 角色 |
|---|------|------|------|
| 1 | `quant/trading/strategy_config.py` | `CURRENT_VERSION` dataclass | **权威源** — 生产引擎读取 |
| 2 | `quant/docs/SYSTEM_MANUAL.md` | 运维参数表 | **运维参考** — 人工查参入口 |
| 3 | `quant/docs/DECISIONS.md` | 决策记录 | **审计追溯** — 记录"为什么改" |

### 3. 一次性脚本与废弃代码管理
- **严禁在 `quant/scripts/` 下堆积未经过门禁验收的临时脚本**；一次性诊断直接使用 scratch 或完成验证后立即清理。
- **废弃与过时代码统一由 Git 历史树追溯**：工作区彻底保持精简，不再保留本地 `archive/` 目录，防止死代码与 IDE 索引污染。

