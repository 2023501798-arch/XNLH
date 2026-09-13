---
doc_id: TSK-001
title: XNLH 项目任务总看板与模型交接港
type: task
status: active
owner: quant-team
created_utc: 2026-09-08T00:00:00Z
updated_utc: 2026-09-13T09:14:22Z
supersedes: REP-002
related:
  - quant/docs/STATUS.md
  - quant/docs/CUTOVER_SOP_HL.md
---

# XNLH 项目任务总看板与模型交接港 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港 (Handover Dock)  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-09-13 13:00 CST (05:00 UTC)


---

## 本次整改验收说明（2026-09-13，本地未发布）

本节优先于下方历史快照。下方的 DONE、零 P0/P1、生产冻结、旧池与旧测试数字是历史记录，不代表本轮工作树已经合入或部署。

- 本轮范围：TASK_BOARD 缺陷与用户追加的 R01–R12。修改执行/账本、行情采集、验收脚本、部署防护、面板来源与鉴权、Rust 门禁及数据质量；未操作生产账户、未部署、未上传或清理生产数据库。
- 状态分层：`coded` 是工作树改动；`tested` 仅限证据文件指定的代码指纹、场景和环境；`merged` / `deployed` / `observed` 本轮均未完成。日期到期和方法存在不是验收证据。
- 验证证据：`outputs/risk-review-20260913/verification.json` 保存源码 SHA-256、每项命令、退出码与执行时点；`verified-tests.xml` 为测试明细；`修复与验证报告.html` / `修复与验证报告.md` 为逐项说明。以这些文件的实际结果为准，不沿用历史 7/7 或 13/13。
- 已编码并进入隔离回归：资金费现金流接口和常规退出净额、交易生命周期去重、出场原因按 OID 归因、保本恢复意图、精度与零保证金、日报日期/回撤/空敞口、fills 待确认、报价 venue/TTL、采集重试预算、分钟跨片合并、旧部署 full 路径阻断、共享 manifest、Rust 运行时门禁及 CLI 拒绝忽略参数。
- 仍有发布阻塞：R03 全退出路径统一提交/熔断恢复、R04 pending 的自动重启恢复与极端部分成交、R05 干净环境/真实备份恢复/TLS 验收、R07/T-19 多策略版本化 schema 迁移、R08 全库网格核验、R09 事件级成交回放、R11 研究复验。详见报告的逐项残留，禁止笼统宣称无 P1。
- T-16 仅完成条件单状态访问器等首批抽取；T-18/T-19 未完成；T-10 未执行测试网下单；T-25 保留真实持仓复核；T-42 非 KR/US 策略会话与 T-46 归档策略未实施。T-47/T-49/T-51/T-52 均为多子项任务，不因其中一项修复而整项 DONE。
- 发布必须另行确认。鉴权与 loopback 监听变更要求先准备 TLS 反向代理或受控隧道；分钟聚合旧库必须迁至新空库重建核对，不原地覆盖历史聚合；新因子不可直接上线。

## 📍 一、模型交接港与即时运行断点 (Active Handover Dock)

> **给接管者（无论是新模型、新会话还是用户本人）的 30 秒冷启动说明**：  
> 接管本项目时，**先读本节**。本节记录当前系统最真实的物理状态、正在运行的窗口、以及下一步最精准的开工指令。

### 1. 生产实盘当前系统状态与观测方法
- **运行宿主**: 阿里云新加坡独立服务器 (`admin@8.219.7.110:2222`)，`xnlh-real` + `xnlh-dashboard` active，运行于 **Hyperliquid L1 Mainnet**
- **账户与账本**: 历史币安数据库已完整备份并下行留存；云端就地初始化纯净新库 `trading_log.db`，由 Trade #0 真实起步；资金运行于统一账户 (Portfolio Margin)，现货 USDC 充当全局保证金，由 `broker.py` 自动识别读取
- **账户净值与持仓**: 瞬态数据直接通过标准运维体检命令实时拉取，文档严禁沉淀静态账本快照：
  ```bash
  python quant/scripts/healthcheck.py --quick  # 查看净值、持仓、数据保鲜与池状态
  python quant/scripts/compare_trades.py      # 查看最近逐笔实盘成交与对账单
  ```
- **标的池与轮换**: 由 `quant/universe/` 驱动的 14 天全自动滚动轮换池，单一事实源存储于 `trading_log.db: pool_symbols` 表。当前池为 `ARM, MRVL, NBIS, SAMSUNG, SNDK`（上次轮换 2026-09-08，下次轮换 2026-09-22 12:00 UTC）
- **选股管线原生化**: 彻底拔除币安 API 外部调用，全量收敛至 Hyperliquid 102 标的与 VIP0 费率（`FeedWatcher` + `candleSnapshot` API）
- **风控并发门禁**: **`max_positions=5`** (已完成热修与白盒测试，支持 5 标的满额并发)
- **市场大盘门禁**: `Breadth Gate` (周频大盘宽度判定，ON 拦截开仓，OFF 正常放行) 与 `Holiday Guard` 自动值守
- **告警与监控**: 实时作战面板 `:5002` + Telegram Bot (`@XNLH_bot`) 开平仓与异常全自动推送

### 2. 核心工序与排期
- **T-01 ~ T-12, T-21**: Hyperliquid 生产割接、统一账户适配与选股原生化已全量闭环 `[DONE]`。
- **实盘前向观察期**: 2026-09-12 点火启航，目标累计 50 笔真实成交，观察期评审点定于 2026-09-23。
- **T-16 / T-18 / T-19**: 割接后架构治理与投研课题（ER24 只读回填、Universe 选股接口解耦、引擎持久化解耦）。
- **T-22 ~ T-31**: 2026-09-12 两轮 HL 白盒审计（ZCode）产出的修复批次。第一轮执行链 6 项 (T-22~T-27, 详见 REP-009)；第二轮 HL 基建/引擎数学/选股管线迁移残留 3 方向 (T-28~T-31)。两轮 P1 均当日修复部署，P2 实证类转首仓观察，P3 记录备查，详见第七节。
- **首仓实弹盯盘 (2026-09-14)**: 美股开盘后首个交易全生命周期盯守：开仓 → 交易所 SL/TP 挂单确认 → 保本激活（T-24）→ 触发 → 落账核验（T-22 完成后 trades 行不得带 estimated 标记）。

### 🔨 活动交办 (2026-09-12 19:50 UTC → 并行会话): 回填全宇宙 30 天 K 线并武装面包度门禁

> **背景**: 面包度门禁当前双盲 —— ① 新账本无 `breadth_gate_state` 行，引擎缺键静默失效（实测 engine.py L899：缺键不告警，仅读取异常才告警）；② 非池标的断粮（alpha_os 非池停 09-08 / hyperliquid_1h 非池停 09-06），`check_breadth.py` 实测 `[FAIL] 宇宙数据覆盖不足`，最近有效判定日停在 09-01。周二 200h 窗只能缩洞不能接齐（洞 9 天 > 窗增量 8.3 天），**主动 720h 回填是周一开盘前装回灾难保险的唯一路径**。

**任务书（用户口谕，ZCode 交办前已实测修正两处）**：

1. **改造 `quant/scripts/backfill_hl_history.py`**：新增 `--universe` 参数（与 `--symbols`/`--pool` 并列），经 `hl_meta.json`/`SymbolResolver` 解析全部 HIP-2 美股标的（~102 只，`is_hip2=True` 或 `name.startswith('XYZ-')`）；严格复用 `FeedWatcher.sync_candles_to_db(symbols, hours, target_db)`（已实测存在，幂等 INSERT OR REPLACE）；`--hours 720`；单标的失败退避重试后跳过并记录，绝不中断整批。
2. **本地回填与核验**（WSL）：`python3 quant/scripts/backfill_hl_history.py --universe --hours 720` → `python3 quant/scripts/check_breadth.py`（覆盖度 cov≥80%、算出今日 B 值）→ `pytest quant/tests/ -q` 无回归。
3. **云端部署与同步回填**：`python3 quant/scripts/deploy.py` → 云端执行回填与核验（ssh 走 2222，注意 `XNLH_DATA_DIR=/opt/xnlh/data` 环境变量与 cron 同款）→ `healthcheck.py --quick` 13/13。
4. **汇报**：改了什么 / cov 与 B 值 + 体检结果 / 残留。

**⚠交办前实测修正（务必读）**：
- **`check_breadth.py` 目前只判不写**（全文无 shadow_state 写入路径）——"B 值写入 shadow_state"需实现：给 check_breadth 加 `--write` 或复用 run_daily step4.6 的判定写库函数，**JSON 结构必须镜像引擎读取契约**：`{'state': 'ON'|'OFF', 'day': 判定日, 'cycle': {'trigger': ...}}`（engine.py L898-905 消费）。写库后引擎下周期自动生效，**无需重启**。
- **feed_watch 无 429 退避**（P3 在案，feed_watch.py:67-81 非 200 无间隔连打 3 次）——102 标的批量回填前请顺手补退避，防限频风暴。
- 数据现状口径：非池标的 alpha_os 停 **09-08**、hyperliquid_1h 停 **09-06**（"停在 09-01"系最近有效判定日而非数据终点）。
- 完成后本任务标记 `[DONE]` 并回填汇报至本节。

**✅ 执行完成 (2026-09-12 15:55 UTC, 执行者 = ZCode 本会话, 用户改派)**:
- `backfill_hl_history.py --universe` (新增 `--universe`, 经 `SymbolResolver.list_hip2_symbols()` 解析 119 只 HIP-2) → 本地+云端 alpha_os 720h 回填 **PASS=103** (16 只 FAIL 均为上市 <72 根的新标的, 预期内), 零断层;
- 途中排障: 用户 TUN 开启时 DNS 解析为 Fake-IP (198.18.0.0/15), 新加的 SSRF 防护按 `is_private` 拒绝致全量空返回 → 依 `55237fa` 裁决改用 `client._is_forbidden_ip` (Fake-IP 放行), 并补齐 https+HL 域名白名单+IP 公网校验 (Mimosa 要求);
- **两个额外根因修复** (周二 step46 同样会盲): ① load_breadth 对 XYZ-/清洁双命名未归并 → 任意单日 cov≈50%; ② 币安时代冻结遗留标的占 cov 分母 (102/179)。现宇宙对齐 HL HIP-2 股票 102 只;
- `check_breadth.py --write` (新增): step46 同源 judge() → 引擎镜像落库 (FAIL 不写= fail-closed), 附 `align_universe` 参数 (合成单测逃生口);
- **判定结果**: **B=51% (7d 58%, -7pp) | 状态 OFF | 新触发 False** — 市场降温中但 7d 跌幅未达 -10pp 触发线, 门禁在位监视; 本地+云端 shadow_state 均已落库, 引擎下周期生效;
- pyo3 黄金值随数据完整性重盖 (545.34→544.46 / 606.10→615.73 / 648.32→657.66, 根因=Rust 门禁内部面包度数据补全改变拦截判定), breadth_judge 合成用例加 `align_universe=False`;
- 验收: 全量 182 单测绿, code_check 7/7, 部署成功, healthcheck 13/13 PASS。

