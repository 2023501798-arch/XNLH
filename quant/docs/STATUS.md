---
doc_id: STA-001
title: XNLH 生产基线现行状态快照
type: status
status: active
owner: quant-team
created_utc: 2026-09-11T06:46:00Z
updated_utc: 2026-09-13T11:15:00Z
supersedes: REP-008
related:
  - CLAUDE.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/DECISIONS.md
---

# Production Status

## 本轮状态口径（2026-09-13 部署上线确认）
- **deployed_status**: 2026-09-13 18:38 UTC 通过 `deploy.py` 完成云端冷备（`/opt/xnlh_backup_20260913_183622.tar.gz`，375MB）与全量部署（commit `05e0dae`），83 个发布文件 MD5 100% 强一致；`xnlh-real`、`xnlh-dashboard`、`xnlh-market-collector` 全部 active (running)；云端快速体检 12/13 PASS（仅 1 项未注资提示，预期内）；外网 Basic Auth 直连 `:5002` 200 OK。
- **closed_tasks**: T-39（HL真实资金费）、T-40（平仓幂等与异常包裹）、T-41（双路出场定因）、T-43（下单量相对容差）、T-44（保本武装恢复最紧动态止损）、T-45（废除假敞口）、T-47（注释/默认TP/bar_watch阻断）、T-48（user_fills加权均价回查）、T-49（HL管道限流与forming bar剔除）、T-50（报表头动态插值与Rust CLI入参强校验）、T-51（KR清单单一权威与质量评分分布）、T-52（参数哈希覆盖与资产类型校验）、T-53（Rust面包度门禁快照解耦）、R02（逐笔对账硬闸门）、R06（面板公网Basic Auth与币安WS隔离）。
- **active_production_commit**: `05e0dae`（生产运行），本地工作树保持干净并对齐任务看板（`5f614e2`）。
- **production_freeze**: 周一开盘前生产撮合代码严格冻结，不触碰任何运行中状态。
- **pending_tasks**: T-25（周一首仓复核）、T-54（面板原风格增强）、T-55（执行层极端异常分支治理，定档 09-19~20 周末 T-16 批）、T-56（投研实验室统计契约治理，离线课题）。

## Baseline（生产运行基线）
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
