---
doc_id: REP-009
title: Hyperliquid 执行链路白盒审计与修复闭环报告 (T-22 ~ T-24)
type: log
status: active
owner: quant-team
created_utc: 2026-09-12T09:40:00Z
updated_utc: 2026-09-12T09:40:00Z
supersedes: null
related:
  - quant/docs/TASK_BOARD.md
  - quant/hl/README.md
  - quant/docs/DECISIONS.md
---

# Hyperliquid 执行链路白盒审计与修复闭环报告 (T-22 ~ T-24)

> **执行日期**: 2026-09-12 (HL 主网割接日当天, 美股周末休市空仓窗口)
> **一句话结论**: 只读白盒审计定谳 6 项发现并全部登记任务板; P0×1 + P1×2 当日修复、当日部署云端生效 (healthcheck 13/13 PASS); P2×3 转周一 (2026-09-14) 实弹实证。全程零生产事故, 部署一次 fail-closed 拦截 + 二次成功。

---

## 一、背景与方法

- **触发**: 割接上线后, 用户对"替换交易所可能出问题"提出专项检查要求。
- **方法**: 纯只读白盒审计。范围 = `quant/hl/broker.py` (930 行全文) + `quant/trading/engine.py` 出场/对账路径 + `quant/trading/exit_rules.py` + `quant/run_real.py` 进程锁与数据馈送; 并以双门禁基线复核兜底 (`code_check.py` 7/7, `healthcheck.py --quick` 13/13)。
- **纪律**: 审计期间零代码改动; 全部发现先登记 TASK_BOARD 第七节 (T-22 ~ T-27, 精确到文件行号) 经用户拍板后逐件实施 ("一件一件来")。

## 二、审计发现清单 (6 项)

| 编号 | 严重度 | 发现 | 根因定位 | 处置 |
|:---:|:---:|:---|:---|:---|
| T-22 | **P0** | 交易所侧 SL/TP 触发出场永远拿不到真实成交价, 落账退化为 mark 价估算 (estimated 标记) | 引擎对账调用 CCXT 遗留接口 `_ccxt_symbol` / `.exchange.fetch_my_trades` (engine.py L1733/L1791/L2446/L2461), HL broker 与 SDK Exchange 对象均不存在 → AttributeError → `_reconcile_fallback_exit` 估算路径 | ✅ 当日修复 |
| T-23 | **P1** | 止损触发单零滑点缓冲: limit_px = triggerPx, 跳空急杀时 IOC 无法成交, 仓位裸奔至 300s 巡检重挂 (重挂同样零缓冲可循环失败) | broker.py `submit_stop_loss` 未按 HL "触发市价单 limit_px = 滑点上限" 语义放宽 (入场/平仓 IOC 单已有 ±5% 缓冲, 唯独止损遗漏) | ✅ 当日修复 |
| T-24 | **P1** | Plan C 保本锁是引擎侧软执行: 交易所 SL 钉死在开仓初始价, +0.2% 保本位无任何挂单保护; 轮询间隙急杀可从 +1.5% 直穿保本位奔 -3% 灾备单; 引擎宕机窗口保本锁完全失效 | `set_stop` 仅入场写一次 (engine.py L1370), exit_rules 三段式状态机只在引擎内存判定, 无任何代码把保本价同步上链 | ✅ 当日修复 (用户提议方案) |
| T-25 | **P1** | 持仓期 equity 口径盲区: get_balance 只读主 DEX marginSummary, xyz 持仓的保证金占用与 uPnL 不进 equity; 现货注资时 equity = 静态现金 | broker.py `get_balance` 未跨 DEX 聚合 (L250-291); 回撤熔断对浮亏不敏感、复利 sizing 用现金口径 | ⏳ 待首仓实测 HL 多 DEX accountValue 语义后定聚合口径 |
| T-26 | **P2** | 手续费三处口径打架: broker 属性 0.045% / 成交费硬编码 0.035% / 回测基线 0.009% | 割接期间三处独立演化未对账 | ⏳ 待首笔成交 userFills 反查真实费率; 若 ≠0.009% 则 +32.97% 基线费率假设须重验 |
| T-27 | **P2** | `_cancel_existing_trigger_orders` 走普通 open_orders 端点, 可能不返回触发单 → 换损时旧 SL 撤不掉造成双单并存 | broker.py L748 未用 `params={'stop': True}` 通道; 有 reduce-only 语义 + OID 级巡检双兜底, 风险有限 | ⏳ 待周一实弹 frontendOpenOrders 对照实证 |

**审计确认可靠的部分** (有代码 + 单测证据, 不再赘述): 多 DEX 持仓聚合 (含 xyz)、统一账户现货兜底、IOC 限价映射、Cloid 幂等反查、$10 最小名义门禁、szDecimals 截断、Cross 2x 杠杆设置及 Isolated 降级、300s SL/TP 在位巡检、启动对账裸奔保护、SUBMITTED 看门狗、EOD 硬平仓、flock 进程锁。

## 三、修复实施 (按依赖序 T-23 → T-22 → T-24)

### 1. [T-23] 止损触发单滑点缓冲 — commit `5f54267`
- `submit_stop_loss`: 卖平多 limit_px = triggerPx×(1−0.02), 买平空 ×(1+0.02), 经 `round_px` 取整; **triggerPx 保持精确** (触发条件不变, 正常成交价不变, 只是允许 2% 簿内滑动换"保证出场")。
- `submit_take_profit` 有意不动: GTC 限价单的 limit_px 即目标成交价。
- 单测: 原用例补 limit_px 断言 + 新增空头方向回归用例。