### 🔨 全仓生产审计闭环与高频采集上线 (2026-09-13 05:00 UTC)

- **全仓生产代码七轮逐行审计闭环**:
  - 覆盖 `trading` 8363 行 + `hl` 2780 行 + `universe` 5870 行 + `backtest/config/core/dashboard/cron-scripts` ~4000 行 ≈ **2.1 万行代码逐文件过完**。
  - 累计立项 T-38~T-52：其中 T-38 (杠杆比对锁死)、T-48 (Cloid 成交均价)、T-50① (回测报表 TP 8% 标头) 三项已修并部署；其余 9 项 P3（含 T-52① `PARAM_HASH` 补 TP 槽位、T-52② `market_calendar` KR 标的收敛防秋夕假日）全量排入 2026-09-19 周六 T-16 架构重构批次。零 P0/P1 残留，实盘主代码完全冻结。
- **高频行情采集器 `xnlh-market-collector` 上线与增量同步工具**:
  - 云端轻量常驻服务 `xnlh-market-collector.service` 改造上线，内存 ~71.5MB，14 天滚动 TTL 自动清理。
  - 1Hz 轮询 20 只达标活跃标的（4 只韩股 + 16 只美股）L2 盘口深度与成交，追加式 Gzip 流落盘。
  - 交付本地一键增量拉取与降采样入库脚本 `quant/scripts/sync_market_data.py`，1 分钟聚合写入 `quant/data/market_summary.db`，精确标记 `in_sess`（盘中=1，休市/周末=0），支持命令行 `--summary` 统计看板。
- **投研模块分工交接**:
  - `quant/research/` 模块已与生产主干完全物理隔离，后续策略与因子研究工作交由专用量化模型承接推进。

### 🔨 T-16 迁移批执行排程定档 (2026-09-19 ~ 09-20 周末两日批，全量完成收编项)

- **排期原则**: 赶在 09-23 判决会前全量清账；09-14~18 盘中代码严格冻结，只记录不修；每次状态层搬迁均需复跑 `compare_trades.py` 确保逐比特同源。
- **Day 1（周六 09-19）—— 资金费 + 状态层抽取 + 执行链 P3**:
  1. **T-39 资金费入账（首件工序）**: HLBroker 实现 `fetch_funding_rate_history`（底层 `info.user_funding_history` 按 coin+时间窗过滤），对接 `_execute_exit` 调用点并补齐单测，闭合账本资金费口径。
  2. **T-16 阶段一（状态层抽取）**: 将 `engine.py` 散落的 `_save_peak_price` / `_save_order` / `_load_state` 等样板代码迁入 `state.py`，保持接口签名不变；每次搬迁运行 `compare_trades.py` 验证逐比特同源。
  3. **执行链 P3 批**: T-40（尾部 try 包裹 + 幂等键扩 `position_closed`）、T-43（floor 加 epsilon 容差）、T-44（set_stop 失败补 CRITICAL 告警）。
- **Day 2（周日 09-20）—— 口径/卫生批 + Rust 统一 + 全链验证**:
  4. **口径批**: T-41（平仓原因按触发单 tpsl 属性定因）、T-45（exposure 实算或删字段）、T-52①（PARAM_HASH 加 tp 段并换代）。
  5. **KR 清单三源收敛**: T-51① + T-52② 收敛为单一事实源（`signal_builder` 为权威源，`config.py` 与 `market_calendar` 回退表改引用）。
  6. **卫生批**: T-46（event_log 归档）、T-47/T-49（死代码清理与注释修正）、T-50②（报表头改预设插值 + rust CLI 路径收口）。
  7. **T-53**: Rust 门禁改读 DB 动态周期（或显式快照语义），cargo 重编译 + `compare_rust_py` 位级对账复跑通过。
  8. **全链收口**: pytest 全量 + code_check 7/7 + healthcheck 13/13 + deploy 云端 MD5 验证。
- **两日批边界**:
  - 阶段二（Rust 状态机下沉）不在此次周末批内，待阶段一稳定后再排。
  - 09-20 收工时，未闭环任务仅保留 T-10（待归档）、T-25（首仓后当场闭环）、T-18/T-19（离线课题）四项。

### 3. 下次会话开工入口命令
```bash
# 1. 验证本地代码与测试门禁 (WSL 环境)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/scripts/code_check.py --skip-blind"

# 2. 验证云端实盘健康状态
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/scripts/healthcheck.py --quick"
```

---

## 🎯 二、任务全景矩阵 (Task Matrix)

