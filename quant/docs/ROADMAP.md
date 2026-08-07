# ROADMAP.md — 路线图与需求池

> 合并自: ROADMAP.md + BACKLOG.md + OPTIMIZATION_PLAN.md
> 最后更新: 2026-08-08 (V17)

---

## Phase F: 实盘恢复 (当前)

**状态:** 00:00:20 UTC 自动重启 xnlh-real
- RegimeGate V17: `ic_7d > 0.10 AND activity >= 1.452%`, 无观察期
- 条件达标直接 ACTIVE, 不达标立即 DORMANT
- oi-monitor.timer 每小时检查并推送 Telegram 日报
- 引擎流程: FLAT平仓 → RegimeGate检查 → 反转 → 去重 → 下单
- TP/SL/Trail 不受门控影响, 独立于 run_cycle

---

## Phase F: RegimeGate 放行后重启实盘

**目标:** 验证实盘信号与回测一致性
- 引擎 start (RegimeGate 自动过滤不达标标的)
- 关注: 开仓/TP/SL/Trail 是否正常触发
- 1个月后评估实际 PnL vs 预期 PnL
- 一致 → 增加资金; 不一致 → 暂停排查

---

## Phase G: 机制研究 (2026-10 ~ 2027-01)

**目标:** 找到第二个市场机制
- OI (杠杆行为) — 已验证 (oiv_chg_6h)
- Funding (拥挤度) — 待研究
- Options (预期) — 待研究
- Cross Asset (传导) — 待研究
- 原则: 不找第二个Alpha, 找第二个机制

---

## Phase H: 多机制组合 (2027-01 ~ 2027-04)

- 研究仓位管理 (IC动态权重)
- 研究多因子组合
- 建立Alpha生命周期管理

---

## Phase I: 规模化 (2027-04 ~ 2027-07)

- 资金规模扩大到10000U+
- PostgreSQL迁移
- 多交易所支持
- 容量曲线验证

---

## 已完成需求

- [x] Dashboard V5 终端风格面板
- [x] OI 数据质量校验 (oi_value <= 0 过滤)
- [x] 信号去重锁 (per-symbol, 6H 周期)
- [x] 条件单对账 (启动时对账 SL/TP)
- [x] 回撤熔断 (Kill Switch + 冷却期)
- [x] Telegram 告警 (中文)
- [x] 进程锁 (防重复运行)
- [x] RegimeGate V17 门控优化 (IC>0.10+OI, 无观察期)
- [x] engine.py RegimeGate 检查移到反转之前
- [x] IC 计算失败存 None 而非 0
- [x] 信号日志 GATE_BLOCKED 状态
- [x] 全量回测 1197 笔分析 + OR/AND 对比
- [x] 回测方法论 v1.2 审计修复
- [x] 31个 Bug 修复 (V11~V16)

---

## 功能想法 (未排期)

- [ ] 增加Funding过滤器
- [ ] PostgreSQL迁移 (资金 > 5000U 时)
- [ ] 新Alpha研究 (Funding / Options / Cross Asset)
- [ ] Replay Engine (信号回放验证)
- [ ] Chaos Test (混沌测试)
- [ ] Health包含执行指标
- [ ] 多交易所支持
- [ ] 资金费率模拟纳入回测
- [ ] 真实历史 funding rate 数据接入回测
- [ ] 扩展宇宙稳健性测试 (ETH/SOL 等对照币)
- [ ] 最终留出集 (最近90天) 一次性验证流程化

---

## 优化想法 (未排期)

- [ ] 减少API调用次数
- [ ] monitor.py 性能优化 (每个 log 方法开关一次 SQLite)
- [ ] 回测引擎支持更精细的滑点模型
- [ ] 日志轮转 (配置 logrotate)
- [ ] Dashboard性能优化 (加缓存)
- [ ] Feature Store 优化 (232MB, 可压缩或分表)

---

## 已知技术债

- [ ] control.py 引用不存在的脚本 (断链) — 阶段三修复
- [ ] 旧 Dashboard 版本需清理 (v2/v3)
- [ ] 一次性脚本堆积 (scripts/ 下大量临时脚本)

---

## 长期愿景

**核心竞争力:** 研究体系 > 任何单一因子

**最终状态:**
> 假设 → 验证 → 回测 → 审计 → Shadow → 实盘 → 监控

即使OI因子失效, 依然拥有继续发现下一个Alpha的能力。
