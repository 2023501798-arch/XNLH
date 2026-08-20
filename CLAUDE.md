# XNLH — Quantitative Trading Platform

> V20.0 | 2026-08-20 | v2.0 Bug 扫描修复 (25 条验证, 17 误报, 3 修复)

## 项目定位与当前状态

美股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。当前处于 **Real 引擎运行阶段** (525 USDT)，2x 杠杆，标的 SNDK (75%) + SPCX (25%)。Telegram 告警 (@XNLH_bot) 已接通。

**策略版本**: v2.0 (dual_mode_1h)，冻结参数 2026-08-15 (108 组稳健性扫描确认平原中心)。

**历史**: OI 因子策略 (oiv_chg_6h)、LLM 交易引擎、v3.0 金字塔选股架构已全面弃用，相关模块已归档。

## 禁止事项 (铁律)

1. **禁止修改 archive 目录** — 归档目录只读
2. **禁止跳过验证直接上线策略** — 回测 → Shadow → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止恢复 OI/LLM/v3.0 模块** — 已全面弃用，不要从 archive 恢复

## 目录结构 (2026-08-19 v2.0 纯净)

```
XNLH/
├── dca/                     ← DCA 定投系统 (独立项目)
├── options/                 ← 币安欧式期权子项目
│   ├── client.py            ← 期权 API 客户端
│   ├── pricing.py            ← Black-Scholes 定价 + Greeks
│   ├── analysis.py           ← IV 分析 (Smile/Skew/Term/Rank)
│   ├── backtest/             ← 期权回测引擎 (7 文件, 多腿组合)
│   │   ├── engine.py         ← 逐日事件驱动引擎
│   │   ├── strategies.py     ← 7 种策略信号 (回测/实盘共用)
│   │   └── ...               ← position/iv_surface/margin/stats
│   ├── data/                 ← 数据存储
│   ├── HANDOVER.md           ← 交接文档
│   └── README.md             ← 模块导航
├── quant/
│   ├── trading/              ← 核心交易引擎 (21 个模块)
│   ├── backtest/             ← 永续合约回测引擎 (SLTPEngine)
│   ├── research/             ← 策略研究 (2 个 v2.0 基准脚本)
│   │   ├── backtest_top3_1h.py
│   │   └── candidate_screener.py
│   ├── dashboard/            ← Web 面板
│   ├── scripts/              ← 运维脚本 (3 个: oos_parity / screener_weekly / shadow_dual_mode)
│   ├── data/                 ← 数据工具 (data_cleaner + master_fetch + fetchers)
│   ├── docs/                 ← 文档 (6 个活跃)
│   ├── config/               ← 配置
│   ├── tests/                ← 测试
│   ├── archive/              ← 所有历史归档 (只读)
│   └── requirements.txt
└── CLAUDE.md                 ← 本文件
```

## 导航地图

| 文档 | 内容 |
|------|------|
| `quant/docs/SYSTEM_MANUAL.md` | 服务器信息、服务管理、策略参数、信号逻辑 |
| `quant/docs/METHODOLOGY.md` | 回测方法论、验证体系 |
| `quant/docs/ROADMAP.md` | 路线图、需求池、技术债 |
| `quant/docs/DECISIONS.md` | 设计决策记录 + 故障复盘台账 |
| `quant/docs/HYGIENE.md` | 仓库卫生规范 |
| `options/README.md` | 期权子项目模块架构 + 快速上手 |
| `options/HANDOVER.md` | 期权子项目交接文档 (完整状态) |

## Agent 快速上手

1. 读 `docs/SYSTEM_MANUAL.md` 了解策略参数和信号逻辑
2. 读 `docs/DECISIONS.md` 了解设计决策历史
3. 运行 `python data/data_cleaner.py status` 查看数据状态

## 上下文地图

```
=== quant (永续合约) ===
改交易参数 → strategy_config.py + backtest/presets.py (两侧同步) → SYSTEM_MANUAL.md → DECISIONS.md
修信号逻辑 → signal_builder.py → alpha_engine.py → engine.py
回测验证   → backtest/ (架构: docs/BACKTEST_ARCHITECTURE.md; 参数: presets.py) → research/ → DECISIONS.md
数据清洗   → data/data_cleaner.py → data/alpha_os.db
改面板     → dashboard/app.py → templates/
运维操作   → SYSTEM_MANUAL.md → scripts/

=== options (欧式期权) ===
回测策略   → options/backtest/engine.py + strategies.py → verify.py
写新策略   → options/backtest/strategies.py (遵循统一信号签名)
改 IV 模型 → options/backtest/iv_surface.py (切换 IVMode)
改定价公式 → options/pricing.py
拉实时数据 → options/client.py
分析 IV    → options/analysis.py
```

## 工作原则

1. **先验证再改代码** — 不用临时脚本，用系统工具
2. **证伪比优化重要** — 先证明策略有效，再优化参数
3. **简单优于复杂** — 清晰规则 > 复杂逻辑
4. **信号物理同源** — 回测与实盘共享 `build_dual_mode_opening_signal()`
5. **先本地后云端** — 先本地测试，再 SCP 上传，最后 MD5 校验