| 编号 | 优先级 | 任务分类 | 核心目标与交付物 | 依赖与前置 | 推荐开工窗口 | 状态 |
|:---|:---:|:---|:---|:---|:---:|:---:|
| **T-13** | **P2** | UI 修缮 | `panel.css` 补齐原版 Toast 样式，消除顶部大白字并恢复毛玻璃胶囊动画 | 无 | 周三晚间 | `[DONE]` |
| **T-14** | **P0** | 架构治理 | 编写 `param_audit.py` 运行时白盒审计 (26项)，挂入 `code_check.py` 杜绝参数断链 | 无 | 周三晚间 | `[DONE]` |
| **T-15** | **P1** | 架构治理 | 将 `quant-rs` 硬编码日期抽离为 `breadth_gate_windows.json` 静态数据 | 无 | 周三晚间 | `[DONE]` |
| **T-01** | **P0** | 环境就绪 | 新加坡云端 `.venv` 安装 `hyperliquid-python-sdk` / `eth-account` | 无 | 周五下午 | `[DONE]` |
| **T-02** | **P0** | 环境就绪 | `deploy.py` 自动收编 `quant/hl/*.py` 文件并纳入部署计划与全量校验 | 无 | 周三晚间 | `[DONE]` |
| **T-03** | **P0** | 流动性门禁 | 编写 `audit_hl_liquidity.py` 审核 HL 主网 L2 深度，产出滑点合格白名单 | 无 | 周三交付/周四实测 | `[DONE]` (09-10 实测 5/5 PASS) |
| **T-04** | **P0** | 交易执行 | 适配 HL 协议层 $10 USD 最小名义与 `szDecimals` 向下截断防废单 | 无 | 周三晚间 | `[DONE]` |
| **T-05** | **P1** | 数据流 | 改造 `run_real.py` 支持按 `EXCHANGE_TYPE` 切换 HL K 线源 | 无 | 周三晚间 | `[DONE]` |
| **T-06** | **P1** | 哨兵管线 | 为 HL 标的实现 `BarWatch` 闭合 bar 纳秒级唤醒机制 | 无 | 周三晚间 | `[DONE]` |
| **T-07** | **P1** | 选股桥接 | 改造 `pool_bridge.py` 接入 `SymbolResolver` 解析 HL 精度四件套 | 无 | 周三晚间 | `[DONE]` |
| **T-08** | **P0** | 账本管理 | SCP 下行备份币安历史数据库，云端就地初始化纯净新 `trading_log.db` | 割接停服 | 周六割接 | `[DONE]` (09-12 备份下行+空库就绪) |
| **T-10** | **P0** | 端到端演练 | 运行 `testnet_rehearsal_hl.py` 在 HL Testnet 完成小额真机开仓平仓全闭环 | T-01~T-04 | 周三交付/周五实测 | `[SCRIPT_READY]` |
| **T-11** | **P0** | 测试网演练 | 生成 Agent 钱包，在 Testnet 完成开仓、止损、保本、平仓端到端闭环 | T-01~T-10 | 周五下午 | `[BYPASS_MAINNET]` (用户直接完成主网点火) |
| **T-12** | **P0** | 主网点火与割接 | Master 钱包授权 Agent，入金，解开 `LIVE_TRADING_ENABLED` 物理锁 | 实盘正式由 HL 主管线接管 | 周六割接 | `[DONE]` (09-12 Agent已授权，引擎实时轮询) |
| **T-21** | **P0** | 选股原生化 | 彻底消除币安 fapi 外联，选股/保鲜/回测全量收敛至 Hyperliquid 102 标的与费率 | 无 | 2026-09-12 | `[DONE]` (09-12 本地云端全通) |
| **T-22** | **P0** | 执行链路修复 | HL 外部平仓对账 CCXT 兼容层: broker 补 `_ccxt_symbol` + 基于 `userFills` 的 `fetch_my_trades`，交易所侧 SL/TP 出场取回真实成交价与真实手续费，杜绝 estimated 估算落账 | 无 | 2026-09-14 美股开盘前 | `[DONE]` (09-12 已部署云端生效, 体检 13/13 PASS) |
| **T-23** | **P1** | 执行链路修复 | 止损触发单 limit_px 滑点缓冲 (±2% 按方向放宽并按精度取整)，消除急杀跳空时止损单无法成交的裸奔窗口 | T-24 前置 | 2026-09-14 美股开盘前 | `[DONE]` (09-12 已部署云端生效, 体检 13/13 PASS) |
| **T-24** | **P1** | 风控升级 | Plan C 保本锁上链 (2026-09-12 用户提议): peak_pnl≥1.5% 激活后把交易所 SL 替换为 entry±0.2% 触发单，幂等 be_armed + set_stop 同步，trailing 保持引擎侧双层结构 | T-23 | 2026-09-14 美股开盘前 | `[DONE]` (09-12 已部署云端生效, 体检 13/13 PASS) |
| **T-25** | **P1** | 执行链路修复 | `get_balance` 跨 DEX 聚合: 持仓期 equity 计入 xyz 仓位保证金占用与 uPnL (先实测 portfolio margin 多 DEX accountValue 语义防双计) | 首仓实测 | 2026-09-14 首仓后 | `[TODO]` |
| **T-26** | **P2** | 口径治理 | 手续费全端口径统一为 VIP0+4%邀请码折扣（Taker 0.0086% / Maker 0.0029%）：broker 默认与成交费剔除 0.035% 硬编码、选股与回测基准 100% 对齐 | 无 | 2026-09-12 | `[DONE]` (09-12 用户注入实证费率, broker/选股/回测基线全面对齐, 见 DEC-20260912-03) |
| **T-27** | **P2** | 执行链路实证 | `_cancel_existing_trigger_orders` 所用普通 open_orders 端口是否返回触发单实证；不含则切换 frontendOpenOrders 通道 | 首仓实测 | 2026-09-14 实弹实证 | `[DONE]` (09-12 并行会话 `808df5b` 代码闭环: 撤旧改走 stop 参数通道+OID 去重+isTrigger 判定, cancel_all_orders 同步双通道) |
| **T-28** | **P1** | 数据完整性 | 周频刷新窗 72h→200h：修复"每周 96h 永久数据洞"（选股主源 + alpha_os 双中招，assert_fresh 只看 MAX(ts) 对中段空洞失明） | 无 | 2026-09-15 cron 前 | `[DONE]` (09-12 修复落地, 经并行会话 `0781e8d` 入库) |
| **T-29** | **P1** | 门禁治理 | code_check DATA 门禁源 stock_perp.db→hyperliquid_1h.db：旧库冻结 09-16 起门禁恒红且修复指令失真 | 无 | 2026-09-15 前 | `[DONE]` (09-12 修复落地, 经并行会话 `0781e8d` 入库) |
| **T-30** | **P1** | 执行精度 | round_sz 浮点丢档修复（floor 前加随商放大的相对容差）— 实测 1.13/0.01=112.999... 致平仓多丢一档留残仓 | 无 | 2026-09-14 开盘前 | `[DONE]` (09-12 修复+回归单测落地, 经并行会话 `0781e8d` 入库) |
| **T-31** | **P1** | 静默失效治理 | ①hl_meta.json 加载失败零日志→CRITICAL 日志 ②run_real HL 路径启动时池内符号寻址校验 fail-closed ③signer 主网无私钥严禁静默降级随机钱包→raise | 无 | 2026-09-14 开盘前 | `[DONE]` (09-12 修复+单测落地, 经并行会话 `0781e8d` 入库) |
| **T-35** | **P1** | 门禁武装 | 面包度门禁武装: 720h 全宇宙回填 (`--universe`) + feed_watch 429 退避与 SSRF 白名单 + check_breadth `--write` 引擎镜像 + 双命名归并与冻结遗留宇宙对齐 (根因: 双命名 cov 恒 50% / 遗留分母 102/179, 周二 step46 同样会盲) | T-28 | 2026-09-14 开盘前 | `[DONE]` (09-12 ZCode 执行: 本地+云端回填 103 PASS, B=51% OFF 已落库武装, 13/13 PASS) |
| **T-36** | **P1** | 实弹验收 | 主网金丝雀冒烟: $12 名义全链路闭环, 执行链四未知数当晚定谳 (费率 0.0086%/触发单/杠杆 2x/equity 含 uPnL) | T-22~T-24 | 2026-09-14 开盘前 | `[DONE]` (09-12 深夜执行, 总成本 0.0033 USDC, 详见七.14) |
| **T-37** | **P2** | 测试与运维 | ①pyo3 绝对黄金值改因果不变量断言 ②云端每日 gzip 备份例行 (trading_log+universe, 7 份周转, 已实跑验证) ③TP 参数平原 45 组扫描 (**PASS** 92.6%, 现役冻结) | T-33 | 2026-09-13 | `[DONE]` (①②③全部完成, ③详见七.15) |
| **T-32** | **P1** | 资产池治理 | 14D 生产资产池非轮换周物理冻结与守卫静默机制: `registry` 锁死转移, `run_daily` 节流跳过桥接, `guard` 静默防误报警 | 无 | 2026-09-15 cron 前 | `[DONE]` (09-12 落地, commit `d3669d4`, 云端体检 13/13) |
| **T-33** | **P2** | 策略治理 | 硬止盈阈值由 15% 收敛至 8% (Take Profit Optimization): 全端配置/回测/风控/引擎/Rust/门禁 100% 对齐 | 无 | 2026-09-14 开盘前 | `[DONE]` (09-12 落地, commit `09b5917`, 云端体检 13/13) |
| **T-34** | **P2** | 运维治理 | 云端环境深度巡检与杂物清理: 释放 ~500MB, 消除 5 项账外散落物, systemd 描述修正为 Hyperliquid L1 | 无 | 2026-09-12 | `[DONE]` (09-12 清理落地, 水位降至 19%, 体检 13/13) |
| **T-38** | **P1** | 执行链路修复 | 交易所侧 SL/TP 存在性检测死代码修复 (HL 原始字典≠CCXT 键名恒判 False) + 巡检愈合分支 (TP 成功 SL 失败的仓位整期裸奔缺口) + 补挂分支快照刷新防重单 | T-24 | 2026-09-14 开盘前 | `[DONE]` (09-12 修复+4 单测落地, code_check 7/7) |
| **T-39** | **P2** | 口径治理 | HL 资金费不入账: HLBroker 缺 `fetch_funding_rate_history` → 每笔 `funding_paid=0`, HIP-3 小时级资金费致策略口径系统性偏差、与账户口径对不上账; 修法=`info.user_funding_history` 按 coin 过滤 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-40** | **P3** | 防御加固 | `_execute_exit` 尾部 `event_log.position_closed` 无保护 + 对账幂等键 (P2-6) 只认 SL/TP 事件不认 position_closed → 尾部异常时可致重复记账; 修法=尾部 try 包裹 + 幂等键扩展 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-41** | **P3** | 口径治理 | 对账平仓原因按盈亏正负猜测 (engine `_reconcile_external_exit`): 保本单触发 pnl≈0 被随机记成 take_profit/fixed_sl, 污染出场类型统计; 修法=按触发单 tpsl 属性定因 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-42** | **P3** | 前瞻备忘 | 会话分类默认 US 时段 (13-20 UTC EOD): 现池全 KR/US 无恙, 未来池扩到非 KR/US 的 HIP-2 标的 (欧股/日股) 时段将错位 | 无 | 池扩展前 | `[TODO]` (挂引擎重构) |
| **T-43** | **P3** | 执行精度 | order_manager 下单量 floor 无相对容差 (T-30 同族, 保守方向: 仓位偶偏小一档); 修法=照抄 T-30 epsilon | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-44** | **P3** | 防御加固 | T-24 保本武装 set_stop 失败窗口: 状态 stop 滞留 → 后续重挂可把交易所 SL 退回开仓价 (违只紧不松); 修法=失败分支加 CRITICAL 告警 | T-24 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-45** | **P3** | 口径治理 | daily_report exposure_pct=成交数/5 假口径落库未上报表; 修法=实算或删字段 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-46** | **P3** | 运维卫生 | event_log 无保留策略 (~50万行/年), 数年后才成问题; 修法=按时间归档清理 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-47** | **P3** | 杂项打包 | portfolio_manager 注释失真 / exit_rules 签名默认 0.15 过时 / health.generate_daily_report 死代码 / bar_watch resolver 缺失静默空转 / signal_builder 数据洞 prev_bar 陈旧 (同码不分叉) | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-48** | **P2** | 执行正确性 | broker.fetch_order_by_client_id 终态回查已优先从 user_fills 取加权均价与实际量，若 fills 未抓到则以实时市价 get_price 兜底，彻底杜绝 IOC limitPx (mid×1.05) 缓冲价污染入场价与 SL/TP | 无 | 2026-09-14 开盘前 | `[DONE]` (09-13 落地, 补单测, 184 tests 绿, 门禁 7/7) |
| **T-49** | **P3** | 杂项打包 (hl) | signer 签名接口休眠 / rotation_driver 未接线 docstring 失真 / signal_auditor 未砍 forming bar / feed_watch 耗尽日志误导 / get_price mid vs mark 兜底差异 (观察) | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-50** | **P3** | 报数出处 | rolling_backtest 报表头 "TP 15%" 过时标签已修正为 8% `[PARTIAL_DONE]` (09-13 修复)；⚠新尾巴: 标签仍是 f-string 写死 "TP 8%" 非插值 DUAL_MODE_V20, 下次改 TP 会再过期 — T-16 重构时改从预设插值; `--engine rust` 硬编码相对路径与忽略 CLI 旗标留 T-16 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-51** | **P3** | 杂项打包 (universe) | KR_STOCK_CODES 双清单分叉 / quality_scorer 分布打印漏两态 / _fetch_page 逐标的重建 watcher / 等权缺数据标的现金拖累 (观察) | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-52** | **P3** | 杂项打包 (backtest/config) | PARAM_HASH 缺 TP 槽位 (TP 改版后影子账本溯源断裂) / market_calendar 回退 kr_seeds 缺 DRAM (第三份 KR 清单, 与 T-51① 同病) / symbol_pool 陈旧遗物 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-53** | **P3** | 双引擎一致性 | Rust 面包度门禁=编译期静态窗口快照 (止于 09-01) vs Python 动态 DB 扫描, 新暴跌窗口超出覆盖后 Rust 路径失去拦截 (官方数字路径不受影响); T-16 统一为 DB 读取 | 无 | 随引擎重构 (T-16) | `[TODO]` (挂引擎重构) |
| **T-16** | **P2** | 架构治理 | 主引擎状态层增量解耦 (`state.py`) 与 Rust 状态机硬化前置探索 (全量对账防漂移); **定档 2026-09-19~20 周末两日批 (09-13 用户拍板), 全量完成收编项 T-39~T-53 (T-39 排首, 赶 09-23 判决会), 每次搬迁 compare_trades 逐比特同源** | T-12 (上线后) | 09-19~20 周末 | `[TODO]` |

| **T-17** | **P1** | 研发沙盒 | 确立 `quant/research/` 规范与四道门禁，交付标准因子测试沙盒 `factor_lab.py` | 无 | 待办储备 | `[DONE]` (09-09) |
| **T-18** | **P2** | 状态特征研究 | ER(24) 只读特征回填与可用时点关联 (产出原系统交易收益/止损/大赢家分布报告，不改生产) | T-12 割接后 | 周六待办 | `[TODO]` (离线特征储备) |
| **T-19** | **P2** | 架构治理 | 策略适配选股评估插件化接口 (Universe Evaluator Decoupling): 解耦 `rolling_engine.py` 硬编码，库表扩展 `strategy_id`，打通 `BaseFactor` 独立滚动选股评估 | T-12 割接后 | 割接后待办 | `[TODO]` |
| **T-20** | **P1** | 架构治理 | STD-001 文档标准落地与全库上下文治理: 建立 INDEX/STATUS 单源，注入 37 份 YAML 页眉，清理冗余与过时手册 | 无 | 2026-09-11 | `[DONE]` |

---

## 三、Hyperliquid 集中割接执行方案 (2026-09-12 Go-Live)

