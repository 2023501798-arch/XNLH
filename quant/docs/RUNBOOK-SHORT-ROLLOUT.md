---
doc_id: RUN-003
title: 做空恢复 (T-72) 观察期 SOP — 部署陷阱 / 观察清单 / 回滚
type: runbook
status: active
owner: quant-team
created_utc: 2026-09-20T08:17:00Z
updated_utc: 2026-09-20T15:10:00Z
supersedes: null
related:
  - quant/docs/HANDOVER-20260920.md
  - quant/docs/SYSTEM_MANUAL.md
  - quant/docs/RUST_ENGINE_CONTRACT.md
  - quant/docs/DECISIONS.md
---

# Runbook：恢复做空（T-72）的灰度上线与回滚

> 适用提交：`fbb1f7f`（四项修复）、`9a0a3e5`（ALLOW_SHORT 开关）、`0a85af4`（量化：空头占比 50.2%）
> 影响量级：**空头信号占全部信号的 50.2%**（全库 108 标的统计：LONG 969 / SHORT 977），
> 恢复做空意味着**交易频次近乎翻倍**，不是边际改动 → 必须灰度，不可一次性全量放开。
>
> **本文是观察期操作的唯一正主（RUN-003）**；`HND-001` 交接文档中的同名章节已收缩为指向本文。

---

## 0. 当前状态（2026-09-20 15:10 UTC 实测，非转述）

```
xnlh-real.service   active running   NRestarts=0
ExecStart=/opt/xnlh/bin/xnlh-real     二进制构建 2026-09-20 14:34 UTC 版本
                                       (含 T-75 止损口径对齐 + R1 引擎内兜底 + ALLOW_SHORT 开关)
Environment=XNLH_DATA_DIR=/opt/xnlh/data
Environment=ALLOW_SHORT=1             ← 做空已开启（当日直接部署，未走 Phase 1 降级部署）
启动日志实证: [Engine] 方向范围: 双向 (多 + 空)
             [Loop] REST 兜底轨周期: 1s (POLL_INTERVAL_SECS)
```

- 2026-09-20 12:41 UTC：Python 侧增量同步（`deploy.py --no-restart-real`，仅重启面板）。
- 2026-09-20 14:34 UTC：Rust 二进制重建部署并重启引擎（含 R1~R5 审计残留，sha256 `534660c1…`）。
- 当日官方体检 **14/14 PASS**；交易所实况 0 持仓 / 0 挂单 / 现货 USDC 与账本逐位一致。
- **观察期自 2026-09-21（周一）起**：韩股 UTC 01:00–03:00、美股 UTC 14:00–16:00 为信号窗口；
  周末无信号属正常。

---

## 1. ⚠ 部署陷阱（必读）

**新二进制的 `allow_short` 默认为 `true`。** 直接部署新二进制 = **立即开启做空**，
没有任何观察窗口。正确顺序是**先带 `ALLOW_SHORT=0` 部署**（行为与旧版完全一致），
确认新二进制健康后再翻开开关。

另一个陷阱：`deploy_rust_binary.py` 会 `scp` 覆盖远端
`/etc/systemd/system/xnlh-real.service`。所以：

- ✅ 环境变量写在**受版本控制的模板** `quant/xnlh-real.service`（单一事实源）
- ❌ 不要用 `systemctl edit` 做常规配置 —— 会被下次部署覆盖
- ✅ 但 `systemctl edit` 的 drop-in 正是**紧急回滚**的理想手段（独立文件、不被覆盖、秒级生效）

---

## 2. 实施步骤

> **本次执行记录 (2026-09-20)**：决策为"直接以 `ALLOW_SHORT=1` 部署"（交易日为周日、空仓窗口，
> 用户当日确认），**跳过了 Phase 1 的降级部署** —— 二进制与开关同时生效。
> 以下三步保留为**未来同类行为级变更的标准模板**（下次建议按 Phase 1→2→3 灰度）。

### Phase 1 —— 带 `ALLOW_SHORT=0` 部署（行为零变化）

1. 本地编辑 `quant/xnlh-real.service`，在 `[Service]` 增加一行：
   ```ini
   Environment=XNLH_DATA_DIR=/opt/xnlh/data
   Environment=ALLOW_SHORT=0
   ```
