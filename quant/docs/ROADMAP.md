# ROADMAP.md — 路线图与需求池

> 最后更新: 2026-08-16 (V19.1, dual_mode_1h + Telegram + 面板重构)

---

## Phase A: Real 前向验证 (当前)

**状态:** Real 引擎运行中 (未注资待命)
- 策略: dual_mode_1h v2.0 (冻结参数)
- 标的: SNDK (75%) + SPCX (25%)
- 初始资金: 1000 USDT, 2x 杠杆
- Telegram 告警: @XNLH_bot 已配置
- 目标: 入金后验证实盘信号与回测一致性, 积累 30+ 交易样本
- 评估指标: 胜率 / PF / 信号频率 / 数据新鲜度
- 一致 → 进入 Phase B (增资); 不一致 → 暂停排查

---

## Phase B: 增资扩量

**目标:** Real 验证通过后扩大资金
- 条件: Phase A 积累 30+ 笔, 胜率与回测偏差 < 5%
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
- [x] 信号物理同源: 实盘与回测共享 `build_dual_mode_opening_signal()`
- [x] 日桶去重 + 动态止损 + EOD 硬清仓
- [x] 数据清洗工具 (`data_cleaner.py`) 部署
- [x] 仓库大清理: 50 个文件 → 5 个 (data/), 12 个废弃模块归档
- [x] Real Engine 冷启动测试通过
- [x] 文档全面更新 (V19)
- [x] P0 修复: engine.py balance NameError + strategy_config 交易所对齐 (2026-08-16)
- [x] P1 修复: alpha_engine timestamp 语义 + alert.py exit reason 补全 (2026-08-16)
- [x] Telegram 告警 (@XNLH_bot) 配置 + 验证 (2026-08-16)
- [x] 面板 terminal_v5 重构: 移动端适配 + 空态统一 + 服务灯真实驱动 (2026-08-16)

---

## 功能想法 (未排期)

- [ ] 冬令时窗口验证 (11 月前必须完成)
- [x] ~~回测引擎适配 dual_mode_1h (当前 backtest/engine.py 仍为 OI 逻辑)~~ SLTPEngine 已与 dual_mode 完全兼容 (2026-08-16 验证: TP=15% 回测 + 27 项回归测试全绿)
- [ ] Replay Engine (信号回放验证)
- [ ] 扩展 Universe 稳健性测试
- [ ] 留出集 (最近 30 天) 一次性验证
- [ ] 面板 PWA 支持 (manifest.json 已添加, 需测试)
- [ ] 面板实时 WebSocket 推送 (当前轮询 5s/10s/30s)

---

## 已知技术债

- [ ] `backtest/engine.py` 仍为 OI 回测逻辑, 需适配双模态
- [ ] `regime_gate.py` 空壳, 待确认无外部引用后可删除
- [ ] `research/` 仍有 76 个文件 (大部分是 OI/LLM 时期探索脚本, 可进一步精简)
- [ ] 云端服务器仍可能运行旧 OI 服务, 需清理

---

## 长期愿景

**核心竞争力:** 策略研究体系 > 任何单一策略

**最终状态:**
> 假设 → 验证 → 回测 → Shadow → 实盘 → 监控

即使双模态策略失效, 依然拥有继续发现下一个 Alpha 的能力。