> **执行结果**: **已于 2026-09-12 全流程执行完毕**。币安历史库已备份下行，云端纯净库 Trade #0 初始化就绪，Agent 签名授权激活，实盘正式由 Hyperliquid Mainnet 接管运行。以下 SOP 保留备查。

### 核心设计原则
1. **资产绝对自托管 (Self-Custody)**: Master 钱包（冷钱包/硬件钱包）离线保管资金所有权，生产服务器仅持有无提币权的 Agent 签名私钥。
2. **极简零侵入账本**: 彻底否决前端增加下拉框与 `?db=` 路由的多账本过度设计。云端历史库拉回本地永久留存，云端就地初始化空库从 Trade #1 起步，前端零修改直接平滑展示新曲线。
3. **周二轮换节拍不动**: 股票池自动轮换保持周二 12:00 UTC，割接时不改动定时任务。

### 周六 20 分钟标准割接 SOP (2026-09-12 美股休市期间)
```bash
# 【步骤 1: 关停币安服务并归档 (5 分钟)】
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110
sudo systemctl stop xnlh-real
cp /opt/xnlh/data/trading_log.db /opt/xnlh/data/backup/trading_log_binance_final_20260912.db
# 本地终端拉取备份归档:
scp -i ~/.ssh/xnlh-new -P 2222 admin@8.219.7.110:/opt/xnlh/data/backup/trading_log_binance_final_20260912.db ./quant/data/

# 【步骤 2: Agent 钱包生成与网页授权 (5 分钟)】
python quant/scripts/hl_setup_agent.py --new
# 控制台输出 Agent Address 与私钥
# 用户打开 https://app.hyperliquid.xyz/trade，连接 Master 钱包，点击 Approve Agent 授权公钥

# 【步骤 3: 云端就地初始化空账本与环境切换 (5 分钟)】
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110
# 写入实际入金净值 (如 500 USDC):
python /opt/xnlh/quant/scripts/init_trading_db.py --capital 500.0 --db /opt/xnlh/data/trading_log.db --clean
# 修改 .env 配置:
# EXCHANGE_TYPE=hyperliquid
# HL_AGENT_PRIVATE_KEY=0x...
# HL_MASTER_ADDRESS=0x...

# 【步骤 4: 启动服务与终检验收 (5 分钟)】
sudo systemctl start xnlh-real
python quant/scripts/healthcheck.py
# 确认 13/13 PASS，面板展示 Trade #0，资金 500U 待机就绪
```

---

## 🎨 四、UI 修缮与视觉细节规范 (Phase 8 - T-13)

### [T-13] Web 面板 Toast 开平仓提示样式还原 `[DONE]`
- **背景**: 单文件拆分为 `panel.css` (commit `c646f76`) 时，漏拆了 `#toast-container` 与 `.toast` 样式，导致开平仓提示沦为顶部大白字。
- **完成状态**: 已全量补齐至 `quant/dashboard/static/css/panel.css`，恢复毛玻璃背景 (`backdrop-filter: blur(12px)`)、开仓绿边、平仓红边、信息蓝边与滑入滑出弹性动画。

---

## 🛠️ 五、架构治理与参数一致性工程 (Phase 9 - T-14 ~ T-16)

### 1. [T-14] 统一参数一致性审计脚本 (`param_audit.py`) `[DONE]`
- **权威锚点**: `quant/backtest/presets.py` 的 `DUAL_MODE_V20` 与 `quant/trading/strategy_config.py` 的 `CURRENT_VERSION`。
- **工作机制**: 纯只读脚本，以默认实参实例化各层对象，白盒校验 26 项运行参数：
  - `RiskController().max_positions == 5`
  - `RiskController().default_sl == 0.03`
  - `RiskController().default_trailing == 0.015`
  - `RiskController().default_be_threshold == 0.015` (修复了默认值 0.0 漏读缺陷)
  - `RiskController().default_timeout == 3`
  - `SLTPEngine(**DUAL_MODE_V20)` 对应参数全等
  - 实盘、回测、影子模式三端参数 100% 同源对齐
- **接入门禁**: 已作为第 5 道硬门禁正式挂入 `quant/scripts/code_check.py`，任何参数断链直接阻断提交。

### 2. [T-15] Rust 回测死日期数据化剥离 `[DONE]`
- **工作机制**: 将 `quant-rs/crates/portfolio-engine/src/rolling.rs` 内的 `is_in_breadth_gate` 硬编码日期区间移出至 `quant-rs/crates/portfolio-engine/data/breadth_gate_windows.json`，支持 `BreadthGateWindow` 结构化解析与包含匹配，并在 `rolling.rs` 中提供独立单元测试。
- **验证**: `cargo test -p portfolio-engine` 4 passed；`compare_rust_py.py` 逐笔微观物理对账 100% 吻合。

### 3. [T-16] 主引擎持久化状态层增量解耦与 Rust 下沉路径
- **阶段一 (Python 增量解耦与边界固化)**: 严禁对 2700 行单体大拆大建。首批仅把 `engine.py` 内部分散的 `_save_peak_price`、`_save_order`、`_load_state` 等数据库样板与状态读写提取至独立 `state.py`，保持接口签名不变。每次搬迁后执行 `compare_trades.py` 验证 100% 逐比特同源。
- **阶段二 (Rust 状态机硬化探索)**: 待 `state.py` 将持仓生命周期、订单流转与并发锁边界清晰隔离后，评估将纯确定性的核心状态机下沉至 `quant-rs` (通过 PyO3 导出供主循环调用)。网络 I/O 与交易所适配保留在 Python/异步层，由 Rust 确保多标的并发下状态转移的物理绝对原子性与零竞争死锁。
- **随重构顺手收编 (2026-09-12 第三轮脆弱链推演遗留, 详见七.16)**: T-39 HL 资金费不入账 (P2) / T-40 `_execute_exit` 尾部无保护+对账幂等键窄 (P3) / T-41 对账平仓原因按盈亏猜 (P3) / T-42 会话分类非 KR/US 标的错位 (P3)。用户拍板: 这些不再单独立项动刀, 等 engine 重构解耦时一并处理。

### 4. [T-19] 策略适配选股评估插件化接口 (Universe Evaluator Decoupling) `[TODO]`
- **痛点与技术债定位**:
  - 当前 `quant/universe/rolling_engine.py` (L317, L328) 硬编码绑定了 `build_dual_mode_opening_signal` 与 `SLTPEngine(**DUAL_MODE_V20)`。此时选股打分出的 Top 5 仅代表标的对当前双模因子的适配度，而非通用质量；
  - 底层 `universe.db` 的 `rolling_eval` (`symbol, eval_date, window`) 与 `asset_scores` (`symbol, eval_date`) 缺失策略维度联合主键，新策略入库会覆盖污染既有评分；
  - `quant/trading/factor_base.py` 虽已抽象 `BaseFactor`，但选股层并未与之打通，新因子无法独立驱动专属的选股表现评估与动态推荐池。
- **实施步骤拆解**:
  1. **评估抽象解耦 (`quant/universe/evaluator_base.py`)**: 定义统一的 `BaseUniverseEvaluator`，规范入场信号与出场规则的模拟接口，抽离硬编码；
  2. **基准插件封装 (`quant/universe/evaluators/dual_mode.py`)**: 将现役 `dual_mode_1h` 逻辑封装为首个基准 Evaluator 插件并注册；
  3. **Schema 增量演进 (`quant/universe/database.py`)**: `universe.db` 库表扩展 `strategy_id` 联合主键，向下兼容旧数据；
  4. **全自动滚动回测零漂移验收**:
     - HL 生产基准命令: `python quant/scripts/backtest_hl_baseline.py` (HL 真实行情 + Taker 0.009% + Plan C + Breadth Gate，对齐 **+32.97% / $664.83**，MDD -10.64%，145 笔)；
     - 币安基准命令: `python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14` (无保本损旧基准，对齐 **+9.07% / $545.34**)；
     - 门禁 Plan C 命令: `code_check.py` 注入三段式保本损 (`be_threshold=0.015, be_buffer=0.002`)，对齐 **+16.53%**；
     - 验收铁律: 三套命令与各自预设结果严格保持原值零漂移，割接前严禁为对齐数字调参。
- **关联文件**:
  - `quant/universe/rolling_engine.py`
  - `quant/universe/evaluator_base.py` (新增)
  - `quant/universe/database.py`
  - `quant/universe/rolling_backtest.py`

---

## 🔬 六、独立量化研究模块与标准沙盒 (Research Sandbox - T-17)

- **物理边界**: `quant/research/` 拥有完全独立的依赖和命名空间，**严禁被 `quant/trading/` 反向引用**。
- **研究纪律**: 任何新策略/新因子必须在 `quant/research/` 跑通四道准入门禁：
  1. **IC 均值 > 0.03 且 IC_IR > 0.5**；
  2. **14 天全自动滚动回测 Sharpe > 1.5, MDD < 12%**；
  3. **与现有 dual_mode_1h 动量收益序列相关性 < 0.3 (低相关有效对冲)**；
  4. **两周影子运行零异常**。
- **标准交付物**: 研究通过后，统一按 `@FactorRegistry.register` 封装为独立插件文件放入 `quant/trading/factors/`，不触碰撮合引擎主流程。

---

## 🔧 七、HL 执行链路白盒审计修复 (T-22 ~ T-31)

> **出处**: 2026-09-12 HL 生产割接后执行链路白盒审计（只读，ZCode 会话）。审计范围：`quant/hl/broker.py`、`quant/trading/engine.py` 对账与出场路径、`quant/trading/exit_rules.py`。以下问题均经源码级定位，非猜测。完整审计报告与修复闭环记录见 [REP-009](reports/HL_EXEC_AUDIT_FIX_20260912.md)。

### 1. [T-22] HL 外部平仓对账 CCXT 兼容层 `[DONE]` P0
- **痛点**: 引擎外部平仓对账调用 `self.exchange._ccxt_symbol()` 与 `self.exchange.exchange.fetch_my_trades()`（`quant/trading/engine.py` L1733/L1791/L2446/L2461），系币安 CCXT 适配器（`trading/exchange.py`）遗留接口。`HyperliquidBroker` 无 `_ccxt_symbol` 方法，其 `.exchange` 为 HL SDK `Exchange` 对象亦无 `fetch_my_trades` → 实跑首行即 AttributeError → 落入 `_reconcile_fallback_exit` 用 mark 价估算盈亏与手续费。后果：**凡交易所侧触发的 SL/TP 出场（Plan C 主力出场路径），账本永远拿不到真实成交价，只带 estimated 标记**——SAMSUNG 幽灵止损 (2026-09-03) 修复出的"按真实成交对账"能力在 HL 上整体退化。
- **实施步骤**:
  1. `HyperliquidBroker` 补 `_ccxt_symbol(symbol)`：复用 `SymbolResolver.to_api_name` 归一（如 SAMSUNG → xyz:SMSN）；
  2. 补 CCXT 风格 `fetch_my_trades(symbol, since=None, limit=50)`：底层 `info.user_fills(master_address)`（Agent 下单的成交挂在 Master 账户可查），按 coin 过滤，返回 `[{'id','timestamp','price','amount','fee':{'cost'},'side'}]`，对齐引擎 ±2s 拆单聚合与 `exchange_trade_id` 幂等键；
  3. 引擎零改动（异常兜底路径保留）。
