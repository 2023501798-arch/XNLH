# Phase 3: 冗余清理 — 优化报告

**日期**: 2026-07-24
**范围**: backtest/, data/, dashboard/, factor_library/, 根目录文档
**约束**: 不改动trading/模块

---

## 一、清理统计

| 目录 | 清理前 | 清理后 | 归档数 |
|------|--------|--------|--------|
| backtest/ob_* | 11个 | 0个 | 11个 |
| data/旧版本采集器 | 8个 | 4个 | 4个 |
| dashboard/fix_* | 3个 | 0个 | 3个 |
| factor_library/ | 25个目录 | 2个目录 | 23个 |
| 根目录.md | 10个 | 1个 | 9个 |
| **总计** | **57个** | **7个** | **50个** |

---

## 二、详细清理内容

### 2.1 backtest/ob_* 系列 (11个 → 0个)

**归档内容**: OrderBook回测历史研究脚本

| 文件 | 说明 |
|------|------|
| ob_5min_backtest.py | 5分钟OB回测 |
| ob_5min_backtest_v2.py | v2版本 |
| ob_5min_backtest_v3.py | v3版本 |
| ob_backtest_test.py | OB回测测试 |
| ob_engine.py | OB回测引擎 |
| ob_pipeline.py | OB回测管道 |
| ob_signals.py | OB信号生成 |
| run_ob_backtest.py | OB回测运行器 |
| test_ob_engine.py | OB引擎测试 |
| test_ob_short.py | OB做空测试 |
| walk_forward_ob.py | OB Walk-Forward |

**归档位置**: `archive/cleanup_phase3/backtest_ob/`

### 2.2 data/多版本采集器 (8个 → 4个)

**归档内容**: 旧版本OrderBook和WebSocket采集器

| 文件 | 说明 |
|------|------|
| fetch_orderbook_server.py | v1 OrderBook采集 |
| fetch_orderbook_server_v2.py | v2 OrderBook采集 |
| fetch_orderbook_v3.py | v3 OrderBook采集 |
| ws_collector_v2.py | v2 WebSocket采集 |

**保留内容**:

| 文件 | 说明 |
|------|------|
| fetch_orderbook_v4.py | 最新OrderBook采集 |
| ws_collector_v3.py | 最新WebSocket采集 |
| ws_orderbook_collector.py | OrderBook专用采集 |
| ws_trades_collector.py | 成交数据采集 |

**归档位置**: `archive/cleanup_phase3/data_old/`

### 2.3 dashboard/fix_* 脚本 (3个 → 0个)

**归档内容**: 一次性修复脚本

| 文件 | 说明 |
|------|------|
| fix_app.py | Dashboard修复 |
| fix_signals.py | 信号显示修复 |
| fix_signals_v2.py | 信号显示修复v2 |

**归档位置**: `archive/cleanup_phase3/dashboard_fix/`

### 2.4 factor_library/废弃因子 (25个 → 2个)

**保留的因子**:

| 因子 | 状态 | 说明 |
|------|------|------|
| ret_6h | Candidate | BTC均值回归，PF=1.45 |
| btc_funding_long | Candidate | 费率做多，PF=2.86 |

**归档的因子** (23个):

| 因子 | 状态 | 归档原因 |
|------|------|----------|
| aave_btc_flow | Rejected | 审计失败，PF=0.42 |
| btc_consec_reversal | Research | 数据不足 |
| btc_eth_divergence | Research | 数据不足 |
| btc_fng | Rejected | Look-ahead bias |
| btc_fng_momentum | Rejected | FNG拉低表现 |
| btc_sharp_drop | Research | 数据不足 |
| btc_vol_spike | Research | 数据不足 |
| fomo_continuation | Research | 数据不足 |
| moon | Research | 数据不足 |
| moon_combined | Research | 数据不足 |
| moon_distance | Research | 数据不足 |
| nvda_crash_lead | Candidate | 数据仅2023起 |
| ob_bid_surge_long | Research | 数据不足 |
| spcx_adx_short | Candidate | 待更多数据 |
| spcx_adx_short_v2 | Candidate | 待更多数据 |
| spcx_btc_flow | Research | N=6 |
| spcx_intraday | Research | 数据不足 |
| spcx_mfi_long | Research | 数据不足 |
| spcx_ret | Research | 数据不足 |
| spcx_short_sl | Candidate | 待更多数据 |
| spcx_vol_short | Research | 数据不足 |
| spcx_vol_short_v2 | Research | 数据不足 |
| xau_surge_short | Candidate | 数据仅2023起 |

