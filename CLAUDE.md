# XNLH — Quantitative Trading Platform

> V18 | 2026-08-11 | BTC→ETH 替换 + SYMBOL_CONFIG 集中化, RegimeGate 门控 (IC>0.10+OI, 无观察期), 四服务全 active

## 项目定位与当前状态

Alpha 发现、验证、Shadow 交易、实盘执行的一体化量化交易平台 (服务器 `43.160.193.84`，Binance Futures 1x)。**四服务全部 active** (xnlh-real/data/dashboard/oi-monitor.timer)，Crontab 00:00:20 UTC 自动重启已设。RegimeGate 门控: `ic_7d > 0.10 AND activity >= 1.452%`，条件达标直接 ACTIVE，无观察期。实时状态见 `LIVING_STATE.md` (运行 `python scripts/generate_living_state.py` 刷新)。

Git: `865b30b` (V18) → `7f4eb7c` (cleanup)。Universe: HYPE+ZEC+ETH 等权 1/3。

## Agent 常见误读纠正 (必读)

以下错误在每次 Agent 扫描项目时反复出现，**不要再犯**:

1. **xnlh-real 不是 inactive** — 四服务全 active。不要因为 LIVING_STATE.md 生成时间旧就推断服务挂了
2. **实盘胜率不是 41.8%** — 55 笔交易包含旧的 BTC 手动平仓和交易所止损，不能与回测 74.9% 直接对比。OI 因子全量回测 1197 笔胜率 69.9%
3. **control.py 没有断链** — `control.py --list` 20 个命令全部 [OK]
4. **旧 Dashboard 模板已归档** — v2/v3 已移到 `archive/20260804_dashboard_templates/`，不是"待清理"
5. **资金费率已纳入回测** — SLTPEngine v1.2 有 `funding_rate_per_8h` 参数，不是"未纳入"
6. **当前 IC 全负是暂时的** — OI 因子全量 IC=0.46 (HYPE)，当前负 IC 是市场周期性失效，不是因子失效。回测验证反转信号胜率仅 13-22%，不可行
7. **已完成的 V18 工作**: SYMBOL_CONFIG 集中化 (10模块) + 死代码归档 (execution.py/monitors.py) + .gitignore 创建 + 30+脚本硬编码修复 + 因子探索 (funding/range_pos/streak/autocorr)
8. **不要说"单因子依赖"** — RegimeGate 就是专门处理因子失效期的设计，不是"策略失效"

## 禁止事项 (铁律)

1. **禁止修改 archive 目录** — 归档目录只读
2. **禁止跳过验证直接上线策略** — 必须过 5-Gate + 9-Gate
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止用 IC 正负判断交易方向** — 用分位收益曲线验证

## 导航地图

| 文档 | 内容 |
|------|------|
| `docs/SYSTEM_MANUAL.md` | 服务器信息、服务管理、策略参数、部署流程、信号逻辑 |
| `docs/METHODOLOGY.md` | 回测方法论 v1.2、5-Gate/9-Gate 验证体系、Regime 特征设计、Feature Store |
| `docs/ROADMAP.md` | 路线图 (Phase E-pause → F → G)、需求池、技术债 |
| `docs/DECISIONS.md` | 设计决策记录 ("为什么") + 故障复盘台账 |
| `docs/HYGIENE.md` | 仓库卫生规范、孤儿数据库清理、参数同步规则 |
| `LIVING_STATE.md` | 自动生成的系统实时状态快照 (权益/持仓/服务/RegimeGate) |
| `agent_hub/HANDOFF_GUIDE.md` | Agent 接管指南与防坑手册 |

## Agent 快速上手

1. 读 `docs/SYSTEM_MANUAL.md` 了解服务器和策略参数
2. 读 `agent_hub/HANDOFF_GUIDE.md` 了解铁律和历史血坑
3. 运行 `python scripts/generate_living_state.py` 获取当前系统状态

## 上下文地图

```
改交易参数 → strategy_config.py → SYSTEM_MANUAL.md → DECISIONS.md
修信号逻辑 → signal_builder.py → alpha_engine.py → engine.py
加新因子   → research/ → features/ → validation/pipeline.py → backtest/engine.py
改面板     → dashboard/app.py → templates/terminal_v5.html
运维操作   → SYSTEM_MANUAL.md → scripts/
```

## Agent 工作范围

| 岗位 | 可修改 | 只读 |
|------|--------|------|
| QUANT_ANALYST | trading/ · backtest/ · validation/ | data/ · dashboard/ |
| QODER_LEADER | docs/ · scripts/ · dashboard/ | trading/ · backtest/ |
| RESEARCHER | research/ · factor_library/ | trading/ · data/ |

## 工作原则

1. 先验证再改代码 — 不用临时脚本，用系统工具
2. 证伪比优化重要 — 先证明因子有效，再优化参数
3. 简单优于复杂 — 单因子+清晰规则 > 多因子+复杂逻辑
4. 信号物理同源 — 回测与实盘共享 `build_signal()`
5. 先本地后云端 — 先本地测试，再 SCP 上传，最后 MD5 校验