- **验收**: 单测 mock userFills 断言字段映射；云端部署后等首仓外部出场，`trades` 行不得带 estimated 标记且 fee 为真实值。
- **关联文件**: `quant/hl/broker.py`（主改）、`quant/trading/engine.py`（不改）。
- **完成状态 (2026-09-12)**: broker 已补 `_ccxt_symbol` + `fetch_my_trades`（`since>0` 走 `userFillsByTime`，字段契约对齐引擎聚合逻辑，单笔解析失败跳过不阻塞整批）；引擎实际改动 = 两处调用路径直呼适配器（`engine.py` L1792/L2463，原 `.exchange.fetch_my_trades` 二段转发在 HL broker 上不存在）。新增 2 个单测（字段映射/coin 过滤/时间倒序/since 分流 + `_ccxt_symbol` 归一化），全量门禁 7/7 (172 单测)。顺带发现并加固：`test_engine_fixes_20260816.py` 直写本地持久化 `trading_log.db`，r11 幂等测试历史上依赖"上次运行残留事件恰好让计数为 1"的偶然态空转通过——已加运行前自清理前缀并清除本次污染行。云端部署随 T-24 批次统一重启生效。

### 2. [T-23] 止损触发单滑点缓冲 `[DONE]` P1（T-24 前置）
- **痛点**: `submit_stop_loss` 将 limit_px 设为恰好等于触发价（`quant/hl/broker.py` L670/L688）。HL 触发市价单的 limit_px 是滑点上限——急杀跳空时卖单限价=止损价无法成交，IOC 被杀，仓位裸奔等 300 秒巡检重挂（重挂同样零缓冲，可反复失败）。入场/平仓 IOC 单已有 5% 缓冲，唯独止损没有。
- **实施步骤**: sell 方向 `limit_px = triggerPx × (1 − 0.02)`，buy 方向 `× (1 + 0.02)`，经 `resolver.round_px` 取整；同步更新 `test_broker_stop_loss_trigger_submission` 断言。
- **验收**: 单测断言缓冲存在；实弹观察急杀场景止损成交率。
- **完成状态 (2026-09-12)**: `submit_stop_loss` 卖平多 limit_px = triggerPx×(1−0.02)、买平空 ×(1+0.02)，经 `round_px` 取整，triggerPx 本身保持精确；新增空头方向回归单测，`test_hyperliquid_broker.py` 13/13 通过、全量门禁 7/7 (170 单测)。TP 为 GTC 限价单 (limit_px 即目标成交价) 不加缓冲。云端部署随 T-22/T-24 批次统一重启生效。

### 3. [T-24] Plan C 保本锁上链（交易所侧硬执行）`[DONE]` P1 — 2026-09-12 用户提议
- **痛点**: 现状保本锁为**引擎侧软执行**：`quant/trading/exit_rules.py` L86-98 三段式状态机在引擎内存判定（peak_pnl ≥ be_threshold=0.015 → 止损线抬升至 entry×(1+be_buffer=0.002)），触发后由引擎轮询发市价单平仓；而交易所上真实挂着的 SL 单钉死在开仓初始价（`set_stop` 仅在入场时写一次，engine.py L1370，之后无人上移）。两个真实漏洞：① 10 秒轮询间隙急杀可从 +1.5% 直接砸穿 +0.2% 直奔 -3% 灾备单，**+0.2% 处无任何挂单保护**；② 引擎宕机窗口保本锁完全失效；③ 与回测 be_price 精确成交口径存在执行劣化（+32.97% 基线的 Plan C 假设以 be 价成交）。
- **实施步骤**:
  1. check_exits 周期内判定保本状态机激活的那一轮，调 `submit_stop_loss` 将交易所 SL 替换为 entry×(1±be_buffer) 触发单（复用 broker 撤旧挂新）；
  2. 幂等：be_armed 状态落库（复用条件单记录表），已激活不重复撤挂；
  3. **同步 `_st.set_stop(symbol, be_price)`**——否则 300 秒巡检重挂经 `_get_dynamic_sl_price` 会退回开仓初始价，把保本单换回 -3%；
  4. trailing 保持引擎侧 1H bar 峰值管理的双层结构（保本线=交易所侧地板，trailing=引擎侧更紧执行），不将峰值同步上链，避免频繁撤挂制造无保护窗口；
  5. 出场清理复用 `_cleanup_active_stop_orders`（内部平仓与对账路径均已覆盖，无孤儿单）。
- **语义铁律**: 不是开仓就挂 +0.2%（未激活前小波动即被扫掉），必须 peak_pnl ≥ 0.015 才上链；空头分支 be_price = entry×(1−be_buffer) 同步实现（现系统纯多，预留）。
- **验收**: 单测模拟 peak 突破 1.5% 后交易所挂单价变为 be_price；三套回测基线数字零漂移（+32.97% / +9.07% / +16.53%）——本改动是实盘向回测对齐，非调参。
- **完成状态 (2026-09-12)**: 新增 `engine.py::_arm_exchange_breakeven_stops`，挂在 `check_exits` 的 `check_position_exits` 之后（跳过本周期即将出场的标的，防挂了就撤）。设计要点：① 幂等锚点 = 持久化 `stop_{sym}` 价格比较（多头 `current_stop >= be_price` 即已武装，不引入新状态键，重启天然自洽，且天然满足只紧不松）；② 激活口径与 `exit_rules.evaluate_exit` 逐字一致（trailing>0 且 be_threshold>0 且 peak_pnl≥阈值，空头分支 be_price=entry×(1−be_buffer) 已预留）；③ 武装成功才 `set_stop(be_price)` + `_save_active_stop_order`，失败下一周期自然重试、交易所 SL 维持原价不裸奔；④ trailing 峰值不上链，双层结构不动。回测引擎零改动，三基线零漂移。新增 2 个单测（武装+幂等+set_stop 同步 / 未达门槛与 shadow 模式不挂），全量门禁 7/7 (174 单测)。

### 4. [T-25] `get_balance` 跨 DEX 聚合（持仓期 equity 口径）`[TODO]` P1
- **痛点**: `get_balance` 只读主 DEX（dex=""）的 marginSummary（`quant/hl/broker.py` L250-291），而现役 5 标的仓位全在 xyz DEX——持仓期保证金占用与浮动盈亏均不进 equity；资金存于现货时 accountValue=0 走现货 USDC 兜底 → equity=静态现金。影响：回撤熔断对浮亏不敏感（仅对已实现盈亏反应）、复利 sizing 用现金口径、面板净值曲线持仓期走平（positions 表单独记 uPnL，持仓行可见）。
- **实施步骤**: 2026-09-14 首仓后实测 portfolio margin 下各 dex `user_state` 的 marginSummary 语义（是否已含共享保证金），再定聚合口径（Σ per-dex accountValue 或官方组合口径），严防双计。
- **验收**: 持仓期 equity ≈ 现金 + Σ uPnL（与 HL 前端对照）。

### 5. [T-26] 手续费口径实测统一 `[DONE]` P2 (DEC-20260912-03)
- **痛点**: 三处口径打架——`broker.fee_taker=0.00045`（broker.py L95）、`submit_order` 成交费硬编码 `0.00035`（L563）、回测基线 `0.009% (0.00009)`。
- **实施与闭环**: 用户实证确认 Hyperliquid 账户绑定邀请码享受 4% 手续费减免，真实费率为 Taker 0.0086%（0.000086）、Maker 0.0029%（0.000029）。
  1. `quant/hl/broker.py`: 默认值更新为 `fee_taker=0.000086`, `fee_maker=0.000029`；平仓单成交费剔除 `0.00035` 硬编码，改用 `self.fee_taker` 动态计费；
  2. `quant/universe/rolling_engine.py`: 选股引擎参数同步更新为 `0.000086 / 0.000029`；
  3. `quant/scripts/backtest_hl_baseline.py`: 基准回测函数同步更新；实测 138 笔交易收益微升至 +21.21%（$500 → $606.04），MDD -8.62%；
  4. 修复回归单测 `test_hyperliquid_broker.py`，全量门禁 7/7 PASS (179 单测)。

### 6. [T-27] 触发单清理端点实证 `[DONE]` P2
- **痛点**: `_cancel_existing_trigger_orders`（broker.py L748）走普通 `info.open_orders` 端点（不带 `params={'stop': True}`），若该端点不返回触发单，换损时旧 SL 撤不掉 → 双 SL 并存（reduce-only 语义与 OID 级巡检双兜底，风险有限但需实证）。
- **实施与闭环**: 2026-09-12 并行会话 `808df5b` 代码闭环：撤旧改走 stop 参数通道 + OID 去重 + isTrigger 判定，`cancel_all_orders` 同步双通道，单测与门禁全绿。

---

> **第二轮审计 (2026-09-12 下午)**: 范围扩展至 HL 基建层 (client/signer/symbols/feed_watch/bar_watch)、引擎信号→仓位数学 (order_manager/portfolio/risk/drawdown)、选股管线迁移残留 (run_daily/data_refresh/registry/pool_bridge + 全仓币安残留 grep)。三条 P1 (T-28/T-29/T-30) + 静默失效治理 (T-31) 当日修复如下; 另有 P2 设计拍板项与 P3 备查项未立项, 全清单见审计会话报告。
>
> **⚠并行合流出处 (2026-09-12 11:02 UTC)**: 修复实施期间并行会话基于 REP-009 同步开工, 提交 `808df5b` (T-27 触发单通道 + round_px 5 位有效数字) 与 `0781e8d` (将本会话工作区中的 T-28~T-31 修复连同其 deploy.py universe.db 移出增量清单、test_monday_signal_order.py 增量一并入库推送)。两线改动经逐文件核对无冲突, 合流后全量门禁 7/7 (176 单测)、部署 13/13 PASS。**教训**: 多代理并行时, 工作区未提交改动可能被兄弟会话 sweep 入库 — 后续修复批应"小步快提交"缩小碰撞窗口。

