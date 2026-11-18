# XNLH 经验手册

> 2026-11-18 整理自实盘、研究、运维与多 Agent 协作留档，只保留经过核实的结论、数字与踩坑教训。相关原文见 [决策记录](DECISIONS.md)、[历史决策](history/DECISIONS-2026-10-and-earlier.md)、[研究登记表](../research/REGISTRY.md) 与 [项目总纲](../research/PROJECT_DIGEST.md)。

---

## 一、策略、赔率与研究负结果

1. **执行准确 ≠ 策略赚钱（[D-20261108-SELECT](../research/studies/2026-11-08/selection_decompose_20261108_result.md) / [DEC-20261108-01](DECISIONS.md#decision-dec-20261108-01-breakout-stop)）**
   - 突破策略自 2026-09-12 起实盘累计 `-6.13%`（39 笔成交、权益 `752.69` / 峰值 `805.65`）。封存前 20 笔实盘与同标的同期回放对比，14 笔成功匹配，其中 12 笔价差不超过 `0.09%`，说明亏钱不是实盘滑点或执行故障导致。
   - 按冻结规格拆解全宇宙 2,703 笔（2026-05-05 至 09-22，研究口径往返成本 `0.160%`）：入场后 3 小时顺向平均变动仅 `+0.113%`（`t=1.82`），低于往返成本；全宇宙扣费后每笔 `-0.096%`（胜率 `43.5%`）。
   - ATR（周均相关 `+0.055`，`t=1.42`）与历史战绩 `L_score`（`+0.048`，`t=1.17`）均未通过检验。生产前 5 名在 05-05 至 07-14 为 `+0.79%`（87 笔、胜率 `70%`），定稿（2026-08-15 扫描 108 组）前后至今（07-21 至 09-22）掉为 `-0.15%`（96 笔、胜率 `42%`），且后半段每个 ATR 档与 L 档全负。策略参数大概率直接过拟合在了前半段设计样本上。

2. **多重检验是“五关全过”的头号陷阱（[REGISTRY](../research/REGISTRY.md) / [DEC-20261004-02](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261004-02-5c60e957)）**
   - `FACTOR_REGISTRY` 共有 **158** 个因子，按 `p < 0.02` 随机都会冒出约 3 个假阳性；Bonferroni 门槛应按真实分母算为 `0.05 / 158 = 0.00032`，绝不能拿最终留下的 7~8 个候选做分母。
   - 放量过滤 `VOL_ZSCORE >= 1.5` 虽在放行日表面改善均笔收益，但移动块 bootstrap（`L=5`、4,000 次）95% CI 为 `[−11.40, +33.97]` bps（含 0），逐日符号翻转置换检验 `p = 0.1795`，8+9 月向前验证反转为 `-21.88 bp`，按 7~8 项候选校正后不显著，随即封存。
   - 相关性同样必须带置信区间：原引用的“与现役相关 `r = -0.095`”，在 166 共同交易日上实测 `rev_12` 为 `+0.0675`（95% CI `[−0.0857, +0.2176]`）、`ret_z_24` 为 `-0.0219`（CI `[−0.1736, +0.1309]`），区间宽达 0.30 且均包含 0，根本分不清“低相关”还是“无关”。

3. **小本金碰高换手/线性收益/高门槛赛道，净回报算不过来**
   - **费率实证必须看交易所账单，不看引擎估算**：Hyperliquid 公开账单 `userFills` 实证 `xyz` 代币股票 61 笔单边 `0.864 bps`、往返 `1.728 bps`（主折扣来自 `growthMode ×0.1` 与 4% 邀请码），而主 DEX 加密永续按表推算往返约 `8.64 bps`（`REGISTRY` §六）。`reversal_12h`（持仓 1h，日均换手 `4.78x`）重算毛利仅 `+5.487 bp`，扣 `xyz` 成本和滑点后剩 `+2.767 bp`（成本吃掉 50%），放加密主 DEX 上必负。
   - **配对交易（[C-20261108-PAIRS](../research/studies/2026-11-08/pairs_distance_20261108_result.md)）**：距离法日线与小时线全不通过；绝大多数仓位到期末被强平（日线 25/31、小时线 80/90），同板块走势接近不代表价差会在窗口内收敛，且还没扣资金费。
   - **加密永续趋势跟踪（[C-20261108-TREND](../research/studies/2026-11-08/trend_hl_20261108_result.md)）**：全段扣费与资金费后年化 `+8.5%`、夏普 `0.52`、回撤 `-16.4%`（只做多对照 `-47.4%`），通过了初筛，但前段资金费年耗 `4.84%` 高于交易成本 `1.34%`，且前段夏普 `0.24` 与后段 `0.84` 差距大，需更长历史与盲测，尚未经过完整样本外确认。
   - **预测市场（[C-20261108-PMCAL](../research/studies/2026-11-08/pm_calibration_20261108_result.md) / [PM 模型验证](../research/studies/2026-11-08/pm_model_validation_20261108_result.md) / [总纲](../research/PROJECT_DIGEST.md)）**：Polymarket BTC/ETH 日频 1,114 个合约的斜率 `b` 在 `1.00~1.06`，冷门偏差不成立；用历史波动率（60/240m）定价跑不赢市场定价（日频 skill 均为负，1h 样本仅 8 天且增量回归全负）。按 [总纲](../research/PROJECT_DIGEST.md) 登记，Polymarket complete-set 为 `0/9802`、掷硬币全负；HL 二元结果市场（2026-11-09 叫停）5 分钟切片价差中位 `11.6c`（60s 观测）/ `38c`（300s 观测），价差 `<= 2c` 仅约 `3%`，盘口仅在到期前约 15 分钟出现，流动性不可交易。
   - **链上套利（[总纲](../research/PROJECT_DIGEST.md) 2026-11-11 实测记录）**：CEX-DEX 资金费率套利在 700U 本金下净利约 1–3 美元/月（随本金线性缩放）；主网原子 MEV 受 gas 地板与构建者分成压制（EigenPhi 案例 `$15.8K` 营收中 `5.6 ETH` 分给 builder、searcher 仅留 `$1.5K`，约 90% 被 builder 拿走）；低 gas 链主流币跨 DEX 实测 12 组在 700U 名义下滑点超过价差全部为负。

---

## 二、研究方法与数据真实性铁律

1. **先提交冻结规格，再读取目标数据**
   - 任何新策略或新过滤条件，必须先把假设、标的、时段、计算公式、阈值、成本口径、终止条件写进规格文档（如 [hl-outcome SPEC](../research/studies/2026-11-22-hl-outcome/SPEC.md)）并提交 Git，之后才能跑数据。严禁先跑全市场看曲线再反写标准。
   - 看过的历史数据永远属于“探索期”，唯一样本外是封存线之后的新数据或筛选未使用过的标的。封存数据应物理隔离或在拉取时直接截断，不靠自觉。

2. **堵死所有隐蔽前视泄露路径**
   - 算子必须显式 `shift(1)`：`PROXY_VOL_Z_RAW` 曾用包含当根 K 线在内的均值/标准差算 Z-score（`REGISTRY` `P-03`）。
   - 分钟截断 trap：第一轮 PM 验证曾按“分钟 floor”对齐报价，把决策时刻之后同一分钟的报价和未收盘 K 线混入特征，制造出可观正 PnL；改为严格 `ts <= 决策时刻` 且仅用上一根已收盘 K 线后，PnL 大幅缩水（[PM 模型验证](../research/studies/2026-11-08/pm_model_validation_20261108_result.md)）。
   - 回溯评估 SQL 必须带截止时间过滤：`xnlh-ops run_evaluate` 曾缺 `AND ts <= ?` 截断导致评估读取未来 K 线（[DEC-20260925-05](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260925-05-788dff92)）。

3. **不要把测试工具/样本粒度的失败外推成市场规律（[DEC-20261004-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261004-01-a8f52930)）**
   - 在 `5s` 快照与 taker 假设下模拟被动挂单，根本无法复现排队位置和撤单时序，被高估的逆选择有一半是模拟器局限。结论只能写“在 14 天样本、taker 成本、5s 快照粒度下不可行”，禁止写“物理死路”。
   - 引入未充分对齐的指标会污染合取规则：`TRADE_INT` 降级为成交量变异系数后单独跑是 `-14.745 bp`，把它放进四指标合取把其余项一起拖垮到 `-24.85 bp`（`REGISTRY` `P-06`/`P-07`）。

4. **双边口径打架时，逐笔对 key 找分叉点，不要取平均（[DEC-20261004-01-R1](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261004-01-r1-eca577fe)）**
   - 不同脚本产出不同交易笔数或均笔差 15 bp 时，常见根因是：成本假定不同、去重规则不同、或者其中一方消费了本地滞后几天的 SQLite 镜像。
   - **禁止把阶段结论写进不可修改的 Git commit message**：提交消息不可修订，推错一句“路线已否定”会在日志里误导后来者；结论统一落进可修正的 `REGISTRY.md` / `DECISIONS.md`。

---

## 三、实盘执行、对账与风控防线（Rust 引擎踩坑）

1. **不可信估值一律 Fail-Closed，绝不轻易重置时代基准（[DEC-20260930-05](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260930-05-9fac0292) / [DEC-20261107-06](DECISIONS.md#decision-dec-20261107-06-zero-equity)）**
   - 事故根因：HTTP 200 返回缺失字段、或统一账户主 DEX 有钱而现货查询失败、`unwrap_or(0.0)` 静默产出 `0.0`，直接触发 `FRESH-START reset`，把 `peak_equity`、`consecutive_losses` 和 `kill_switch_stopped` 一并洗白；甚至启动路径未传可信标记，换日后 `day_start_equity=0` 会令 5% 日损闸门当晚永久失效。
   - 规则：拆清“接口成功且确实为 0（空余额列表）”与“接口失败/数值非有限/主 DEX 有钱但现货失败”；不可信状态必须在判断链最前端拦截，既不建立日锚点、不写库、不推进风控状态，也不允许开仓；可信零值须连续确认 3 周期（~90s）才重置时代，且人工复盘锁（10% 回撤节点）不随重置清除。

2. **降级视图与部分成交场景禁止盲目清仓注销（[DEC-20260925-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260925-01-11c9ada3) / [DEC-20261009-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261009-01-b60a2c63) / [DEC-20261106-01](DECISIONS.md#decision-dec-20261106-01-entry-scope)）**
   - 多 DEX 聚合持仓只要有一个 DEX 查询失败（`positions_degraded=true`），必须跳过外部平仓对账和撤销保护单，否则未查到的持仓会被当成“已平仓”并在交易所侧撤掉止损。
   - `reduce-only` 拒单绝不能直接认定已空仓：部分成交后用原全量发 reduce-only 会被拒，必须先查链上 `get_positions()` 确认真实残仓；同时必须穷举交易所拒单终态（如 `reduceOnlyRejected`、`reduceOnlyCanceled`、`Order would increase position size while reduce only` 及大小写/下划线变体等 16 种状态），未知状态保留挂起待人工或后续核对，不能清键丢账（`CRWV`/`AMD` 曾因此漏记）。

3. **禁止“假武装”与多重兜底互相踩踏（[DEC-20261008-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261008-01-424cd3f6) / [DEC-20261009-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261009-01-b60a2c63) / [DEC-20261003-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261003-01-7854a3a3)）**
   - 单一裁决官：交易所硬止损在位时，本地不并发抢发市价止损单；但“在位”不能只靠本地影子键，必须用 `get_open_orders()` 定期校验挂单确实存活，防止交易所因保证金等原因静默撤单形成裸奔。
   - 不要给已有内部清理的路径再外包一层“安全网”：外层兜底重读 `shadow_state` 时若遇到局部写失败竞态，可能反向保留旧单、撤掉新单。
   - 遇 HTTP 429 限速必须短路冻结（[DEC-20261007-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261007-01-93a0e16a)），保留真实状态码和响应上下文供排查，且降级期间严禁撤销现存硬止损单（`DEC-20261031-01` 实盘验证有效）。

4. **幂等键、容差边界与异常隔离**
   - 确定性业务键：`TRD_{sym}_{bar_time}` 和 `EXT_{sym}_{entry_time}` 配合 SQLite `trades(trade_id)` 唯一索引和单事务原子提交，防止超时重发或崩溃重启重复记账；入场发单防重用内存集合 `in_flight_entries` 代替 120s 锁表，不跨重启遗留死锁（[DEC-20260925-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260925-01-11c9ada3) / [DEC-20261008-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261008-01-424cd3f6)）。
   - 时间与价格校验留合理宽限：`KORU` 止损仅晚于循环起始 `detected_at` 53 毫秒、或分笔均价舍入超 `1e-6`，就曾卡死对账；宽限改为 60 秒 / `1e-5`，且单标的未结案只暂停该标的，避免拖死全账户开仓，同时留意卡账重试风暴（[DEC-20261106-01](DECISIONS.md#decision-dec-20261106-01-entry-scope) / [DEC-20261106-02](DECISIONS.md#decision-dec-20261106-02-stuck-evidence)）。
   - SDK 空闲后首次签名可能给出过期 nonce，需要 CAS / 重试处理；拒单后的延续信号不可跨小时继续追单（[DEC-20261102-01](DECISIONS.md#decision-dec-20261102-01-real-nonce-entry-clock)）。
   - 绝不用“750U 小钱”作为降低风控、测试或发布核验标准的借口（[DEC-20261107-04](DECISIONS.md#decision-dec-20261107-04-one-telegram)）。

---

## 四、数据工程、市场时钟与录制踩坑

1. **合约身份与交易时段必须显式、单源维护**
   - `KIOXIA` 以公司名在 `xyz` 上架而非东证代码，未命中静态表而落入 `Default=Us`，被 `is_eod` 在东京正盘强平、东京深夜放行（[DEC-20260929-02](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260929-02-e55659a2)）。
   - 依赖成交量指纹判断时段很脆弱：`KIOXIA` 在 30d 窗口东京窗占比 `61.15%`，但 14d（`55.77%`）和 21d（`57.97%`）已跌破 `60%` 门槛，会静默翻转成美股时段（[DEC-20260929-04](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260929-04-348e4aed)）。
   - 静态合约身份、交易时段（含美股夏令时 EDT 与冬令时 EST 自动切换、半日市 18:00 UTC 强平）与交易所假日表统一收口到 `contracts/` 单一来源，并生成 Python 与 Rust 两边代码，靠门禁校验一致（[code_check.py](../scripts/code_check.py)）。
   - 成交额门禁键名多套体系（`NCLD` vs `XYZ-NCLD` vs `XYZ-SKHX`/`SKHYNIX`）必须做双向归一化并用 `base_asset` 补别名；不要把“双端某天偶然输出一致”当成实现正确（[DEC-20260929-01](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260929-01-eb426f6f)）。

2. **短期易逝数据、完成判定与代理中断**
   - Hyperliquid 1m K 线 REST 接口只保留最近约 5,000 根（~3.5 天），且订阅不存在标的的 WebSocket 会断开整条连接、无成交分钟不推；改为每天双市场收盘空仓时段限速 REST 拉取。完成判定绝不能只看文件是否存在（11-04 曾因缺分钟被永久跳过），必须在窗口内校验行数 ≥1440 且 gzip 可正常解压（[sync_candles_1m.py](../scripts/sync_candles_1m.py) / [DEC-20261107-08](DECISIONS.md#decision-dec-20261107-08-review-followup)）。
   - 链上录制器（[onchain_recorder.py](../scripts/onchain_recorder.py)）数据交易所查不到历史、不可再生：服务器保留期仅 3 天时，一旦本机停拉数日，再打单个大包就会跨代理超时导致整包失败、服务端按 3 天 TTL 删掉，最终丢一段历史。对策是服务端保留期改为 14 天，本机拉取按时间最旧优先分批、超时时保住已到达部分（提交 `f44e49f0`、`26b8c36b`）。

3. **本地镜像不是生产事实；凭据严防泄露**
   - 严禁用滞后的本地 SQLite 副本推断线上仍在停写或正常（如 09-29 假熔断误判、10-04 `alpha_os` 误判），生产事实只以线上直查及加锁 `.backup` 副本为准。
   - 资金安全底线：主钱包冷存、服务器只放无提现权限代理钱包；只读面板进程若环境里出现交易私钥则直接拒绝启动（[app.py](../dashboard/app.py) / [CLAUDE.md](../../CLAUDE.md)）；Token/密钥绝不进日志，也不纳入普通备份或示例配置。

---

## 五、发布运维、跨平台与多 Agent 协作

1. **原子发布、停服联动与假绿灯防范**
   - 替换生产件先做同目录 stage + `mv -T` 原子替换，重启后核对 `/proc/<pid>/exe` 或磁盘文件的 SHA256 与来源提交一致；回退命令在切前报备并就地留备旧件。
   - [release_files.sh](../scripts/release_files.sh) 只替换服务器上已有的路径，引入新模块或静态文件必须先确认远端目录/文件落地。
   - 下线或停服某项组件时，必须同步清理巡检脚本和面板里针对它的陈旧告警项（例如停掉旧引擎 crontab 备份后，若不去掉 `watch.py` 和面板里的数据库备份检查，36 小时后必定误报，见 [DEC-20261108-09](DECISIONS.md#decision-dec-20261108-09-drop-db-backup-check)）。
   - 监控与面板面对代理超时要区分“瞬时丢失”和“服务器错误”：请求超时可短暂保留上次结果并标明过期时间，遇到 4xx/5xx/损坏响应则立刻标未知，不报假绿灯（[DEC-20261107-09](DECISIONS.md#decision-dec-20261107-09-panel-notebook)）。

2. **Windows 原生环境与跨境链路工程坑**
   - 本机代理（如 v2rayN `127.0.0.1:10808`）只绑环回地址；SSH 与脚本需显式走 SOCKS5 `connect.exe -S 127.0.0.1:10808`。Hyperliquid POST 大响应 `urllib` 易中断，实测 `requests` 配常规 UA 更稳；Binance（451）/ Bybit（403）受地区封锁（[总纲](../research/PROJECT_DIGEST.md)）。
   - 跨平台 Python 与构建：子进程二进制/管道通信严禁依赖 Windows 默认 `text=True`（会混入 GBK 与 CRLF），统一用 UTF-8 + LF 字节流；文件锁区分 POSIX `fcntl` 与 Windows `msvcrt.locking`；`zoneinfo` 需补齐 `tzdata`；Go 单静态产物须加 `-buildvcs=false -trimpath` 剥离 VCS 元数据保证不同环境哈希一致（[DEC-20260925-04](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20260925-04-927f2b60)、提交 `4fa5025b`、`f743e95f`）。

3. **防腐门禁与多 Agent 协作边界**
   - **门禁与分层验证（[AGENTS.md](../../AGENTS.md) / [code_check.py](../scripts/code_check.py)）**：纯文档只检 Markdown 与链接，不无差别跑耗时全量门禁；代码改动合入前跑全 6 道检查（语法、`F821`、契约一致性、`DOCS_AUDIT` README/模板防腐、Python 单测、Rust 全工作区单测）。
   - **防止权限自改（[DEC-20261003-02](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261003-02-566dc396)）**：规则文件变动不能由执行者自行判定“只是纯措辞”然后合入；必须用字面机械判定——只要删除/弱化限制词或新增放行词，一律强制单独审批。
   - **反向用例与真实入口验收（[DEC-20261015-02](history/DECISIONS-2026-10-and-earlier.md#decision-dec-20261015-02-f3347fff)）**：进程存活、日志无 `ERROR`、单元/门禁全过，不代表真实业务调用链没错；派发任务前先写清反向反例与真实现场边界，验收只认真实输入输出与版本/时间窗对应。
   - **仓库与磁盘卫生**：历史旧材料用 `git tag`（如 `pre-restructure-20261108`）或 `branches-archive-*.bundle` 收口并及时清理死 `worktree` 与 `target/`——单一个孤立 Rust `worktree` 携带的 `target/` 就曾占掉 2.7 GB 磁盘。

---

## 六、2026-11-18 停服清理后的本地与远端资产现状

- **生产服务器（`8.219.7.110`）**：`xnlh-onchain-recorder`、`xnlh-market-collector`、`xnlh-dashboard` 已停用并移除 systemd unit 文件，`admin` crontab 备份至 `/opt/xnlh/backup/crontab-final-20261118.txt` 后清空，`/opt/xnlh/{archive,bin,contracts,logs,quant,reports,.venv}` 已删除；仅保留 `/opt/xnlh/data`（`5.9G`）、`/opt/xnlh/backup`（`369M`）及未受删除授权的 `.env` / `.env.dashboard`。
- **本地研究与备份数据**：
  - `D:\XNLH\data\research\`（约 `1.69G`，带 `manifest.json` 与 `SHA256SUMS`）：Polymarket（5m / daily / week）、Binance BTC/ETH 1m、HL trend（2026-09-29 至 2026-11-08 原封存区间）、HL `subhourly.db`、HL `onchain` 录制数据。
  - `D:\XNLH-backup\`：保留 `market_collector`（xyz 盘口/逐笔）、`onchain`（含 4,407 个不在研究根目录的早期小时文件）、`candles_1m`、`2026-11-06`/`07`/`08`（旧实盘库、选股库、`local-data-legacy`）、`branches-archive-20261115.bundle`（149 个历史分支）及 `archive-local-20261108`。
- **Git 历史归档**：2026-11-08 整理前的全部突破策略、选股、回测、实盘引擎与历次发布证据保存在标签 `pre-restructure-20261108`（另有基线标签 `v2.4-multi-agent-baseline`、`v3.0-5d-macro-sector-swing`）。