**归档位置**: `archive/cleanup_phase3/factor_library_old/`

### 2.5 根目录.md文档 (10个 → 1个)

**移动到docs/的文档**:

| 文件 | 说明 |
|------|------|
| ARCHITECTURE.md | 系统架构 |
| BACKLOG.md | 待办事项 |
| DECISIONS.md | 设计决策 |
| OPS_LOG.md | 运维日志 |
| OPTIMIZATION_PLAN.md | 优化计划 |
| ROADMAP.md | 路线图 |
| SYSTEM_REPORT.md | 系统报告 |
| CLEANUP_REPORT_20260724.md | Phase1清理报告 |
| PHASE2_CONFIG_REPORT.md | Phase2配置报告 |

**保留在根目录**:

| 文件 | 说明 |
|------|------|
| TRADING_SYSTEM_GUIDE.md | 交易系统说明书（高频查阅） |

---

## 三、清理后目录结构

```
D:/XNLH/quant/
├── trading/          # 生产交易 (21个文件，未改动)
├── backtest/         # 回测引擎 (28个文件，减少11个)
├── validation/       # 验证系统 (7个文件)
├── research/         # 研究框架 (66个文件)
├── alpha/            # 注册表 (2个文件)
├── factor_library/   # 因子库 (2个因子 + 2个md)
├── features/         # Feature系统 (8个文件)
├── risk/             # 风控工具 (5个文件)
├── data/             # 数据系统 (31个文件，减少4个)
├── dashboard/        # Web界面 (5个文件，减少3个)
├── config/           # 统一配置 (2个文件)
├── scripts/          # 运维脚本 (4个文件)
├── docs/             # 文档 (9个文件)
├── archive/          # 归档
│   ├── cleanup_20260724/      # Phase1备份
│   └── cleanup_phase3/        # Phase3备份
│       ├── backtest_ob/       # 11个OB回测脚本
│       ├── data_old/          # 4个旧采集器
│       ├── dashboard_fix/     # 3个修复脚本
│       ├── factor_library_old/ # 23个废弃因子
│       └── root_docs/         # (空)
└── ...其他辅助目录
```

---

## 四、优化效果

### 4.1 文件数变化

| 阶段 | 变化 |
|------|------|
| Phase 1 | -168个文件 |
| Phase 3 | -50个文件 |
| **累计** | **-218个文件** |

### 4.2 目录整洁度

- **backtest/**: 从39个文件→28个文件，OB系列全部归档
- **data/**: 从35个文件→31个文件，多版本采集器清理
- **dashboard/**: 从8个文件→5个文件，修复脚本清理
- **factor_library/**: 从25个目录→2个目录，废弃因子归档
- **根目录**: 从10个.md→1个.md，文档整合到docs/

### 4.3 保留的核心内容

- ✅ 回测引擎完整 (SLTPEngine)
- ✅ 验证系统完整 (5-Gate + 9-Gate)
- ✅ 研究框架完整 (Pipeline + Protocol)
- ✅ 数据采集完整 (最新版本)
- ✅ 生产系统未动

---

## 五、待优化项

| Phase | 内容 | 预计时间 |
|-------|------|----------|
| Phase 4 | 运维自动化 (日报/备份/巡检) | 2小时 |
| Phase 5 | 实盘对齐验证框架 | 2小时 |
| Phase 6 | 研究框架标准化 | 3小时 |

---

## 六、注意事项

1. **trading/模块未改动** — 所有生产代码保持原样
2. **备份完整** — 所有归档文件都在archive/中
3. **功能无损** — 删除的都是旧版本/废弃因子，核心功能不受影响
4. **文档整合** — 根目录.md文档已移到docs/，方便查阅

---

> 本次优化专注于冗余清理，不涉及交易逻辑修改。
> 下一步：Phase 4 — 运维自动化