### 7. [T-28] 周频刷新窗 72h→200h `[DONE]` P1
- **痛点**: `data_refresh.py` 选股主源刷新与 alpha_os 页拉取均写死 `hours=72`, 而管线 cron 为周频 (间隔 168h) — 每次只补最近 72h, **每周留下 96h 永久数据洞且逐周累积**; `assert_fresh` 只断言 MAX(ts)≤36h, 对中段空洞完全失明, 门禁绿灯带洞选股, 30/60/90D 滚动评估/ATR/面包度全部吃洞。
- **修复**: 两处 `hours=72 → 200` (覆盖 168h 间隔 + 32h 裕量, 与割接 backfill 200 根口径一致, 首跑即把现存 6h 洞一并治愈)。

### 8. [T-29] code_check DATA 门禁源切换 `[DONE]` P1
- **痛点**: 门禁仍读冻结的 legacy `stock_perp.db` (停更于 09-08) — **09-16 起过期 >7 天本地门禁恒红**, 且修复指令"跑 data_refresh"根本修不到该库; 而 T-21 后真正的选股主源是 `hyperliquid_1h.db`。
- **修复**: DATA 门禁源切换至 `hyperliquid_1h.db` (ohlcv_1h 表: 重复/标的数/新鲜度三项), ts 字符串解析改 UTC epoch; 退役旧库检查块。

### 9. [T-30] round_sz 浮点丢档修复 `[DONE]` P1
- **痛点**: `math.floor(sz/step)` 在 IEEE 浮点下, 约 2~3 成的数量值商落在整数下方 (**实测 1.13/0.01 = 112.999... → 1.12, 整档丢失**) → FLAT 平仓下单量 < 持仓量 → 残仓 + 账本错位 + 幽灵仓位循环。
- **修复**: floor 前加随商放大的相对容差 `math.floor(q + 1e-9*max(1,|q|))` — 容差远小于 1 档, 永不向上越界; 回归单测锁定 1.13/0.3/3.595 三例修复 + 1.139/1.134 两例 floor 语义不变。

### 10. [T-31] 静默失效治理三件套 `[DONE]` P1
- **① hl_meta.json 加载失败零日志**: `load_meta` 的 `except Exception: return False` 静默吞一切 (半截 JSON/文件缺失) → 全系统退化为默认精度/非法 coin 寻址 (哨兵空转、订单 tick 不合规), 零日志。已改 CRITICAL 日志。
- **② run_real HL 启动 fail-closed**: 引擎构造前对池内符号逐一 `resolver.has_symbol` 校验, 任一寻址失败打印 CRITICAL 并 `sys.exit(1)` — 静默错乱不再可能带病上线。
- **③ signer 主网拒临时钱包**: 无 `HL_AGENT_PRIVATE_KEY` 时原实现静默生成随机钱包 (systemd 环境丢失 → 实盘表现为"持续拒单 User does not exist"的远因故障); 现主网路径直接 raise, 单测锁定 (`is_testnet=True` 演练路径不受影响)。

### 11. [T-32] 14D 生产资产池非轮换周物理冻结与守卫静默 `[DONE]` P1 (DEC-20260912-01)
- **痛点**: 非轮换周 `step4_rotate` 虽跳过轮换，但 `registry.evaluate_transitions` 内部仍可能因打分波动触发 SHADOW→PRODUCTION 或 PRODUCTION→DECAY，导致生产池漂移为 4 或 6 标的并破坏 20% 等权；守卫 `_server_rotation_guard.py` 在非轮换周未见 `last_bridge_ok` 会误报警。
- **修复**:
  1. `registry.py`: `allow_rotation=False` 严格拦截 PRODUCTION 进出，非轮换周生产池物理冻结；
  2. `run_daily.py`: `step4_rotate` 返回布尔值 `due`，非轮换周跳过 `step45_bridge` 且不盖章；
  3. `_server_rotation_guard.py`: 读取 `kv.last_rotation_date`，`elapsed < 14` 时 exit 0 静默退出，不重启且不推告警；
  4. 交付单测 `test_rotation_freeze.py` (3 passed)，commit `d3669d4` 部署生效。

### 12. [T-33] 硬止盈阈值由 15% 收敛至 8% `[DONE]` P2 (DEC-20260912-02)
- **痛点**: 在 3h 最大持仓约束与 Plan C Trailing 移动止损下，15% 硬止盈在历史回测中从未触发（0 次），沦为休眠兜底；调紧至 8% 可及时截断极端单针拉升，锁定超额收益。
- **修复**: 全端事实源（`strategy_config.py`, `presets.py`, `risk.py`, `engine.py`, `quant-rs`, `param_audit.py`, 测试用例）同步更新至 0.08。HL 历史行情盲测实证 0 负面拦截，收益（+20.54%）与 MDD（-8.66%）零漂移；`code_check` 7/7 PASS (179 单测全绿)，commit `09b5917` 部署生效。

### 13. [T-34] 云端环境深度巡检与杂物清理 `[DONE]` P2
- **动作**: 清理 `/opt/xnlh/data/` 根目录临时备份（432MB）、旧 root 快照（8.8MB）、废弃 `options/` 目录（4.5MB）及空目录与一次性抓取脚本；更新 `xnlh-real.service` Description 为 `Hyperliquid L1`。释放空间 ~500MB，云端磁盘水位降至 19% (31GB 可用)，体检 13/13 PASS。

### 14. [T-36] 主网金丝雀冒烟 — 执行链四未知数当晚定谳 `[DONE]` P1 (ZCode)
- **动作**: 停引擎 6 分钟, 主网 $12 名义 SAMSUNG 全链路闭环 (市价开仓 → 仓位/杠杆实查 → 现价上方触发单 → 交易所侧成交 → fetch_my_trades 对账 → 仓位归零), 总成本 0.0033 USDC。
- **四项定谳**: ① **T-26 费率**: userFills 实测 taker 0.0086% ≈ 回测 0.009% 假设成立 (并行会话已同步全端费率常量, DEC-20260912-03); ② **T-27 触发单**: xyz DEX 现价上方 sell-trigger 立即成交, reduce-only 语义正常; ③ **杠杆**: 仓位实查 leverage=2.0 cross, sizing 假设成立; ④ **T-25 equity**: 持仓期 equity 实测随 uPnL+手续费联动 (统一账户现货口径含合约浮盈亏), 此前"静态现金盲区"分析被实测推翻, **无需修码** — 留首仓满尺寸复核。
- **T-22 复核**: fetch_my_trades 兼容层在真实成交上返回完整 CCXT 契约字段 (id/timestamp/price/amount/fee/side)。

### 15. [T-37] pyo3 黄金值测试改不变量断言 + 新账本备份例行 `[DONE]` P2 (ZCode)
- **T-37a 测试**: test_pyo3 三个绝对黄金值断言 (随 alpha_os 数据演化每周必破) 改为因果不变量 — 门禁 ON 拦截交易且净值不低于 OFF; HL 0.0086% 费率净值严格高于币安 0.05% 档且交易序列不变; 基准跑通+亚秒+结构区间。精确 Py-Rust 对账仍由 compare_rolling_rust_py 集成门禁负责。
- **T-37b 备份**: 云端 crontab 新增每日 03:00/03:10 UTC — trading_log.db 与 universe.db 各做 SQLite .backup → gzip 周转 7 份 (周一名..周日期间自动轮换, >13 天自动清理); 已手动实跑验证 (trading_log_daily_Sun.db.gz 18.9KB 落盘)。
- **参数平原扫描 ✅ (2026-09-12 完成, 45 组合全跑完)**: `quant/scripts/_tp_scan.py` (gitignored 沙盒脚本, 经 presets 补丁注入官方回测路径) × TP{5,6,8,10,15}% × trailing{1.2,1.5,1.8}% × be_threshold{1.0,1.5,2.0}%, 数据截止 2026-09-12 15:00 UTC。**判据: 网格最优 +22.84% (TP6/trail1.8/be1.0) | 现役 (8/1.5/1.5) +21.16% = 最优的 92.6% ≥ 70% → PASS, METHODOLOGY 铁律③参数平原补账闭环, 现役参数冻结不动**。附两个实证: ① TP=0.15 与 TP=0.10 全部 9 组合逐位相同 → 涨到 +10% 的交易为零, 15% 止盈确实永不触发的用户判断得证 (8% 则真实绑定: 21.16% vs 20.54% 有分叉); ② be_threshold=2.0% 列明显劣化 (-3~4pp), 保本武装门槛不宜再放宽; be=1.0% 略优于现役 +1.2pp, 属 138 笔样本噪声级, 观察期纪律=不动。

### 16. [T-38] 交易所侧 SL/TP 存在性检测死代码 + 巡检愈合缺口 `[DONE]` P1 (ZCode, 2026-09-12)
- **根因 (第三轮脆弱链推演发现)**: 引擎侧 SL/TP 存在性检测 (`_submit_stop_orders_for_existing_positions` / `_verify_stop_orders`) 按 CCXT 归一化键 (`type`/`stopPrice`) 读取 `HLBroker.fetch_open_orders` 返回的 **HL frontendOpenOrders 原始字典** (键为 `oid/isTrigger/triggerPx/orderType`, 无 `type`/`stopPrice`) → 两项检测**恒判 False**。
- **三层后果**: ① 带仓重启必撤挂重下 (价格正确但徒增 cancel→submit 裸奔窗口+假日志); ② `_verify_stop_orders` 本地记录丢失→交易所同步回写分支为死代码; ③ **最疼**: 开仓时 SL 提交失败而 TP 成功 → 本地只有 tp 记录 → 巡检遍历不到 SL、死代码不补、补挂分支要求"完全无记录" → 仓位**整期缺失交易所侧硬止损** (最长到 EOD <1 天), 引擎一死即真裸奔。金丝雀空仓重启故未暴露。
- **修复** (engine.py): 新增 `_detect_exchange_conditional_orders()` 双形状兼容判定 (SL=isTrigger/triggerPx/orderType 含 stop|trigger; TP=非 trigger 常驻单, CCXT 形状向后兼容); 巡检新增**愈合分支** (持仓存在 + 本地无记录 + 交易所侧也无 → 按持久化策略级 SL 价补挂并回写记录, TP 对称); 补挂分支后刷新快照防陈旧列表重复下单; sync 分支价格读取改 `triggerPx/limitPx` 双键兼容。
- **验证**: 4 单测 (原始字典/CCXT 字典/裁剪字段三形状检测 + 重启零撤挂 + SL 丢失巡检愈合含幂等) 全绿; code_check 7/7 PASS (183 tests)。

