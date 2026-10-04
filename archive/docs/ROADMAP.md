---
doc_id: ROA-001
title: XNLH 长期演进规划与需求池
type: task
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-21T05:00:00Z
supersedes: null
related:
  - quant/docs/TASK_BOARD.md
---

# ROADMAP.md — 路线图与需求池

> 最后更新: 2026-09-21（口径校正: 轮换节拍 12:15 UTC / 池热装载 / 归档引用路径）

---

## Phase A: Real 前向验证 (当前阶段)

**状态:** 实盘观察期平稳运行中（运行资金与逐笔交易记录由 `trading_log.db` 实时维护）
- 现役策略: `dual_mode_1h v2.0` (冻结参数) — 信号物理同源 + 确认链闭环
- 标的驱动: 选股子系统驱动 Top 5 动态池（14 天全自动滚动轮换，周二 **12:15 UTC** 由 Python `run_daily` 驱动；引擎整点热装载新池，无需重启）
- 执行引擎: 纯 Rust `xnlh-real`（双轨: WS 毫秒出场 + REST 1s 兜底；UTC 整点入场 + 交易所 SL 触发单）
- 风控架构: `max_positions=5` (动态并发门禁) / 连亏熔断 6 笔 / 10% MDD + 5% 日亏双闸 / `Breadth Gate` (自动判定大盘宽度门禁) / `Holiday Guard` (法定休市拦截)
- Telegram 告警: `@XNLH_bot` 已配置 (含开平仓/池装载/异常告警)
- 目标: 积累 50 笔真实交易样本，验证实盘信号、点位与回测的一致性
- 评估指标: 胜率 / 盈亏比 / 信号频率 / 数据新鲜度 / 一键体检全部 PASS
- 一致 → 进入 Phase B (增资与多策略组合); 不一致 → 暂停排查原因

### 最近里程碑

