# XNLH — Quantitative Trading Platform

> V20.0 | 2026-08-19 | v3.0 (5D_Macro_Sector_Swing) 生产策略冻结, 1.0x 纯现货无杠杆, 激进 5 槽位 (40/30/20)

## 项目定位与当前状态

美股开盘动量与行业轮动波段交易平台。当前处于 **v3.0 生产引擎运行阶段**，1.0x 纯现货无杠杆，激进 5 槽位满仓配置 (Top1 40%, Top2 30%, Top3 20%)，直连币安合约与美股双轨数据流。Telegram 告警 (@XNLH_bot) 已接通。

**策略版本**: v3.0 (`5d_macro_sector_swing`)，冻结参数 2026-08-19 (样本外 157 交易日盲测: YTD +84.66%, 最大回撤 -14.18%, 夏普比率 2.45, 胜率 49.5%)。

**历史**: OI 因子策略与 v2.0 日内 dual_mode 已全面迭代归档到 `quant/archive/`。

## 禁止事项 (铁律)

1. **禁止修改 archive 目录** — 归档目录只读
2. **禁止跳过验证直接上线策略** — 回测 → 单元/集成测试 → Shadow 账本 → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止魔改信号逻辑** — 回测引擎与实盘引擎信号生成代码必须是同一函数 (`build_5d_swing_signal`)
5. **系统内部唯一时区 UTC** — 任何数据库与系统日志禁止出现非 UTC 时区
6. **实盘第一行必须获取进程锁** — 杜绝多实例双开
7. **关键状态即时持久化** — 资金、持仓、MAE/MFE 变更必须在下一行写入 SQLite

## 目录结构 (2026-08-19 清理后)

```
XNLH/
├── data/                    ← 生产数据
│   ├── alpha_os.db          ← OHLCV 实时 K 线
│   ├── trading_log.db       ← 交易日志 + 信号 + 影子持仓状态
│   └── data_cleaner.py      ← 数据清洗与质量检查工具
├── quant/
│   ├── trading/             ← 核心交易引擎 (22 个纯净生产模块)
│   ├── selection/           ← 选股与行业雷达 (SectorRadar, StockRanker, PositionSizer)
│   ├── backtest/            ← 回测引擎 (SLTPEngine, presets.py)
│   ├── research/            ← 策略研究与官方回测脚本
│   ├── dashboard/           ← Web 面板
│   ├── scripts/             ← 运维脚本
│   ├── data/                ← 数据工具与 fetchers
│   ├── docs/                ← 系统文档 (SYSTEM_MANUAL, DECISIONS 等)
│   ├── tests/               ← 单元测试与全链路通路审计
│   └── archive/             ← 历史版本归档 (只读)
└── CLAUDE.md                ← 本文件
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