### 第三轮脆弱链推演遗留项 (2026-09-12, 已挂 T-16 引擎重构顺手收编)
- **[T-39] P2**: HL 资金费不入账 — HLBroker 缺 `fetch_funding_rate_history`, `_execute_exit` 的 `hasattr` 探测静默跳过 → 每笔 `funding_paid=0.0`。HIP-3 股票永续小时级资金费, 持仓 7-30h 累计 ~0.07-0.3% 名义, 策略口径系统性偏差、与账户口径对不上账 (SAMSUNG 幽灵账同族)。修法: `info.user_funding_history()` 按 coin 过滤实现。
- **[T-40] P3**: `_execute_exit` 尾部 `event_log.position_closed` 无保护 → 若异常则 `_clear_peak_tracking` 被跳过, 下周期误走外部对账; 而 P2-6 幂等键只认 `stop_loss_triggered/take_profit_triggered` 事件, 认不出引擎自身平仓 → 理论重复记账。修法: 尾部 try 包裹 + 幂等键扩 `position_closed`。
- **[T-41] P3**: 对账平仓原因按盈亏正负猜 (`pnl>=0 → take_profit`) — Plan C 保本单触发 (pnl≈+0.2%−费) 被随机归类, 污染出场类型统计; 不影响资金。修法: 按 HL 成交的订单 tpsl 属性定因。
- **[T-42] P3**: `classify_session` 未知标的默认落 US 时段 (13-20 UTC EOD) — 现池 DRAM/KORU/LITE/ORCL/SAMSUNG 全 KR/US 无恙, 池扩展到欧股/日股 HIP-2 标的时 EOD 时段将错位。池扩展前处理。

### 第四轮全模块逐文件审计遗留项 (2026-09-12, trading/ 28 文件 8363 行, 已挂 T-16 引擎重构顺手收编)
- **[T-43] P3**: `order_manager.py` L137 量 downward-floor 无相对容差 — 与 T-30 同族浮点陷阱 (`raw_qty/step` 落 112.9999... 再丢一档); 方向保守 (仓位偏小不偏大)。修法=照抄 T-30 epsilon。
- **[T-44] P3**: T-24 保本武装 `set_stop` 写库失败 (db 锁 >30s) 时状态 stop 滞留开仓 SL — 后续"订单消失重挂"路径会把交易所 SL **从保本价退回开仓价** (违只紧不松)。修法=该失败分支加 Telegram CRITICAL 告警 (现仅 stdout)。
- **[T-45] P3**: `daily_report.py` L145 `exposure_pct = 成交数/5` 假口径 (非真实敞口), 落库 daily_reports JSON 未上报表 — 未来面板若读会误导。修法=按持仓名义/权益实算或删字段。
- **[T-46] P3**: `event_log.py` 无保留/清理策略 — capital_updated 每周期一条 (~50万行/年), SQLite 可承载数年, 仅卫生问题。
- **[T-47] P3 杂项打包**: portfolio_manager L81 注释"10%"实码 2%; exit_rules 签名默认 `take_profit_pct=0.15` 已过时 (全调用方显式传 0.08); health.generate_daily_report 死代码 (引擎用 daily_report.generate_report); bar_watch resolver 导入失败时 HL 哨兵静默永久空转 (引擎退化超时轮询, 应一次性告警); signal_builder prev_bar 取 idx-1 在数据洞时引用陈旧 bar (与回测同码不构成实盘分叉, 数据质量敏感项)。
- **观察项 (不动)**: alpha_engine 200-bar 截断窗的 EMA21 预热偏置 — 与回测同窗已由 compare_trades 逐比特同源实证兜住, 窗口尺寸未来若单边改动即破同源 (param_audit 不覆盖此项, 靠集成门禁); exchange.py=币安遗留适配器 (已退役路径, 按既定纪律不深扫不复活); T-25 附带: sweep 逻辑假设 get_balance.free 为保证金口径, 周一满尺寸首仓一并实证。

### 第五轮 HL 模块逐文件审计遗留项 (2026-09-12, quant/hl/ 8 文件 2780 行, 已挂 T-16 引擎重构顺手收编)
- **[T-48] P2**: `broker.fetch_order_by_client_id` (L892-950) 终态回查已完成真值与防污染修复 `[DONE]` (2026-09-13 修复落地): 状态为 closed 时优先按 oid 在 `user_fills` 中匹配提取真实成交加权均价与实际成交量；若 fills 尚未就绪，优先采用 `get_price(symbol)` 实时市价兜底，彻底消除带 5% IOC 缓冲的 limitPx 对入场价、SL/TP 与账本 pnl 的污染。交付专属回归单测 `test_broker_fetch_order_by_client_id_real_fill_price`（覆盖加权均价与市价兜底分支），全量 184 单测全绿，门禁 7/7 PASS。
- **[T-49] P3 杂项打包 (hl)**: ① signer.py 的 sign_order/sign_cancel 系列休眠 (SDK Exchange 自签名, 在用仅 generate_cloid + verify_action_signature); ② rotation_driver.py 未接线 (云端 cron 实为 _server_rotation_guard.py 周二 12:30 UTC), 其"周二 00-04 全自动"docstring 与现实不符易误导; ③ signal_auditor 未砍 forming bar (引擎砍), 边界 bar 审计记录可与实盘决策分叉 (只读工具不影响资金); ④ feed_watch 非 200 耗尽后落 "Unexpected candle response format" 日志误导排障; ⑤ get_price=mid 作本地兜底止损判据 vs 交易所触发单 mark/oracle, 薄盘尖刺可提前触发本地兜底 (与回测 1H 收盘口径的本性差异, 观察项)。
- **本轮无发现确认**: client.py (SSRF 白名单+退避+meta 管道干净; **get_funding_history 已在**, T-39 修法可行性+1)、symbols.py (T-30 epsilon/5位有效数字在位)、signer.py (T-31③ 主网 fail-fast 在位)、feed_watch.py (T-31b 退避+白名单在位)、signal_auditor.py (零下单铁律成立)、broker.py 其余 (get_balance 统一账户兜底 / get_positions None 契约 / Cloid 幂等 / 撤单双通道)。

### 第六轮选股模块逐文件审计 (2026-09-12, quant/universe/ 13 文件+run_daily 5757 行, 已挂 T-16 引擎重构顺手收编)
- **✅ 09-01 回测路径旧账三项全部核销**: ① 成交量门禁 except:pass → 已改 fail-closed 双源 + 双败 Telegram 告警中止选股 (asset_score_v2 L386-461); ② alpha_os 非池标的冻结引信 → refresh_alpha_os 全宇宙周刷 200h 窗已接线 run_daily step15 (失败告警不阻断选股, 口径已文档化); ③ load_ohlcv 静默丢标的 → 双源均空显式 WARN (rolling_backtest L349-351)。
- **[T-50] P3**: rolling_backtest 报表与 Rust 路径两处 ① print_report 头部硬编码 "TP 15%" 已过时（实际吃 DUAL_MODE_V20=0.08）— **已于 2026-09-13 修复更新为 "TP 8%"**；② `--engine rust` 路径硬编码相对路径 `quant/data/alpha_os.db`+`universe_rolling_v2.json` 冻结池文件, 且忽略 --mode/--rotation-days/--weak-regime-mr 等 CLI 旗标 (pyo3 测试基建, 留 T-16 引擎重构清理)。
- **[T-51] P3 杂项打包 (universe)**: ① KR_STOCK_CODES 双清单分叉 (config.py 10 码 vs signal_builder.py 14 码含 SMSN 变体, 后者为会话判定权威, config 版在 run_daily 属死导入); ② quality_scorer 生命周期分布打印漏 QUARANTINE/NEW; ③ _fetch_page 每标的重建 FeedWatcher (周频无害); ④ 等权 weight=1/pool_size 缺数据标的=现金拖累 (保守方向); ⑤ context_features 旧表平滑迁移 OK。
- **观察项 (不动)**: rolling_engine/官方回测用全历史 EMA vs 实盘 200-bar 窗 (收敛后差异噪声级, compare_trades/compare_rust_py 集成门禁兜住; 窗口尺寸单边改动即破同源, param_audit 不覆盖); assert_fresh MAX(ts) 中段空洞失明为已知设计 (200h 窗使常规路径无洞); universe.db 硬编码模块目录路径 (deploy 已剔除防覆盖, T-34); momentum_selector/taxonomy 为退役对照组与元数据, 无生产路径。

### 第七轮收尾批逐文件审计 (2026-09-13, backtest/config/core/dashboard/scripts-production/quant-rs, 已挂 T-16 引擎重构顺手收编)
- **✅ 关键正面确认**: ① SLTPEngine 双轨账本 (盯市 vs 交易清算) flat-bar 收敛检验是真实独立双算法, 官方数字自带完整性门禁; 因果性探针 (B1-2) 在位; ② presets.py DUAL_MODE_V20 与 strategy_config 风险参数逐项一致 (TP 0.08); presets 费率 0.05% 系币安历史基线口径 (HL 基线由 backtest_hl_baseline/rolling_engine 显式覆写 0.0086%), 双基线体系自洽; ③ settings.py 遗留参数区 (RISK_PARAMS/FACTOR_NAME/BACKTEST_PARAMS 为退役 v1 值) 经全库 grep 确认 **0 消费方**, 隔离有效; ④ dashboard 14 条路由全只读, subprocess 仅 systemctl is-active/show 查询, 无任何写操作端点; ⑤ 云端 cron 四条任务 (run_daily/rotation_guard/heartbeat/双备份) 脚本逐行读过, fail-closed 与告警链完整; rotation guard 12:30 重启窗口天然空仓 (KR EOD 06:00 已平, US 13:00 未开)。
- **[T-52] P3 (backtest/config 批)**: ① PARAM_HASH 指纹未覆盖 TP 槽位 — T-33 改 TP 后指纹未换代 ('dm1h_h3_w38_b55_sl3_ts15_2x_rb1' 无 tp 段), shadow_dual_mode 影子账本 TP 改版前后行同指纹不可溯源 (写-only 落账戳无比对逻辑, 影响限研究账本); T-16 重构时指纹加 tp 段并按参数变更纪律换代; ② market_calendar 回退 kr_seeds 缺 DRAM (现池标的!) — 第三份 KR 清单分叉副本, 主路径 (signal_builder 导入) 正常时是死代码, 但若导入失败回退, DRAM 将按美股日历判假休日 (漏 09-24~26 秋夕拦截); 与 T-51① KR 双清单同病, T-16 收敛为单一事实源; ③ symbol_pool.py 陈旧遗物 (MU/币安 exchange 标签, 未知标的默认 CRYPTO 24_7) — 现池不命中无害, 重构时清理; ④ portfolio_engine.py 与 quant-rs crates (sltp-engine/signal-builder/portfolio-engine/quant-pyo3/hl-sync) 为研究工具与 T-16 阶段二对象, 本轮结构级确认未逐行 (parity 由 compare_rust_py 集成门禁+pyo3 不变量测试兜住)。