| 日期 | 事件 | 状态 |
|------|------|:---:|
| 2026-09-03 | Breadth Gate 全链路上线: 判定自动化 (step46) + 引擎接线 (9980dda) + 全宇宙保鲜 (step15) + 周频定案; 面板服务区门禁状态行 | [已完成] |
| **2026-09-08** | **首次全自动轮换 (选股→注册表修复→重载装载新池 ARM/MRVL/NBIS/SAMSUNG/SNDK) + step46 自动判定 (B=58.56% OFF 解封)** | **[已完成]** |
| **2026-09-12** | **Hyperliquid 生产割接上线 (全新 Trade #0 启航，统一账户结算，选股 100% HL 原生化)** | **[已完成]** |
| 2026-09-23 | 观察期评审点: (a) 实盘 vs 回测一致性裁决; (b) Breadth Gate 判决会 (n=1 样本期 + ON 期实盘对照); (c) 日频门禁升级评估 | [待复核 → 见 TASK_BOARD] |

### 观察期评审点（2026-09-23 为进度复核，不替代足够样本）

背景: 开闸初期(前7笔)连续震荡市防守性止损, 用户产生"策略不稳"体感。经核验当前回撤
-0.57% 仅占设计预算(MDD -6.41%)的 9%, 样本量不足以支撑结论 — 本评审点用制度对抗情绪,
到点以完整分布说话, 中途禁止凭体感动参数。

评审口径（2026-09-13 校正）: 2026-09-23 仅为进度复核点，不是自 2026-09-12 切换后满30天。目标为同交易所、可追溯版本下累计50笔真实平仓样本；日期到期不能替代样本及可靠性验收，未满足时继续观察。

评审输入:
1. 完整胜率/PF/payoff_ratio 分布 vs 回测基准 (现役 HL 生产基准 **+21.21%**, `backtest_hl_baseline.py`；币安历史旧基准 +9.07% 仅作参照)
2. 每日行情标签序列 与逐笔盈亏的交叉表 -> 定位失效市况
3. 回撤轨迹 vs 设计预算 (MDD -6.41%)
4. 机制健康度: entry_time 记账 / EOD 平仓准时性 / 熔断触发次数

评审输出三分支:
1. 一致 -> 进入 Phase B (增资)
2. 局部偏离(特定行情标签下失效) -> 以该标签为新假设立项因子研究, 走 research 管道,
   实盘参数仍不动 (参考 context_features.py 前例: 5 因子 OOS 后仅 ATR 幸存)
3. 系统性不一致(机制级) -> 暂停实盘排查根因

配套: 每日行情标签制度即日生效 — 每日收盘后为当日贴市场状态标签
(枚举: 趋势上行/趋势下行/震荡反抽/单边急跌/窄幅横盘; 判定: 收盘位移 vs 盘中振幅),
逐日记录于 `archive/reports/MARKET_TAGS_202608.md`（台账已随归档治理迁入 archive；该制度当前是否延续由用户定）。
因子挖掘方向由失效行情标签决定, 不做撒网式批量挖 (吸取 context_features 教训)。

---

## Phase B: 增资扩量

**目标:** Real 验证通过后扩大资金
- 条件: Phase A 达到上述50笔可核验样本目标，完成版本/数据/成本同口径复核及风险整改；旧30笔门槛作废。胜率偏差不是单独准入依据，不据此自动增资。
- 资金: 500 → 2000 USDT 阶梯增资
- 关注: 滑点 / 交易所条件单触发率 / 资金费率影响 / 容量曲线
- 1 个月后评估实际 PnL vs 回测预期

---

## Phase C: 策略扩展

**目标:** 扩展策略覆盖面
- 候选标的: 更多美股代币化产品 (如 SOXL, TSLA 等)
- 冬令时窗口验证: 11 月初用冬季数据重新评估 14-16 UTC 窗口
- 多时段探索: 开盘外时段是否有同类模式
- 原则: 新标的/新时段必须独立回测 + Shadow 验证

---

## Phase D: 规模化

- 资金规模扩大到 5000+ USDT
- PostgreSQL 迁移 (当数据量增长时)
- 容量曲线验证 (滑点 vs 仓位大小)

---

## 已完成里程碑

- [x] OI 策略 (oiv_chg_6h) 全面弃用 + 模块归档
- [x] LLM 交易引擎全面弃用 + 模块归档
- [x] 双模态 1H 策略 (dual_mode_1h) 研究完成
- [x] 108 组参数稳健性扫描 → 冻结参数平原中心
- [x] MU 交叉验证 + BTC/ETH 五年负对照
- [x] 信号物理同源: 实盘与回测共享 `build_breakout_opening_signal()`
- [x] 日桶去重 + 动态止损 + EOD 硬清仓
- [x] 数据清洗工具 (`data_cleaner.py`) 部署
- [x] 仓库大清理: 50 个文件 → 5 个 (data/), 12 个废弃模块归档
- [x] Real Engine 冷启动测试通过
- [x] 文档全面更新 (V19)
- [x] P0 修复: engine.py balance NameError + strategy_config 交易所对齐 (2026-08-16)
- [x] AssetScore v2 三层选股冻结 + U-1 去重叠口径 (+27.57%, 2026-08-22)
- [x] universe→交易桥接生产化: pool_bridge 原子换池 + **引擎整点热装载**（2026-09-19 起重启式守卫退役，写池即于下个整点生效）+ 精度三级回退 (V25.1-V25.3, DEC-20260919-03)
- [x] 三路深审修复 16 项 + 引擎确认链 P0 闭环 (V25.5-V25.6, 见 BUG_AUDIT_20260823)
- [x] 数据保鲜 fail-closed 进管线: data_refresh 增量拉新 + 退市豁免 + 断档检出 (V25.4/V25.5)
- [x] 面板 v6.3 全动态适配: 熔断状态/策略参数读引擎运行真相 (V25.7)
- [x] max_positions=5 信号全接 + 连亏熔断 6 笔 (用户指令, DECISIONS 2026-08-23)
- [x] 一键体检工具 healthcheck.py (本地门禁/云服务/池完整性/数据新鲜度/MD5 一致性)
- [x] 面板/终端安全加固批: 终端绑 127.0.0.1 + 去 CORS 通配 + 线程化, 认证恒时比较, 价格线程 ccxt 外提 + price_age_s, XSS 汇点收口 (V26.0-V26.2)
- [x] 终端子系统复审 P0/P1: 双账本 mtime 探测 / limit 钳制 / 虚构持仓与资金曲线销毁改真数据 (V26.2.1-V26.2.2)
- [x] terminal 定性休眠备件 → **2026-08-29 用户下令删除** (三件套已从仓库移除; 唯一作战面板 = :5002; 原 V26.2.3 休眠裁定终止)
- [x] 清零时代重置 apply_fresh_start + 开闸审计脚本 fresh_start_audit.py + 演练补 TP 环节 (V26.3)
- [x] deploy 自动收编 trading/*.py (修手工清单漏文件静默部分部署) + 测试网全链演练 10/10 PASS (V26.3.1)
- [x] 验证线①: 风险包络模拟器 risk_envelope_sim + 首份历史报告 (熔断6笔区间零触发零成本, 见 `archive/reports/RISK_ENVELOPE_REPORT.md`)
- [x] P1 修复: alpha_engine timestamp 语义 + alert.py exit reason 补全 (2026-08-16)
- [x] Telegram 告警 (@XNLH_bot) 配置 + 验证 (2026-08-16)
- [x] 面板 terminal_v5 重构: 移动端适配 + 空态统一 + 服务灯真实驱动 (2026-08-16)
- [x] Hyperliquid L1 生产割接上线: Master/Agent 钱包授权、币安旧账本备份下行留存、Trade #0 独立建账、统一账户 (Portfolio Margin) 保证金自动识别 (2026-09-12)
- [x] 选股管线 100% Hyperliquid 原生化: 彻底拔除币安 API 外部依赖，FeedWatcher + candleSnapshot 直连 102 标的与 VIP0 费率，回测/评分/轮换节拍全量对齐 (2026-09-12)

---

## 功能想法 (未排期)

- [ ] **三层纯解耦 (Strangler Fig, 仅限策略换代期执行, 实盘观察期禁动)**
  触发条件: dual_mode_1h 跑满周期复盘 或 策略换代。外部评审+主力代理联合裁定 (2026-08-24):
  - StrategyAdapter 包裹 signal_builder, 输出现有 TradeIntent (勿重造 OrderIntent,
    models.py 已有同构结构流经 risk-order_manager 全链)
  - 时段策略抽取为 ScheduleProvider: EOD 窗口(KR 06:00 US 20:00)/开仓窗/_is_korean_symbol
    移出 engine.py, 消除执行引擎对策略细节越权
  - ~~可选升级: pool 热消费权重向量替代重启换池~~ → **已完成 (2026-09-19): 引擎整点重读
    `pool_symbols` 热装载**（Rust 引擎，无需重启）
  - 回测实盘纪律已机制化 (物理同源信号 + exit_rules 纯函数共用 + oos_parity 校验)
- [ ] 冬令时窗口验证 (11 月前必须完成)
- [x] ~~回测引擎适配 dual_mode_1h (当前 backtest/engine.py 仍为 OI 逻辑)~~ SLTPEngine 已与 breakout 完全兼容 (2026-08-16 验证: TP=15% 回测 + 27 项回归测试全绿)
- [ ] Replay Engine (信号回放验证)
- [ ] 扩展 Universe 稳健性测试
- [ ] 留出集 (最近 30 天) 一次性验证
- [ ] 面板 PWA 支持 (manifest.json 已添加, 需测试)
- [ ] 面板实时 WebSocket 推送 (当前轮询 5s/10s/30s)

---

## 已知技术债

- [x] ~~backtest/engine.py 需适配双模态~~ SLTPEngine 已完全兼容 breakout (2026-08-16)
- [x] regime_gate.py 空壳已删除 (2026-09-03 核验: 文件不存在, 全仓零引用)
- [x] research/ 精简: OI/LLM 时期脚本已归档至 research/archive (2026-08-16), 余 202 文件仍可再精简
- [ ] config/paths.py 与 trading/db.py 双轨路径解析器合并 (审计 P2-7)
- [ ] 引擎遗留 P2 观察项: preflight fail-open / entry_price=0 退出禁用 / peak_equity 写失败静默 / dashboard 熔断快照以外的对账边角 (见 `archive/reports/BUG_AUDIT_20260823.md` 第三节; 注: 该审计针对已退役 Python 引擎, Rust 侧对应项以当前代码为准)
- [x] ~~terminal/ 子系统 (terminal_server.py + run_terminal.bat) 未入库, 待决定去留~~ → **2026-08-29 用户下令删除**（三件套已从仓库移除；见上方"已完成里程碑"同条目）
- [ ] UI 栈遗留归档: TLS 收口 5002 / query_db 错误约定 + sqlite try/finally / market_radar N+1 / 死代码端点清理 / event_log CST 老化自愈 / 其余 innerHTML 汇点 (均非资金主闸, 见 BUG_AUDIT_20260823 第四节)

---

## 长期愿景

**核心竞争力:** 策略研究体系 > 任何单一策略

**最终状态:**
> 假设 → 验证 → 回测 → Shadow → 实盘 → 监控

即使双模态策略失效, 依然拥有继续发现下一个 Alpha 的能力。