2. 部署（脚本会先跑 `--once --dry-run` 冒烟，再传二进制 + service + restart）：
   ```bash
   python quant/scripts/deploy_rust_binary.py
   ```
3. 确认启动日志出现：
   ```
   [Engine] 方向范围: 仅做多 —— ALLOW_SHORT=0, 空头信号将被丢弃 (已持有的空仓仍按规则出场)
   [Loop] REST 兜底轨周期: 1s (POLL_INTERVAL_SECS)
   ```
   看到"**仅做多**"才说明降级开关生效、本次部署未改变行为。

### Phase 2 —— 观察新二进制本身（建议 ≥ 1 个交易日）

- 服务存活、无重启抖动：`systemctl status xnlh-real`
- 无新增异常日志：`tail -f /opt/xnlh/data/logs/trading.log`
- 确认 `POLL_INTERVAL_SECS` 生效（默认值已由 45 改为 1，行为不变）
- WS/REST 竞态修复生效：观察是否仍有"给已平仓位补挂 SL"的孤儿单告警

### Phase 3 —— 翻开做空

把 `quant/xnlh-real.service` 的 `ALLOW_SHORT=0` 改为 `1`，重新部署（仅 service 变更 + restart）。
确认日志变为 `[Engine] 方向范围: 双向 (多 + 空)`。

建议先小资金 / 少标的灰度，再逐步放开。

---

## 3. 观察清单（翻开后重点盯）

| 项 | 怎么看 | 警戒线 |
|:---|:---|:---|
| 空头成交笔数与胜率 | 见下方 SQL | 胜率显著低于多头 → 考虑回退 |
| 空头合计盈亏 | 见下方 SQL | 持续为负且扩大 |
| 交易总频次 | 与灰度前对比 | 应接近翻倍（预期内，但需确认手续费/滑点可控） |
| 回撤 / 熔断 | `breaker` 状态、MDD | 触发熔断即停 |
| 空头反弹止损 | 日志 `exchange_sl` / `stop_loss` | 09-14 曾出现三笔反弹止损 -18.674 USDC |
| 孤儿 SL 告警 | 日志 `orphan` / doctor 报告 | 竞态修复后应消失 |

```sql
-- 空头 vs 多头表现（云端 /opt/xnlh/data/trading_log.db）
SELECT direction, COUNT(*) n, ROUND(SUM(pnl),3) pnl,
       ROUND(100.0*SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END)/COUNT(*),1) win_pct
FROM trades GROUP BY direction;

-- 按日看空头
SELECT substr(ts,1,10) d, COUNT(*) n, ROUND(SUM(pnl),3) pnl
FROM trades WHERE direction='SHORT' GROUP BY d ORDER BY d;
```

---

## 4. 回滚

### 快速降级（秒级，不换二进制，首选）

`ALLOW_SHORT` 的设计目的就是这条路径 —— 比回滚二进制快得多：

```bash
sudo systemctl edit xnlh-real        # 写入：
#   [Service]
#   Environment=ALLOW_SHORT=0
sudo systemctl restart xnlh-real
```

drop-in 是独立文件，**不会被 `deploy_rust_binary.py` 覆盖**，且优先级高于主单元。
语义边界：**只拦新开空仓**，已持有的空仓照常按规则出场、照常补挂交易所 SL ——
不会出现"开关一关，存量空仓变成无人看管的裸敞口"。

### 完整回滚（换回旧二进制）

需要旧二进制备份；`deploy_rust_binary.py` 部署时会先备份 service，
二进制回滚需人工取回旧产物后重新执行部署脚本。

---

## 5. 相关文档

- 交接底稿（2026-09-20 时点快照）：`HANDOVER-20260920.md`（HND-001）
- 决策与根因：`DECISIONS.md` → DEC-20260920-01..05
- 方向契约：`RUST_ENGINE_CONTRACT.md` → 三·六、交易方向范围
- 参数冻结：`quant/backtest/presets.py`（body=0.55 / wick=0.38 / hold=3h / enable_sweep=false）
- 运维操作（SSH/代理/日志/部署）：`OPS_NOTES.md`（OPS-001）