### 2. [T-22] 对账 CCXT 兼容层 — commit `1be061d`
- broker 新增 `_ccxt_symbol` (SymbolResolver 归一) 与 CCXT 风格 `fetch_my_trades` (底层 HL 官方 `userFills`; since>0 走 `userFillsByTime`, 与引擎"只取入场之后成交"的 SAMSUNG 幽灵账护栏天然对齐); 输出字段严格按引擎聚合契约 (id/timestamp/price/amount/fee.cost/side), 单笔解析失败跳过不阻塞整批。
- 引擎仅两处调用路径改动 (直呼适配器)。**从此交易所侧触发出场落账 = 真实成交价 + 真实手续费**。

### 3. [T-24] Plan C 保本锁上链 — commit `c661c74`
- 引擎新增 `_arm_exchange_breakeven_stops`, 挂在 `check_exits` 出场判定之后 (本周期即将出场的标的跳过, 防挂了就撤)。
- 激活条件与 `exit_rules.evaluate_exit` **逐字一致** (trailing>0 且 be_threshold>0 且 peak_pnl≥1.5%); 空头分支 be_price=entry×(1−be_buffer) 已预留。
- **幂等锚点 = 持久化 `stop_{sym}` 价格比较** (多头 current_stop ≥ be_price 即已武装): 不引入新状态键、重启天然自洽、天然满足只紧不松。
- 武装成功才 `set_stop(be_price)` + 条件单记录更新 (堵住"300s 巡检把保本单退回 -3% 初始价"的坑); 失败下周期自然重试, 交易所 SL 维持原价不裸奔。
- trailing 仍由引擎按 1H bar 峰值管理 (双层结构: 保本线=交易所侧地板, trailing=引擎侧更紧执行), 峰值不上链防频繁撤挂制造无保护窗口。回测引擎零改动, 三基线 (+32.97%/+9.07%/+16.53%) 零漂移。

**测试与门禁**: 每件独立单测, 最终全量门禁 7/7 (174 单测, 较审计前净增 5 个)。

## 四、顺带发现与加固

1. **r11 幂等测试假绿 (测试基建真缺陷)**: `test_engine_fixes_20260816.py` 直写本地持久化 `trading_log.db`, r11 用例历史上依赖"上次运行残留的幂等事件恰好让计数为 1"的偶然态空转通过; 本次被真实状态打破后暴露。已加运行前自清理前缀 + 手术式清除本次污染行。**系统性提示**: 该文件全部用例均直写持久库, 建议(conftest 级测试库隔离)后续立项。
2. **文档漂移 ×2**: SYSTEM_MANUAL.md 残留旧池行 (SAMSUNG/DRAM/KORU/LITE/ORCL, 且违反瞬态数字不入文档铁律); trading/README 所指 `hyperliquid_broker.py` 实际位于 `quant/hl/broker.py`。留待下次文档维护。
3. **工作树卫生**: 4 commits 治理 (垃圾清理: `_ablation_out` 删除、universe.db.bak 移入 backup 归档、.gitignore 补 `quant/data/backup/` 与 `*.db.bak`; 16 份研究中间报告按"债务显式登记"原则入库)。

## 五、git 沉淀 (全部推送 GitHub, WSL 通道)

| commit | 内容 |
|:---|:---|
| `915fd2d` | feat(hl): 主网割接 + 选股管线 100% 原生化 (43 文件) |
| `435fd40` | docs: STD-001 文档治理 (30 文件) |
| `5fd5ac6` | research(hl): 挖掘会话产物归档 (~40 文件) |
| `7bc2466` | docs: backtest README 补漏 |
| `5f54267` | fix(hl): T-23 止损滑点缓冲 |
| `1be061d` | feat(hl): T-22 对账兼容层 |
| `c661c74` | feat(hl): T-24 保本锁上链 |
| `27b6a53` / `e5aa20c` | docs: 任务板部署状态同步 |

## 六、部署与验收

- **第一次尝试 fail-closed**: SSH 至 8.219.7.110:2222 超时 (家宽直连被掐的已知问题), 上传阶段中止, 服务器零改动 — fail-closed 机制有效。
- **TUN 恢复后重跑**: 增量 75 文件上传、MD5 75/75 一致、xnlh-real + xnlh-dashboard 双重启。
- **验收**: `healthcheck.py --quick` **13/13 PASS** — 引擎循环 0.7 分钟前活跃、近 200 行日志无 CRITICAL/Traceback、池五标的完整 (ARM/MRVL/NBIS/SAMSUNG/SNDK, precision_ok)、本地↔云端代码 MD5 全一致 (新代码确认生效)。

## 七、2026-09-14 (周一) 实弹观察清单 — 首仓即验收

1. **T-23**: 开仓后交易所 SL 挂单价 = 触发价 ±2% 缓冲。
2. **T-24**: 浮盈峰值过 1.5% → 日志出现 `Plan C breakeven stop ARMED`, 交易所 SL 上移至 entry+0.2%; 引擎宕机时保本单仍由交易所执行。
3. **T-22**: 若发生触发出场 → `trades` 行不带 estimated 标记、fee 为真实值。
4. **T-27**: 换损时旧触发单是否被干净撤掉 (frontendOpenOrders 对照)。
5. **T-26**: 首笔成交 userFills 反查真实费率, 核对 0.009% 回测假设。
6. **T-25**: 首仓期间观察面板净值是否随浮盈亏变动 (跨 DEX 聚合的实测前提)。

## 八、遗留

- T-25 / T-26 / T-27 三项均为"首仓后实证"类, 无需预改代码; 若 T-26 实测费率 ≠ 0.009%, `backtest_hl_baseline` 费率假设须重验并重跑基线。
- 测试库持久化问题的系统性治理 (conftest 级隔离) 建议后续立项。
- 观察期评审点 2026-09-23 不变; 本报告所有修复均为执行层, 未触碰信号/参数/风控阈值, 不影响评审基线口径。