### 第八轮 quant-rs Rust 模块审计 (2026-09-13, 6 crates + 4 bins 4893 行, 已挂 T-16 引擎重构顺手收编)
- **角色定性 (本轮最重要结论)**: Rust 全家桶的生产足迹 **仅 quant_rs PyO3 `run_rolling_backtest`** 一条 (pyo3 测试 + compare 门禁 + rolling-cli); 其余全部休眠 — hl-sync (730 行高速数据管道 daemon, --watch 整点轮询) 零接线 (生产管道=Python FeedWatcher, run_daily step15); universe-engine (630 行 Top15 选拔, 阈值与 hyperliquid_selector.py 有差: 零成交 30% vs 35%) 属 HYPE 研究协作休眠代; portfolio-cli/backtest-cli 为包装壳。
- **✅ parity 链确认**: signal-builder 逐条核对 pandas ewm adjust=True 递推式 (ws/sw 双累加器) ✓、session/EOD/entry 窗口与 EWY/EWJ 豁免 ✓、bar 装载 sort+dedup ✓ (dedup keep-first vs Python keep-last, 双名行值相同无差); sltp-engine 为 Python 蓝本逐行移植 (注释直接标 Python 行号); compare_rust_py 位级对账 INTEGRATION 6/6 持续兜底。
- **[T-53] P3**: **Rust 面包度门禁是编译期静态快照** (`include_str!` breadth_gate_windows.json, 现含 2 个历史窗口止于 2026-09-01) vs Python 官方路径动态 DB 扫描 — 未来新暴跌窗口超出 JSON 覆盖后, Rust 路径 (pyo3 测试/rolling-cli) 将失去拦截, 双引擎门禁行为分叉; 官方数字路径 (Python 动态) 不受影响。T-16 重构统一为 DB 读取或显式声明快照语义+重编译纪律。
- **观察项**: hl-sync 若未来启用须先解决与 Python 管道并写同库的 WAL 竞争及其相对路径默认值 (同 T-50② 族)。

### 第二轮审计未立项项 (记录备查)
- **P2 设计拍板 (已解决)**: 轮换冻结日池成员漂移问题已由 T-32 全面闭环解决。
- **P2 待办储备**: 提款会被判回撤循环熔断 (峰值只增不减, 无出入金识别); deploy 增量清单已剔除 universe.db 防覆盖服务器盖章; deploy --full 仍有币安 master_fetch 调用残留; EXCHANGE_TYPE 缺省 'binance' 三处建议纳入 healthcheck 断言; get_balance 失败时 free_margin 钳制跳过; daily PnL 基线盲窗与异常静默返 0。
- **P3 备查**: round_px ≥1e5 5位有效数字 (现池无关); feed_watch 非 200 无退避; 缺字段 K 线被 0 值洗白入库; session_detect 读冻结 legacy 库 (现池被 KR 种子表兜住, 新韩股上市才有风险); LEVERAGE 常量 vs config 潜伏失配; client JSONDecodeError 逃出异常分类。


---

## ✅ 八、已完成关键里程碑归档 (Done Milestones)

- **`2026-09-12`** | **[T-08, T-12, T-21] Hyperliquid 生产割接正式上线与选股管线 100% 原生化**:
  - 币安历史账本完成完整备份并下行留存 (`trading_log_binance_final_20260912.db.gz`)；
  - 云端就地初始化纯净 `trading_log.db`，由 Trade #0 真实起步；
  - Master 钱包与 Agent 签名授权生效，激活实盘 `LIVE_TRADING_ENABLED=true`；
  - 统一账户 (Portfolio Margin) 结算模式落地，`broker.py` 自动识别读取 `spotClearinghouseState` 现货全局保证金；
  - 选股管线彻底拔除币安 API 依赖，全面改用 Hyperliquid `FeedWatcher` 与 `candleSnapshot` API，数据源统一为 `hyperliquid_1h.db`；
  - `universe.db` 轮换日期校准为上次 `2026-09-08`，下次 `2026-09-22`，当前动态池 5 标的预期全部为正；
  - 全套自动化测试通过（169 passed），云端体检 13/13 PASS，代码静态门禁 7/7 PASS。
- **`2026-09-11`** | **[T-20] 全局文档规范化 STD-001 落地与全库上下文治理清理闭环**:
  - 制定并落地 `quant/docs/STD-001-docs-spec.md` 标准，确立全库统一 YAML 页眉规范（含 `doc_id`、`type`、严格 UTC 时间戳）；
  - 建立全局文档索引总表 `quant/docs/INDEX.md` (37 份文档唯一索引源) 与生产基线单源 `quant/docs/STATUS.md` (剥离运行时动态指标)；
  - 根目录补齐 `GEMINI.md`，清理删除 3 份与同级 `README.md` 重复的 `MODULE.md`，删除过时 `MIGRATION_RUNBOOK.md`，归档旧清单至 `reports/HL_MIGRATION_BACKLOG_20260908.md`；
  - 修正 `universe/`、`research/`、`trading/factors/` 的架构说明、废弃参数与回测命令；
  - `code_check.py` 7/7 PASS 门禁通过。
- **`2026-09-09`** | **[T-02, T-05, T-06] 实盘入口多态改造、BarWatch HL 哨兵流水线与部署清单收编**:
  - `quant/scripts/deploy.py` 自动收编全部 `quant/hl/*.py` 模块并纳入部署计划，`deploy.py --dry-run` 验证包含 8 个 HL 核心文件；
  - `quant/trading/bar_watch.py` 接入 Hyperliquid `candleSnapshot` 过去 3 小时轻量在途查询，精准解析闭合时间戳与 forming 价格，维持纳秒级事件唤醒；
  - `quant/run_real.py` 改造 `fetch_realtime_klines` 支持 Binance 与 Hyperliquid 双路并发拉取并落库 `alpha_os.db: ohlcv_1h`；启动入口根据 `EXCHANGE_TYPE` 动态路由鉴权、哨兵与引擎实例；
  - 交付专属单测 `test_bar_watch.py` 与 `test_run_real_hl.py`，全量门禁升级至 166 个单测全部通过 (`code_check.py` 7/7 PASS)。
- **`2026-09-09`** | **[T-03 & T-10] 流动性审计与测试网演练脚本交付 (`SCRIPT_READY`)**:
  - 交付 `quant/scripts/audit_hl_liquidity.py`，实现 Spread (<=20bps)、前 5 档深度 (>=$2000)、$1000 市价滑点 (<=0.15%) 三道硬门禁体检与白名单导出；
  - 交付 `quant/scripts/testnet_rehearsal_hl.py`，完整覆盖 S0-S5 测试网开平仓、保本撤挂单原子对齐与清场闭环，dry-run 离线走查 9/9 PASS；
  - 纳入全系统门禁 (`code_check.py` 7/7 PASS, 131 文件语法全部通过)，待周五下午云端环境就绪后正式上机实测。
- **`2026-09-09`** | **[T-04 & T-07] Hyperliquid 精度桥接与最小名义门禁落地**:
  - `quant/trading/pool_bridge.py` 接入 `SymbolResolver`，实现根据 `EXCHANGE_TYPE` 动态解析 HL L1 官方 `szDecimals`、`step_size`、`price_precision` 与 `$10.0` 最小名义门禁；
  - `quant/hl/broker.py` `submit_order` 前置植入 `$10.0` 最小名义硬拦截与数量截断保护，杜绝协议层废单与网络重试风暴；
  - 交付回归单测 `test_provision_hyperliquid_mode` 与 `test_broker_submit_order_min_notional_rejection`，`code_check.py` 7/7 PASS (161 单测全绿)。
- **`2026-09-09`** | **[T-15] Rust 滚动回测大盘门禁死日期数据化解耦**:
  - 将 `quant-rs/crates/portfolio-engine/src/rolling.rs` 内的硬编码日期抽离为 `data/breadth_gate_windows.json`；
  - 引入 `BreadthGateWindow` 结构体动态匹配回测日期窗口与触发原因；
  - `cargo test -p portfolio-engine` 4 单测通过，`compare_rust_py.py` 物理同源对账全绿。
- **`2026-09-09`** | **[T-13 & T-14] 参数一致性白盒审计门禁与 Web 面板 Toast 修复**:
  - 交付 `quant/scripts/param_audit.py`，白盒审计覆盖 26 项风控/撮合/回测核心参数，排查并纠正 `RiskController` 默认保本门槛未同步策略配置的断链问题；
  - 正式将 `PARAM_AUDIT` 作为第 5 道硬门禁接入 `quant/scripts/code_check.py`，全量门禁升级至 7/7 PASS；
  - 恢复 `quant/dashboard/static/css/panel.css` 的 Toast 悬浮胶囊毛玻璃动效与多色边框。
- **`2026-09-09`** | **[T-17] 独立量化研发沙盒规范与 Factor Lab 交付**:
  - 确立 `quant/research/` 与生产撮合环境的单向解耦规则，定义量化准入四道硬门禁 (Gate 1 IC/IR、Gate 2 滚动盲测、Gate 3 低相关正交、Gate 4 两周影子运行)；
  - 交付生产级因子体检工具 `quant/research/factor_lab.py`，完成 `dual_mode_1h` (IC +0.0317, IR +2.42, 100% 胜率) 与内置反转因子 `rsi_14` 的实证体检与 Markdown 报告导出闭环。
- **`2026-09-09`** | **[P0-HOTFIX] 风控并发上限配置动态注入打通** (commit `327751e`, `ca8ff7e`):
  - 修复 `RiskController` 默认值 2 且漏读 `risk_params['max_positions']` 导致 Top 5 动态池只能同时持仓 2 只标的的断链缺陷；
  - 补充无手动赋值的自动加载回归测试，本地 158 单测全绿，云端部署 MD5 强一致校验通过，`healthcheck.py` 13/13 PASS 闭环。
- **`2026-09-08`** | **首次 14 天股票池全自动轮换闭环** (commit `603261e`):
  - 新池 `ARM, MRVL, NBIS, SAMSUNG, SNDK` 全自动装载生效；Breadth Gate 自动判定收敛至 OFF (58.56%)。
- **`2026-09-08`** | **Plan C 三段式保本损定案与实证核验**:
  - +1.5% 启动保本锁，回测净值从 +9.07% 提升至 +16.53% (币安费率) / +32.97% (HL 费率)，成为系统抗磨损标准防线。
