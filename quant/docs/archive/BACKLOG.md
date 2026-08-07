# BACKLOG.md — 延迟需求

> Version 2.0 | 2026-08-04 更新
> 实盘运行中, 除致命Bug外, 一律记录不修改

---

## 已完成

- [x] Dashboard 加资金曲线图
- [x] OI 数据质量校验 (oi_value <= 0 过滤)
- [x] 信号去重锁 (per-symbol, 6H 周期)
- [x] 条件单对账 (启动时对账 SL/TP)
- [x] 回撤熔断 (Kill Switch + 冷却期)
- [x] Telegram 告警 (中文)
- [x] 面板信号去重显示
- [x] 进程锁 (防重复运行)

---

## 功能想法

- [ ] 增加Funding过滤器
- [ ] PostgreSQL迁移 (资金 > 5000U 时)
- [ ] 新Alpha研究 (Funding / Options / Cross Asset)
- [ ] Replay Engine (信号回放验证)
- [ ] Chaos Test (混沌测试)
- [ ] Health包含执行指标
- [ ] 多交易所支持
- [ ] 资金费率模拟纳入回测

---

## 优化想法

- [ ] 减少API调用次数
- [ ] monitor.py 性能优化 (每个 log 方法开关一次 SQLite 连接)
- [ ] 增加更多Telegram告警
- [ ] 回测引擎支持更精细的滑点模型

---

## 已知技术债

- [ ] control.py 引用 29 个不存在的脚本 (断链)
- [ ] quant/quant/dashboard/ 嵌套副本需清理
- [ ] alpha_os 旧管线文件需归档
- [ ] data/ 目录缺少 README.md

---

## 记录规则

1. 只记录，不实现
2. 优先级由实际运行数据决定
3. 致命Bug随时修, 其他一律延迟
