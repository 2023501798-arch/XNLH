---
doc_id: STA-001
title: XNLH 生产基线现行状态快照
type: status
status: active
owner: quant-team
created_utc: 2026-09-11T06:46:00Z
updated_utc: 2026-09-13T09:14:22Z
supersedes: REP-008
related:
  - CLAUDE.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/DECISIONS.md
---

# Production Status

## 本轮状态口径（2026-09-13）
- local_change_status: 本地整改及隔离测试，源码指纹和实测结果见 `outputs/risk-review-20260913/verification.json`；不能由本地 HEAD 推断生产版本。
- merged / deployed / observed: 本轮未执行；线上代码、TLS、服务参数、429、备份可恢复性和真实持仓均未重新验证。
- release_gate: R01–R12 含部分整改与遗留阻塞，见本次修复报告。历史“零 P0/P1 残留”结论不适用于最新风险清单。

## Baseline（以下为此前记录，非本轮在线复验）
- previously_recorded_code_commit: 107fbe4 (历史生产记录；实际线上 commit 待查询)
- production_freeze: 历史冻结声明待重新核验；本地已有未发布整改，不宣称生产无 P1
- market_collector: xnlh-market-collector 云端活跃运行 (20 只活跃标的 1Hz L2 深度, 14 天 TTL, 本地 sync_market_data.py 分钟级 SQLite 聚合)
- factor: dual_mode_1h
- exit_preset: DUAL_MODE_V20 (Plan C: be_threshold=0.015, be_buffer=0.002, trailing_sl=0.015, fixed_sl=0.03, take_profit=0.08, max_hold=3)
- leverage: 2.0x (CROSS)
- max_positions: 5 (dynamic pool full concurrency, weight=0.20)
- current_pool: ARM, MRVL, NBIS, SAMSUNG, SNDK (weights 0.20 each)
- last_rotation_date: 2026-09-08
- next_rotation_date: 2026-09-22
- rotation_schedule: 14d (Tuesday 12:00 UTC)
- active_exchange: Hyperliquid L1 (Mainnet, cutover completed on 2026-09-12)
- hl_backtest_baseline: +21.21% ($500 -> $606.04, MDD -8.62%, WR 51.4%, PF 1.53, 138 trades | HL 真实 K 线 + Taker 0.0086% / Maker 0.0029% + Plan C + TP 8% + Breadth Gate | 命令: `python quant/scripts/backtest_hl_baseline.py`)
- binance_backtest_baseline: +9.07% ($500 -> $545.34, MDD -14.33%, WR 44.1%, PF 1.10, 214 trades | 币安无保本损无门禁 | 命令: `python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14`)
- as_of_utc: 2026-09-13T05:00:00Z


## Gates and Guards
- breadth_gate: 以 check_breadth.py 判定为准：有效覆盖前提下，45% <= B <= 55% 且相对7日前下降至少10个百分点触发 ON；触发后先跌破30%，再首次回升，次日恢复。30% 是恢复前置条件，不是触发条件。周二管线写入镜像；当前线上状态未复验。
- holiday_guard: NYSE/NASDAQ + KRX official holidays block new entries
- liquidity_gate: Spread <= 20bps, top 5 depth >= $2,000, 1000U slippage <= 0.15%

## Do-not-change
- 严禁因局部或短期结果删市场、删韩股、关停 B 模式
- 严禁将平台迁移、退出规则修改、新因子上线混成一次发布
- 严禁在未完成 T-19 专属选股评估前直接切换实盘 TRADING_FACTOR
- 保持周二 12:00 UTC 既有轮换节拍不变

## Open risks
- 生产已运行于 Hyperliquid L1 主网统一账户体系（Portfolio Margin），现货与合约共享全局保证金，由 `broker.py` 自动识别 `spotClearinghouseState`，禁止人工二次划转。
- 周二选股管线与数据保鲜已 100% 原生化至 Hyperliquid 102 标的与 VIP0 费率，币安 API 外部调用已彻底拔除。
- ER(24) 仅作为只读状态特征入库（T-18），未实证前严禁参与开仓与选股决策。
