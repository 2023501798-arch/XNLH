---
doc_id: TSK-001
title: XNLH 项目任务总看板与模型交接港
type: task
status: active
owner: quant-team
created_utc: 2026-09-08T00:00:00Z
updated_utc: 2026-09-25T16:45:00Z
supersedes: REP-002
related:
  - quant/docs/STATUS.md
  - quant/docs/RUNBOOK-SHORT-ROLLOUT.md
---

# XNLH 项目任务总看板与模型交接港 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港 (Handover Dock)  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-09-26 00:45 BJT (T-OPS-08 Go 面板 19 端点契约补齐、高频抹空修复与静态同源 SHA256 门禁实装闭环，13/13 门禁全绿)

---

## 🌟 系统现役架构全景与职责界限卡 (System Architecture Card)

```
[云端生产机 (Production VPS)] ────────── (纯 Rust 独占交易撮合 + 零私钥只读运维)
  ├── xnlh-real.service          : 纯 Rust 秒级实盘撮合引擎 (开平仓/纳秒风控/独占私钥)
  ├── xnlh-ops (cron)            : 纯 Rust 内部运维 (07:15 UTC 面包度/对账/心跳)
  ├── run_daily.py (cron)        : Python 离线选股与七态轮换 (每周二 12:15 UTC, 引擎热装载)
  └── xnlh-dashboard.service     : Python Flask 5002 端口 (本地打磨验证期暂不替换)

[本地开发机 (Local WSL / Dev)] ────────── (单静态二进制高频运维 + 独立异构判官)
  ├── quant-go/bin/xnlh-ctl      : 全能外测与运维主控 (单静态 15MB, 涵盖体检/审计/对账/穿透/部署/面板)
  │     ├── check / trades       : 毫秒级本地体检与最近平仓对账
  │     ├── account / liquidity  : 零私钥全 11 DEX 链上资产与 L2 深度滑点穿透
  │     ├── probe / diff / sync  : 单标的穿透、本地 vs 云端差分对账与防 WAL 撕裂镜像
  │     ├── status / halt / trip : 免确认云端状态、受控停机与注入断路器熔断 (--confirm 护栏)
  │     ├── logs / deploy        : 实时日志穿透与 81 项逐比特同源并发增量部署
  │     └── serve                : 内嵌静态资源极速 Web 面板 (替代 150MB Flask, 冷启动 <5ms)
  ├── code_check.py              : 顶层 13 道强门禁守护 (提交前必跑, 涵盖跨语言物理对账与文档防腐)
  └── backtest_hl_baseline.py    : 官方基准回测引擎 (真实 1H K线 + 真实费率 + Plan C 保本)
```

### 🎯 当前活动任务收敛 (Active Focus)
- `T-FIX-05` **持仓视图降级时禁止外部平仓误判**: `done` (evaluate_exits_and_risk 与对账均加降级拦截，合并持仓视图，单测通过)
- `T-FIX-06` **入场下单模糊结果按 cloid 闭环**: `done` (K线稳定 trade_id/cloid、pending 锁超时自愈、未知网络超时保留锁拦截重发)
- `T-FIX-07` **外部平仓账务写入幂等化**: `done` (确定性 trade_id、唯一索引约束、insert_or_ignore 与 SQLite 事务原子化)
- `T-FIX-08` **恢复 Rust workspace 格式与 Clippy 硬门禁**: `done` (cargo fmt 0 diff, cargo clippy -D warnings 0 error, workspace 单测全绿)
- `T-FIX-09` **生产部署二进制留底与秒级 Rust 回退**: `done` (deploy_rust_binary.py 废除切回 Python 危险逻辑，自动备份 .bak-<sha>，支持 --rollback [sha])
- `T-FIX-10` **HTTP 429 错误保真与退避阶梯优化**: `done` (hl-client post_with_retry 消除 Unknown HTTP error 吞没，退避阶梯 200/600/1500ms)
- `T-FIX-11` **选股运维写生产池护栏与估值透明度**: `done` (xnlh-ops rotate 增 --allow-deprecated-algo 守卫，reconcile 标显式 estimated)
- `T-OPS-08` **Go 极速监控面板端点契约补齐与前端防漂移闭环**: `ready_for_cutover` (本地打磨完成，19 端点契约 100% 对齐，静态同源 SHA256 门禁闭环，单静态 15MB 二进制就绪，生产择机接管)
- `T-OPS-12` **实盘 vs 回测逐笔孪生对账 (AUD-001 G2)**: `blocked` (待 10 月初实盘平仓交易累积达 ≥ 30 笔时激活)
- `T-OPS-06` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full --write`)**: `ready_for_cutover` (同源闭环，DEC-20260925-05 补齐 T-74 豁免与截断前视，待下周二 2026-09-29 12:15 UTC 接管)
- **其余所有 T-OPS 外测运维工具项**: `[x] 全部验毕交付，单测 6/6 通过`

> **本轮防护与门禁修复完成口径**: T-FIX-05..11 与 T-OPS-08 已全部落实与单测回归通过；`cargo fmt --check`、`cargo clippy --workspace -- -D warnings`、`cargo test --workspace` (101 项)、`go test ./...` (7/7 包)、`code_check.py --skip-blind` (13/13) 及双引擎 `compare_rust_py.py` 全绿。

---

## 2026-09-23 轮次（三线架构演进：Go 外部运维工具集 xnlh-ctl 与生产去杂）

### 最终架构设想 (The Three-Line Vision)
彻底消除技术栈重叠、面子工程与冗余维护，建立严格分层的三线架构：
1. **Rust 生产内核 (Execution Tier)**：
   - `xnlh-real`（实盘撮合引擎、状态机、纳秒硬止损、0 GC、独占交易私钥）；
   - `xnlh-ops`（生产服务器内部带私钥运维：cron 面包度拉新、心跳自检、紧急清场 `cancel-all`）；
   - **终态**：生产服务器仅运行已编译纯二进制，云端彻底卸载 Python 运行时。
2. **Go 外测运维与管控 (Ops & Control Tier)**：
   - 产物：`quant-go/bin/xnlh-ctl`（单静态二进制 ~15MB，本地/外测节点免安装运行，冷启动 < 5ms）；
   - **核心职责**：零私钥全 DEX 链上穿透、毫秒级本地体检与平仓对账、流动性深度探针、极速发布、轻量级无依赖监控面板；
   - **终态**：开发者/运维人员的所有高频日常交互，全部收归单二进制工具，告别 30+ 秒 Python 解释器等待。
3. **Python 离线研究沙盒 (Research Tier)**：
   - 纯离线目录 `quant/research/`（因子挖掘、多因子组合、回测与统计检验）；
   - **终态**：彻底退出线上生产与运维链路，作为纯离线研发沙盒独立存在。

---

### 演进原则与推进策略（Strangler 双轨绞杀模式）
1. **现行真源不动，逐项成熟接管**：Python 现行业务线作为基线保持运行；Go 在旁侧逐项开发，每项通过与 Python 的计划级/输出级对账后，才接管实际命令。
2. **只读默认红线 (`mode=ro`)**：所有“查看/审计/探针”类命令绝对只读、零私钥、零副作用。写操作严格限制在 `deploy` 与 `rotate` 两个命令中，且必须具备显式 `--execute` / `--dry-run` 护栏。
3. **两类 Python 明确区分**：
   - **云端 Python**（collector / dashboard / run_daily）：全面清退目标；
   - **判官 Python**（本地双引擎物理同源对账 `compare_rust_py.py`、契约审计）：长期保留，利用跨语言异构实现形成第三方裁判，杜绝自指偏见。

---

### 演进细分任务清单 (按 ROI/风险比重排)

- [x] `T-OPS-01` **Go 基础底座搭建与首批高频命令实装 (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/` 模块与 `bin/xnlh-ctl`（单静态二进制，锁定 `modernc.org/sqlite v1.33.1`，适配本地 Go 1.22.2 原生直编）。
  - 已实装命令:
    - `check`: 本地 DB 完整性、断路器、新鲜度核验（实测 29~37ms，比 Python 快 400+ 倍）。
    - `account`: 零私钥并发扫全 11 个 DEX（**严格落实 T-25 契约**：永续 `accountValue <= 0` 时自动回落 `spotClearinghouseState` 现货 USDC 兜底，实测精准读取 $799.09 USDC）。
    - `probe --symbol <S>`: 单标的穿透探针（本地 DB 键值 + 链上真实持仓与挂单双重视角）。
    - `trades [--limit N]`: 最近平仓成交对账表与胜率指标汇总（实测 33ms）。
  - 验收与回滚: 已通过独立复验，`deploy.py --dry-run` 0 断链，现货兜底逐比特吻合。

- [x] `T-OPS-07` **Go 模块工程护栏、轻契约与顶层门禁接入 (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物:
    1. `quant/scripts/code_check.py` 接入第 12 道门禁 `GO`（`go vet` + `go test` + `GOTOOLCHAIN=local go build`，实测 12/12 PASS）；
    2. 制定并交付 `quant/docs/GO_OPS_CONTRACT.md`（STD-001 标准，定义只读红线、零私钥、T-25 统一账户兜底口径与退出码标准）；
    3. 交付 `quant-go/README.md`（MOD-013）并完成 `quant/docs/INDEX.md` 正式双向登记。

- [x] `T-OPS-04` **极速并发代码发布与断链保护工具 (`xnlh-ctl deploy`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/deploy.go` 与 `xnlh-ctl deploy` 子命令。
  - 核心语义复制与增强:
    1. **清单 100% 同源**: 动态扫描 + 静态登记严格复制 81 项 manifest，断链直接 `[MISSING]` 拦截退出；
    2. **计划级逐字对账**: 实测 `python deploy.py --dry-run` vs `xnlh-ctl deploy --dry-run` 输出 85 行 MD5 逐比特吻合 (`3e979ee660bcc415b4511387a0294b8a`)；
    3. **双端口代理穿透**: 7897/10808 自动探测注入 ProxyCommand，强制 `scp -O` 协议；
    4. **安全护栏**: `git status` 脏树拒绝拦截 (退出码 6, `--allow-dirty` 放行)、MD5 重启前前置校验 (fail-closed)、9 行 `CRON_MANAGED` 调度保护；
    5. **二进制自动留底**: 部署 Rust release ELF 时自动获取远端旧版 SHA256 并生成 `.bak-<old_sha>` 留底副本，支持无痛一键秒级回滚。
  - 验收证据: 单测 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-02` **L2 订单簿深度与滑点穿透探针 (`xnlh-ctl liquidity`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/hyperliquid/client.go` (扩展 `GetL2Book`)、`quant-go/pkg/ops/liquidity.go` 与 `xnlh-ctl liquidity` 子命令。
  - 替代与闭环:
    1. **闭环 AUD-001 G1 缺口**: 正式上位替代 Python 孤立脚本 `quant/scripts/audit_hl_liquidity.py`；
    2. **三道硬门禁实证**: 严格落地 Spread (≤20bps)、前 5 档名义深度 (≥$2000)、$1000 吃单滑点 (≤0.15%)；
    3. **别名自动转换**: 支持 `SAMSUNG` 映射 `xyz:SMSN`、`SKHYNIX` 映射 `xyz:SKHX` 及 `hl_meta.json` 自动解析；
    4. **实测闭环**: 实测 `BTC,ETH,ARM,NBIS,SAMSUNG` 5 标的在 ~4s 内全部 PASS（价差 0.1~3.1bps，深度均超标，滑点 0.00%~0.01%）；
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-03` **本地 vs 云端影子状态与数据库比对 (`xnlh-ctl diff`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 边界划定: 坚决不碰跨语言物理同源判官（`compare_rust_py.py` 必须留在 Python，避免 Go 成为第三个实现引发自指风险）；聚焦于纯 DB 层数据对账，零私钥对比本地拉取库与云端库。
  - 交付物: `quant-go/pkg/ops/diff.go`、`quant-go/pkg/ops/diff_test.go` 与 `xnlh-ctl diff` 子命令。
  - 核心对账能力与实测:
    1. **多维度对账闭环**: 覆盖表行数比对（`trades/equity/snaps/signals/event/shadow`）、最新权益与时效偏差计算、断路器熔断状态（`kill_switch_stopped`）一致性核验、最新批次持仓比对、影子状态参数（`peak_equity/day_start/alloc_*`）漂移探针；
    2. **纯计算解耦**: 比对算法彻底与网络/数据库解耦为 `ComputeDiff` 纯函数，单测涵盖完全一致、严重落后、断路器差异、持仓不一致、影子参数漂移场景；
    3. **实测闭环**:
       - 镜像前对账：精准检出本地数据库落后云端 206.6 分钟、`equity` 缺少 396 行、`consecutive_losses` 存在 1 vs 0 漂移，并智能提示推荐 `sync`；
       - `sync` 后再对账：时效偏差瞬间收窄至 `< 1分钟`，`shadow_state` 21 vs 21 0 差值完全同源。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-05` **轻量无依赖单静态文件监控看板 (`xnlh-ctl serve`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 目标: 淘汰内存占用 150MB、冷启动慢的 Python Flask 面板（`app.py`）。
  - 交付物: `quant-go/pkg/serve/` 全套实现（内嵌静态资产、系统探针、15 个核心只读 REST API、Gzip 中间件、Basic Auth 中间件）与 `xnlh-ctl serve` 命令。
  - 核心防护与实测:
    1. **静态全内嵌，防二进制膨胀**: HTML/CSS/JS/Manifest/Poster 采用 `//go:embed` 打包，`wallpaper.mp4` 大媒体严格排除在二进制外（防止膨胀 14MB+），改为磁盘动态探测流式分发；二进制严格维持在 15MB；
    2. **冷启动与资源飞跃**: 启动耗时由 Python Flask 的 ~2.5s 骤降至 `< 5ms`，内存占用由 150MB 降至 `< 15MB`；
    3. **时序与数据安全**: `/api/equity` 内存反转为升序（oldest first），确保前端资金折线图渲染无逆转；全链路 SQLite `mode=ro` 只读；
    4. **鉴权兼容**: 支持 `DASHBOARD_USER`/`DASHBOARD_PASS` 安全环境变量鉴权与 `--no-auth` 调试模式；未鉴权与错误鉴权精准 401 拦截，正确鉴权 200 放行；
    5. **实测闭环**: 本地端口实测 HTML 挂载 200 OK、`/api/equity`、`/api/trade_stats`、`/api/system_status` 核心数据精准响应。
  - 验收证据: 单元测试 4 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-06` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full`) (100% 同源闭环 / DEC-20260925-02)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 2026-09-20 起经由提交 `bc5e542`、`28712d1`、`85e2683`、`10b18c5`，Rust 选股引擎已完整实现 AssetScore v2 与七态慢速状态机，5 步全量数据管线打通；2026-09-25 实盘核验 Python vs Rust Top 5 标的、排名与换防动作 100% 逐字吻合，DEC-20260925-02 批准由纯 Rust `xnlh-ops rotate --full --write` 于下周二（2026-09-29 12:15 UTC）接管生产换池。

- [x] `T-OPS-08` **Go 极速监控面板全端点契约补齐与前端双副本防漂移 (100% 契约闭环 / DEC-20260925-06)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 逆向对齐前端 `panel.js` 全部 17 个端点，补齐 `/api/price_history`, `/api/market_radar`, `/api/data_center`, `/api/factors` 4 个核心端点；重构 `HandlePositionMonitor`（补充 `details` 字典）与 `HandleFastPoll` 聚合数据，根治高频轮询抹空前端的缺陷；同步补齐前端徽章并实装 `code_check` 前端三文件 SHA256 同源校验门禁；扩充 `server_test.go` 覆盖 19 个端点业务断言；单静态 15MB 二进制 `xnlh-ctl` 构建就绪，具备生产平滑替代 Python Flask 的完整能力。

- [x] `T-OPS-09` **云端生产数据库安全拉取与快照镜像 (`xnlh-ctl sync`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/sync.go` 与 `xnlh-ctl sync` 子命令。
  - 核心防护与实测:
    1. **杜绝 WAL 页撕裂损坏**: 远端强制 `sqlite3 .backup` 生成单事务点快照后传输，杜绝直接 scp 活跃 WAL 活库；
    2. **自动备份与回退**: 支持 `--backup`，替换本地前自动归档旧库至 `backup/server-<ts>/`；
    3. **本地完整性拦截**: 传输后以 `PRAGMA integrity_check` 核验通过方可落地；
    4. **实测闭环**: 成功拉取云端生产 `trading_log.db` (4.57MB)，紧跟运行 `xnlh-ctl check`（0.7 分钟新鲜度）与 `xnlh-ctl trades`（最新 7 笔与 AUD-001 记录二云端核验 100% 吻合）。
  - 验收证据: 单元测试 2 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-10` **生产多服务远程日志流穿透与诊断 (`xnlh-ctl logs`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/logs.go` 与 `xnlh-ctl logs` 子命令。
  - 核心能力与实测:
    1. **多服务无感穿透**: 覆盖 `real` (trading.log), `doctor`, `signals`, `breadth`, `preflight`, `universe`, `dash` (journalctl)；
    2. **代理双端口自动穿透**: 自动探测 7897/10808 并注入 SSH 隧道；
    3. **语法高亮与安全流式**: 终端 ANSI 语法高亮 (ERROR/FAIL 红, WARN 黄, OK 绿)，支持 `-f/--follow` 实时流跟踪，安全捕获 SIGINT 优雅退出；
    4. **实测闭环**: 实测 `logs --lines 15` 秒级回显云端实盘心跳行，实测 `logs --service doctor` 输出远端诊断日志。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。


- [x] `T-OPS-11` **零私钥应急熔断与拉停控制通道 (`xnlh-ctl halt / trip / untrip / status`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 目标: 黑天鹅行情或系统异常时在本地一键控盘与安全拉停。
  - 交付物: `quant-go/pkg/ops/control.go`、`quant-go/pkg/ops/control_test.go` 与 `xnlh-ctl halt / trip / untrip / status` 子命令。
  - 核心防护与实测:
    1. **零私钥安全注入**: 绕过私钥限制，直接通过受控 SSH 隧道向云端生产 SQLite `shadow_state` 写入 `kill_switch_stopped='1'`、`kill_switch_reason=<reason>`、`stopped_at=<ts>`，实盘 Rust 引擎（`breaker.rs`）在下个秒级循环直接 fail-closed 停止一切新开仓；
    2. **二次确认强制护栏**: `halt`、`trip`、`untrip` 必须带 `--confirm`；未带时本地直接拦截返回退出码 1，严禁发起网络探测；
    3. **状态秒级探针**: `status` 免确认一键回显远端 systemd 服务存活（`active/inactive`）与断路器当前状态（`NORMAL/TRIPPED`）；
    4. **实测完整闭环**: 实测 `trip --confirm --reason 'ops_verification_probe'` 写入云端落库，紧跟 `status` 验证断路器精准变为 `[TRIPPED (已熔断)]`（触发时间与原因吻合）；随后实测 `untrip --confirm` 成功复位云端状态为 `[NORMAL (正常运行)]`。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [ ] `T-OPS-12` **实盘 vs 回测孪生逐笔同源对账闭环 (闭环 G2 缺口)**
  - owner: quant-team | status: todo
  - 目标: 解决当前 `trades` 仅看平仓收益的浅表局限，闭环 AUD-001 记录的 G2 缺口。
  - 范围: 提取实盘真实入场时刻行情，驱动 Python 回测引擎进行反事实孪生回放，严密校验“实盘入场时回测是否也出信号”、“实盘出场点与回测点是否逐 bar 对齐”。
  - 解锁条件: 待实盘样本量累积充足（当前 7/30 笔，预计 10-01 前后达标）。

- [x] `T-OPS-13` **Go 运维模块单元测试全覆盖 (消除 O5 门禁空转) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 目标与消解: 彻底解决 AUD-001 O5 记录的“门禁半空转”保留意见，实现所有 Go 子包单测 100% 覆盖。
  - 交付物:
    1. `cmd/xnlh-ctl/main_test.go`: 重构解耦 I/O 与退出码，测试无参、--help、-v/version、未知命令、probe 缺少参数、非法 flag 退出码；
    2. `pkg/config/paths_test.go`: 覆盖 env 注释/引号/空值解析、多路径回退、环境变量覆盖；
    3. `pkg/db/trading_log_test.go`: 基于独立只读 SQLite 实例，覆盖 position 快照最新批次与 `__FLAT__`/size=0 过滤、最新权益提取、平仓记录倒序与 limit、shadow_state 浮点与断路器判定、表行数统计、三种时间戳格式解析与错误处理；
    4. `pkg/hyperliquid/client_test.go`: 基于 `httptest.Server` mock，覆盖 DEX 符号规范化、并发 11 DEX 持仓汇总、未成交触发止损单过滤、永续 vs 统一账户（现货 USDC 兜底）双口径解析、L2 订单簿深度与价差计算、HTTP 5xx 错误拦截；
  - 验收证据: `go test -v ./...` 实测 5/5 包通过（耗时 0.28s），`code_check.py` 第 12 道门禁 `GO` 消除一切 `[no test files]`。

- [x] `T-FIX-05` **持仓视图降级时禁止外部平仓误判**
  - owner: quant-team | status: done (2026-09-25，落实 evaluate_exits_and_risk 与 reconcile_external_closes 降级守卫，单测 test_tfix05_degraded_positions_skips_external_reconciliation 通过)
  - 现状证据: `hl-client::get_positions()` 在任意 DEX 请求失败时跳过该 DEX、返回其余 DEX 的部分结果，并置 `positions_degraded=true`；`xnlh-real::evaluate_exits_and_risk()` 在进入新开仓判定前调用 `reconcile_external_closes()`，该对账函数枚举 `entry_time_*` 并将未出现在当前列表中的仓位按外部平仓处理。当前 degraded 检查仅位于 `evaluate_entries()`，不足以保护对账、清键、估算记账及 SL 撤销。
  - 风险: 暂时未查询到的 DEX 持仓可能被误认为已平仓，造成错误 `trades`/断路器记录、清除本地持仓状态并撤销仍需保护的交易所 SL。
  - 修复范围: 对账必须拿到完整、可确认的全 DEX 持仓视图；查询失败/解析失败/扫描范围不完整时不得推断平仓，不得清状态或撤保护单。明确 degraded 标志与缓存结果的语义；恢复完整视图后再执行缺仓确认（如需连续轮次确认，阈值和重启语义须明确）。
  - 验收标准: ① mock 一个 DEX 有在仓、另一个 DEX 请求失败，运行风险周期后原仓位键、账务、断路器与 SL 均不被误清/误记；② 完整视图确认仓位消失时仍能正确对账一次；③ 查询恢复后正常持仓不被误报；④ 覆盖主 DEX 失败、HIP-3 DEX 失败、HTTP/解析失败、缓存 degraded 传播及重启场景；⑤ `cargo test -p xnlh-real -p hl-client`、Rust 契约审计及 `code_check.py --skip-blind` 通过。

- [x] `T-FIX-06` **入场下单模糊结果按 cloid 闭环**
  - owner: quant-team | status: done (2026-09-25，基于 K 线时间戳生成确定性 trade_id/cloid，添加 pending 门禁与超时自愈，网络超时未知时保留锁防重发)
  - 现状证据: `HlClient::place_order()` 将 cloid 提交给交易所，但请求错误直接返回，没有按 cloid 查订单/成交；`evaluate_entries()` 收到错误会删除 `pending_fill_*`。重试生成的 trade_id/cloid 带新周期时间，不能依赖相同 cloid 自然幂等。
  - 风险: 请求可能已被交易所接受但响应丢失；本地释放 pending 后若仓位视图也暂时未反映首单，后续信号周期可能发出第二张入场单。当前是待验证的故障窗口，未证明生产已发生重复成交。
  - 修复范围: 区分确定拒绝/确定未成交与结果未知；结果未知时以稳定业务键派生的 cloid 查询订单及成交，确认终态前保持持久 pending 并禁止重复下单；查询不可用时 fail-closed、可观测且可恢复。明确 IOC 已取消但部分成交、完全成交、请求超时、进程重启各自处理。
  - 验收标准: ① mock“交易所接受/成交但响应超时”，重试和重启后不产生第二笔订单且正确恢复真实成交数量/均价；② 确定拒绝或 IOC 零成交后可安全释放 pending；③ 部分成交只记录真实成交量并保护残仓；④ cloid 在进程重启/同一业务信号重试时稳定，后续不同业务信号可生成新键；⑤ 错误反查不得被误当作未成交；⑥ `hl-client`/`xnlh-real` 回归测试、契约审计和项目门禁通过。

- [x] `T-FIX-07` **外部平仓账务写入幂等化**
  - owner: quant-team | status: done (2026-09-25，trades 表唯一索引约束、基于入场时间的确定性 trade_id、insert_or_ignore 配合 SQLite 事务原子化，单测 test_tfix07_external_close_idempotency_and_tx 通过)
  - 现状证据: `trades.trade_id` 在引擎建表定义中不是主键且无 UNIQUE 约束；`LiveTradeRecord::insert()` 使用普通 INSERT。`reconcile_external_closes()` 写成交记录后，事件、断路器更新、跟踪键清理分步执行，部分错误被忽略；如果写账成功而清键失败，后续周期可能再次生成外部平仓记录。
  - 风险: 同一外部平仓可能重复计入 `trades` 或重复更新断路器；此外触发止损估值价并非交易所真实 fill，账本必须清楚标记估值性质并尽可能从真实 fills 重建。
  - 修复范围: 为一次平仓定义跨重启稳定的业务事件 ID/唯一约束；将 trade、已处理事件标记、断路器结果和本地持仓状态更新设计为可重放/幂等的事务边界，避免任一中间失败造成重复记账。区分真实 fills 与触发价估值，不能把估值伪装为实际成交价。
  - 验收标准: ① 在成交写入后、清键前注入故障并重启/重复对账，只保留一条 trade，断路器只更新一次；② 任意写入步骤失败后可安全重放并最终收敛；③ 真实 fill 可取时按交易所成交聚合数量/均价/费用，取不到时记录显式 estimated 标识及来源；④ 旧数据库升级迁移保留历史数据且重复键处理策略可审计；⑤ 覆盖 SQLite 事务回滚/重复事件/重启重放的测试，Rust 契约审计与项目门禁通过。

- [x] `T-FIX-08` **恢复 Rust workspace 格式与 Clippy 硬门禁**
  - owner: quant-team | status: done (2026-09-25，全工作区 cargo fmt 格式化收敛无 diff，修复所有 Clippy -D warnings 警告)
  - 现状证据: 本轮 `cargo check --workspace` 与 `cargo test --workspace` 通过；`cargo clippy --workspace -- -D warnings` 在 `quant-core/src/types.rs`、`universe-engine/src/lib.rs`、`universe-engine/src/registry.rs` 报错；`cargo fmt --check` 报 workspace 多处格式差异，因此定制 Rust 审查流程的完整硬门禁未全绿。契约审计实盘域 ERROR 0/WARN 12、`code_check.py --skip-blind` 为 13/13 PASS，但不能替代 fmt/Clippy。
  - 范围: 修复 Clippy 阻断项并将 workspace 格式化收敛到当前 Rust toolchain；审阅格式化差异，避免无关行为变更；记录工具链版本，避免本地/CI 格式漂移。
  - 验收标准: `cargo fmt --check`、`cargo clippy --workspace -- -D warnings`、`cargo check --workspace`、`cargo test --workspace` 全通过；`rust_contract_audit.py` 实盘域 ERROR 0；`code_check.py --skip-blind` 全通过。该任务只恢复门禁基线，不自动代表 T-FIX-05..07 的行为风险已修复。


---

## 2026-09-20 轮次（T-72 做空恢复 · T-75 止损口径对齐 · R1~R5 部署 · 文档治理）

> 摘要与**未决项**（2026-09-20 轮次交接底稿：当日详情见 `DECISIONS.md` DEC-20260920-01..05 与 git 提交历史）。

- **当日已完成（均已部署，改动细节见 HND-001 与 `DECISIONS.md` DEC-20260920-01..05）**:
  - T-72 审计闭环：恢复做空（对齐回测双向口径）+ POLL_INTERVAL 死配置修复 + WS/REST 竞态孤儿 SL + `ALLOW_SHORT` 降级开关。
  - T-75 止损口径对齐：交易所 SL 由固定 3% 收紧为 `min(3%, 结构止损≈0.3%)`（**DEC-20260920-05**）+ 跳空穿 SL 放弃入场守卫 + R1 引擎内兜底结构止损。
  - R3~R5：reconcile 方向/成本价核对 + 挂单 cloid 解析；门禁加固（`code_check` 坏库防御、`param_audit` 扩至 50 项含常量数护栏）。
  - 部署纪律：`deploy_rust_binary.py` 脏树拒绝部署（`--allow-dirty` 放行）+ 部署前强制 `cargo build --release`。
  - 文档治理：5 份未登记文档补页眉并登记 INDEX；类型归一（`contract`→`standard`、`plan`→`task`/`log`、`manual`→`runbook`、`reference`→`module`）；
    做空 SOP 归位 `RUN-003`（HND-001 §8 收缩为指针）；`PLAN-RUST-CONV-001` 已完成 → `deprecated`；CLAUDE.md 死引用与陈旧计数修复。
- **观察期（2026-09-21 起）**: 止损收紧 + 做空恢复首次实盘运行 —— 观察清单 / 秒级回滚见 `RUNBOOK-SHORT-ROLLOUT.md`（RUN-003）。
  **✅ 首笔验收已通过（2026-09-21 02:00 UTC，SAMSUNG 多单）**：信号 EXECUTED → 全额成交 1.618 @ 195.466（滑点 ~1.6bps）→
  `event_log` 两口证据 `position_opened` + `sl_armed`（trigger 193.6872）→ **链上实测挂单**
  `SAMSUNG side=A sz=1.618 trigger=Price below 193.69 limit=189.81`（=trigger×0.98 滑点缓冲，与代码逐位吻合）
  → 本地 shadow_state（sl_px/sl_pct 0.91%/cloid/peak）逐项一致 → reconcile 持仓 100% 对齐、敞口 40.1%、断路器未触发。
  03:00 UTC 第二笔 **KORU 多单**（boot 周期开出，15.2 @ 20.804，SL 20.4933 即时挂上）；两笔 SL 均经链上逐一核验。
  "全通"边界更新：成交质量已采样；SL 真实触发价已挂（未触发）；完整循环仅剩"出场→落账"等市场给结果。
  **✅ 首个完整循环闭合（2026-09-21 06:00 UTC）**：SAMSUNG `timeout` 出场（持满 3h，197.6 平，**+3.40 USDC**）
  + KORU `eod` 出场（06:00 UTC，20.73 平，**−1.18 USDC**）；`trades`/`event_log` 双落账（exit_type/净盈亏/手续费齐全），
  出场链路逐段留痕（撤旧 SL → 市价平仓 → `__FLAT__` 快照 → 告警）；终态链上 **0 持仓 / 0 挂单（全 DEX）**、
  doctor **0 问题**、权益 790.77 → 793.03。**"完整循环"段采样完成**；观察期剩余未采样：SL 收紧档位被市场打到、做空恢复的首个完整样本。
  **同批实测发现 [T-FIX-02]**：平仓同周期 `ensure_exchange_sls` 按轮初陈旧持仓表补挂一张 reduce-only 孤儿 SL
  （SAMSUNG/KORU 两笔 100% 复现，`trading.log` 4248-4252 / 4370-4380）→ 反向清扫 2 轮内自动撤除，无害自愈。
  **核验中发现并修复对账工具两处缺陷（已上云）**：① `reconcile` 本地持仓"逐标的取最新行"会把平仓残留
  误报幽灵仓（09-18 NBIS 实测）→ 改"最新一批"（与面板同口径）；② 挂单核对手写主 DEX `openOrders`，
  xyz 上的 SL 完全不可见 → "[PASS] 无滞留挂单"假绿灯 → 改 `HlClient::get_open_orders` 全 DEX + 归因分类；
  ③ `cancel-all` 补 dotenv 自加载（紧急工具手工直跑此前缺 KEY 失效）。
  **★ SL 判据恒假 bug（部署当日发现，已修复并二次上线）**：HL `frontendOpenOrders` 响应**无 "sl"/"tp" 分类字段**
  （仅 `triggerCondition` 文本 + `cloid`），解析层误把 triggerCondition 填进名为 `tpsl` 的字段 → 全仓 6 处
  `tpsl == Some("sl")` 判据恒假：引擎残留/孤儿 SL 清理路径整体失效、doctor 对全部持仓误报"交易所无 SL 裸奔"、
  孤儿止损检测失效、reconcile 误报未归因。修复 = 解析补 `cloid`/`trigger_condition` + `is_protective_trigger()`；
  引擎清理改"先挂后撤"（挂新成功后清其它保护单、排除新 cloid，保留 E03 无裸奔窗口）；doctor/reconcile 用
  cloid 与本地键精确归属。**部署后实证**：reconcile 两笔 SL `[OK] cloid 一致`、doctor **0 问题**。
  部署链路同日加固：`deploy.py` scp 强制 `-O` + 代理端口实测探测（10808 曾整段失效而 ssh_config 指向它）。
- **待办（自 `MAP-001` §7 迁入，2026-09-20；原文档不再承载任务）**:
  - [x] `T-OBS-1`/`T-OBS-2` 信号健康观测（频率/去重/方向分布/静默与单边检测）
    owner: quant-team | status: **已部署** (2026-09-20, 9956e5d；二进制 `98129517…` 上线, 实盘引擎零重启)
    交付: `xnlh-ops signals --days N [--push] [--json]`；口径 = 只计 `status='EXECUTED'` 信号
    （与 trades 逐笔吻合）；含两条 Python health.py 未覆盖的探针：全池零信号（策略静默失效）、
    单边方向为 0（DEC-20260920-01 事故形态回归检测）。
    cron: 每日 21:10 UTC `signals --push`（美股收盘后, Telegram）→ `/opt/xnlh/data/logs/signals.log`
    部署基线 (21 日窗口): EXECUTED 7 条, LONG 42.9% / SHORT 57.1%, KORU 静默, 零问题
  - [x] `T-OBS-4` 盘前自检门禁 + `T-OBS-5` 主网空放冒烟
    owner: quant-team | status: **两项均已完成并实证** (2026-09-21, 6343442)
    交付: `xnlh-ops preflight`（8 项只读: 时钟/磁盘/服务/引擎活性/日志/门禁/信号链路/账户可达;
    任一红退出码 1; cron 每交易日 00:45 与 12:45 UTC `--push`）+
    `xnlh-ops smoke-order --symbol SNDK [--execute]`（远端 post-only + 远端触发单挂后即撤）。
    云端实测: preflight 8/8 全绿; **smoke --execute 全通**（限价单 oid 550845122099 + 触发单
    oid 550845134600 均被接受 → 双双撤销 → 终态 0 挂单; 独立复核持仓 0 / 资金 790.766911 逐位未变）
    → **关闭"下单/SL 挂单路径在新二进制下从未执行过"这一黑洞** (09-18 拒单事故的同类路径)。
  - [ ] `T-OBS-3` Alpha 健康监控（`health.py:128`）
    owner: quant-team | status: blocked (样本量) | 解除条件: 观察期样本充足（对应原 `[WAIT-SAMPLE] #11`）
  - [x] `T-AUDIT-1` `quant/scripts/` 对账脚本覆盖完整性扫描 — **完成 (2026-09-22, 只读)**
    owner: quant-team | status: done | 交付: `quant/docs/AUDIT_RECONCILE_COVERAGE.md` (AUD-001, 已登记 INDEX)
    结论: 31 脚本 × 17 ops 子命令全覆盖矩阵 (✓7 / △7 / —14 不纳入); **真缺口 3 条**:
    G1 L2 流动性门禁审计 (附 `hl_liquid_whitelist.json` 零消费方洞见) / G2 实盘↔回测孪生逐笔对账 /
    G3 OOS 反事实门禁; G2+G3 与 #11 (WAIT-SAMPLE) 合并跟踪, G1 列 P3 设计议题; **无阻塞项**。
    每条缺口附可复跑 grep 证据命令 (报告第三节); 未碰生产代码与 `quant/research/`。
    acceptance: 列出"Python 有对账工具但 Rust 侧缺"的清单（MAP-001 §7.4 的未扫描边界）— 已满足
  - [x] `T-FIX-01` 外部平仓对账方向 fallback 空头误记（2026-09-21 代码审视发现）
    owner: quant-team | status: **已修复并部署（本地 `aa44e71`；第四批 08:37 UTC 上线，
    `xnlh-real` sha256 `3b0906db…`，验收见 STATUS 2026-09-21 第四批；上一代 `1cd61c93…` 留底）**
    位置: `quant-rs/bins/xnlh-real/src/engine.rs`（`reconcile_external_closes`）——
    修复: `prev` 缺失时回退快照**带符号** size（新纯函数 `external_close_direction`），
    双缺失才用旧的保守默认（多头）；单测 6 例锁定（含 prev 优先于快照）。
  - [x] `T-FIX-02` 平仓同周期补挂孤儿 SL（2026-09-21 首个完整循环实测发现）
    owner: quant-team | status: **已修复并部署（本地 `aa44e71`；第四批 08:37 UTC 上线，sha256 `3b0906db…`）**
    根因: `positions` 是平仓**前**抓取的快照，本轮刚平标的仍在其中 → 守卫对已平仓位补挂
    reduce-only 孤儿 SL（另连带幽灵持仓快照行 / equity 计数滞后一拍 —— 同一根源）。
    修复: 新纯函数 `drop_just_closed` 在 `evaluate_exits` 后就地剔除"已平"标的
    （轮初快照 ∪ `closed_this_cycle`），一处修三处；单测覆盖剔除/保留两类资产。
    部署后复验点: 下一笔平仓日志不得再出现 "armed → Orphan candidate" 配对。
    验证: cargo test 36/36 绿（含 2 条新回归）; `code_check` 11/11 PASS; 契约审计实盘域 ERROR 0。
  - [x] `T-FIX-03` Rust 侧缺「Plan C 保本锁上链」(Python `T-24` 移植遗漏)（2026-09-23 出场机制追查发现）— **已修复 + 单测补齐 + 已部署**
    owner: quant-team | status: done | 部署: **2026-09-23 06:18 UTC（`xnlh-real` sha256 `cd7d4c0c…`，远端强一致）** | 位置: `quant-rs/bins/xnlh-real/src/engine.rs`（`calculate_expected_sl` 与 `ensure_exchange_sls`）
    实现:
    ① 纯函数 `calculate_expected_sl` 解耦计算：多空双向支持，`peak_pnl ≥ BE_THRESHOLD (1.5%)` 时期望触发价切入 `entry ± be_buffer`，未达标保持初始结构止损。
    ② `arm_exchange_sl` 签名解耦：直接接收计算好的期望 `trigger_px`，不再在内部隐式折算。
    ③ 换防幂等与防裸奔：沿用 E03 先挂后撤逻辑，档位漂移自动识别（`|stored - expected| / expected > 0.001`），换防成功写入新键，后续轮次天然幂等跳过（0 额外 API 增量）。
    ④ 单测覆盖：`test_tfix03_breakeven_sl_calculation`（纯函数 4 例，实现方）+ **验收方补 2 条行为测试 (2026-09-23)**：
    `test_tfix03_breakeven_upgrade_rehangs_exchange_sl`（达标 → 触发价换挂 100.2 + 新 cloid + 恰 1 次 `sl_armed` 事件）
    与 `test_tfix03_breakeven_upgrade_is_idempotent`（已武装态跨 120s 节流窗仍 0 次挂单、cloid/触发价不变 —— 幂等由"无漂移"保证而非节流掩盖）。
    证据: `cargo test -p xnlh-real` → **39 passed / 0 failed**（原 37 + 2）。
    部署与验收（2026-09-23）: 部署前守卫 = `quant-rs` 树干净 ✓ / **在途持仓 0** ✓；service `active`、
    NRestarts=0；启动行 C-09 哈希 `bd92ed9d…` 与部署前一致（BE 常量**原已在指纹清单** → 哈希不变，
    此前"哈希将变更"预判已实测更正）；**验收 ③ ✅**（`doctor` 0 问题 + `reconcile` 链上持仓 100% 对齐 /
    链上 0 挂单）；**验收 ② ⏳ 待首个 peak ≥ 1.5% 的持仓**（判据 = 日志 `Upgrading exchange SL to breakeven`
    + `reconcile` 无孤儿单）。
    备注: 部署脚本不自动留底二进制 → 本次回滚点 = 从 `08569a3^` 重建后重部署（建议连同脚本 `.bak-<sha>` 一并立项）。

  - [x] `T-FIX-04` 面板出场类型映射与 Rust 写库值不一致（2026-09-23 发现）— **已修复并部署（同日 04:41 UTC）**
    owner: quant-team | status: done | 位置: `quant/dashboard/static/js/panel.js`（`EXIT_MAP`, L1000-1008）
    现象: Rust 引擎写 `breakeven` / `trailing_stop`；`EXIT_MAP` 仅含 Python 时代键名
    `breakeven_sl` / `trailing_sl` → 未命中回落 `--`（09-22 ARM `breakeven` 已现；云端 13 笔中 1 笔）。
    修复: 补 `breakeven: 'BE'` / `trailing_stop: 'TRL'`（CSS `.exit-BE`/`.exit-TRL` 原已存在，无需改样式）。
    部署: `deploy.py --no-restart-real`（仅重启 dashboard；实盘引擎启动时间保持 09-21 08:37 未动）；
    模板缓存击穿 `?v=20260918_live_equity_ws` → `?v=20260923_exit_map`。
    证据: 云端 `panel.js` MD5 `de845af6…` / 模板 `fe38098b…` 与本地逐位一致；面板 HTTP 401（服务活、认证在）。
    复验点: 面板上 ARM 那笔应显示 `BE` 徽标（数据侧 `exit_type='breakeven'` 已确认）。
  - [x] `health.py` 死代码清理（check_positions / check_order_execution / generate_daily_report，
    全仓无调用方且读已删表）—— 527 → 299 行；面板 `/api/health` 依赖的 4 项检查保留 (2026-09-20)
- **云上表审计（2026-09-21, 9064cbe）**: 四库 27 张表 × 代码"谁写谁读"交叉。发现并修两处
  "读死表"：① 面板参数卡读 `strategy_config`（Python 引擎退役后无人写，冻结于 09-12，
  且恒显示已退役的 MODE A）→ 改接 `presets` 权威预设；② `/api/order_execution` 读
  云端已删的 `orders` 表且无调用方 → 删端点。云端实测：参数卡返回现行值、死端点 404。
  本地清 6 张 0 行死表；`signal_context` / Rust 侧 `event_log` 写入路径待首个真实事件验证。
  **死表删除（两侧）**: `strategy_config`（写方 config_manager 仅退役引擎访问 ✓ 已备份后删）。
  **⚠️ 教训（同名跨库）**: `daily_reports` 在 universe.db 与 trading 侧同名 —— 前者是
  **活表**（周二轮换 run_daily→report.py 写入），按"表名聚合"的代码映射会误判为死表；
  曾误删，已从备份恢复 8 行并本地重建。**今后判定表生死必须同时看库名**。
- **两侧脚本清理（2026-09-21 凌晨）**: 本地删 9 个（6 个零引用 + 3 个已退役: heartbeat_real /
  _server_freshness_gate / _server_rotation_guard），云端删 13 个非清单陈旧副本 + 垃圾
  （0 字节桩、退役引擎旧备、/tmp 残留、__pycache__）；deploy 清单同步收口（dry-run 80 文件无 MISSING）；
  云端脚本终态 = 清单 11 件；官方体检 **14/14 PASS**，引擎全程零重启。
- **Rust 选股链路状态（2026-09-20 扫描实测）**: 五阶段齐备且端到端跑通
  （`refresh` 872 行 → `features` → `evaluate` → `score` → `rotate` 状态机+单事务写池，含 `XYZ-SMSN`→`SAMSUNG` 命名转换）。
  本地临时副本实测：104 标的特征 / 312 条窗口 / 104 评分；状态机 2 项转移后收敛，写池 5 标的（基础名，weight 0.2）。
  **与 Python `select_pool` 在同一数据上选出完全相同的 5 只**（`bc5e542` 8 处默认值对齐生效）；
  正式对账 `compare_rolling_rust_py.py` 100% PASS；真库扫描全程零触碰。
  切换门槛（原 PLAN-001 §5.4）: 全量标的 + **连续 2 期**目标池 100% 一致 —— **已完成单期，待 2026-09-29 轮换复核**。
  生产选股仍由 Python `run_daily` 承担（DEC-20260919-03，有意决策；Rust 侧为孪生备胎）。
- **Rust 全链路交接审计（2026-09-21 凌晨，本地+云端只读实证）**: 逐段核验"谁写谁读/命名/时序"
  并落章 `SYSTEM_MANUAL §四`（新章：契约表 + 命名换算 + 已知接缝）。本轮发现与处置：
  - **deploy.py cron 与决策相悖（已修）**: `CRON_EVAL_ONLY` 仍为 `xnlh-ops rotate`，且 --full 只剔除
    `run_daily --eval-only` —— 下次 --full 会把云端 crontab 静默改回 Rust rotate（违反 DEC-20260919-03，
    排名制池写入与 Python 门槛制交叉），并让重建环境丢失 signals/preflight 等行。现改为 `CRON_MANAGED`
    9 行全量 + 通配剔除，与云端 crontab **逐字实测一致**（doctor/fills/report/signals/preflight×2 补录）。
  - **引擎池热切换补留痕 + 补测**: 池加载失败（池空）原静默保留旧池 → 新增 `[Engine] Pool reload failed`
    日志；`pool.rs` 新增跨连接可见性测试（桥接提交 → 引擎长连接下周期读到新池 + 空池 fail-closed）。
    cargo 全工作区 110 测试通过。
  - **周二 12:15 双刷新 — 已错峰 (2026-09-22)**: 每日 breadth cron 与周二 run_daily 曾同分钟、双方全宇宙刷新
    alpha_os.db（首次也是最后一次相遇 09-22）。写幂等、双失败均非致命（引擎信号吃内存 K 线，alpha 写失败仅记录滞后），
    但属计划内浪费。**用户裁定：挪到韩股收盘后（06:00）的大窗口里，07:15 UTC 落地** —— 已改 `deploy.py CRON_BREADTH_DAILY`
    + 云端 crontab（备份 `backup/crontab.bak-20260922`），当日补跑一次判定（B_now 77% / OFF 放行 / 已落库）。
  - **池热切换首次实战 = 2026-09-29**（09-22 因 14D 节流不回写池）: 检查项已入 `SYSTEM_MANUAL §4.4` ——
    引擎日志 `Dynamic pool rotation detected` + FeedSync 标的随之切换。
  - **文档/死代码更正**: `pool_bridge.py` 与 `run_daily.py` 的"引擎重启装载制 / 安全时段重启"表述、
    已无读方的 `kv.last_bridge_ok` 握手写入，全部清除（现行为 = 整点热切换，无需重启）。
- **遗留决策项（需用户裁决，承接自 HND-001 §四）**:
  - [ ] `trend` 判据是否纳入低样本豁免（当前 SAMSUNG 被 trend 拦下，周二轮换可能被淘汰）
  - [ ] 30D 评估窗口是否剔除周末（当前按自然日滚动，样本持续萎缩）
  - [x] breadth 每日 cron 错峰 12:15→**07:15**（解除与周二 run_daily 的同分钟双刷，2026-09-22 落地，见 `SYSTEM_MANUAL §4.4`）
  - [x] ~~KORU 时钟归属~~ → **用户裁定（2026-09-21）：非问题** —— 韩股这组标的实际跟随美股节奏，
    **两个时段窗口开仓都没问题**。维持生产 KR 分类（入场窗 01–03 UTC / EOD 06:00 UTC），不改口径、不做回测评估。
  - [x] ~~失败路径审计（错误分支逐条三问表: 会发生什么/fail-closed?/告警?）~~ → **用户决定不做**（2026-09-21）：
    判断依据 = 真实开单+链上核验已证主链路；错误分支残余属**知情接受**（同类暗坑如 09-21 `tpsl` 恒假只能靠代码审视发现，
    当日审计已覆盖主要面并工具化）。**关闭，不再重复提议。**
  - [x] ~~**待部署（时机已指定：等 SAMSUNG/KORU 两笔持仓全部平仓后）**: `dfbeecb` 电报推送人话化~~
    **已部署（第三批，2026-09-21 06:57 UTC）**: `dfbeecb`（电报人话化 + HTML 降级重发 + preflight 全绿压缩）
    + `ca6feb1`（C-09 参数哈希 fail-closed 启动断言 + 契约审计接入 code_check 第 11 门）——
    `xnlh-real` sha256 `1cd61c93…` / `xnlh-ops` `881d27d6…`；验收见 STATUS 第三批（启动 C-09 哈希行
    一致无 FATAL、doctor 0 问题、reconcile 链上一致、preflight 8/8、code_check 11/11 PASS）。
    旧版 `2e8eafd6…` 留底 `/opt/xnlh/bin/`。

---

## 2026-09-19 轮次闭环与当前待办（失效模式审计 · 系统自愈体系 · 云端清理）

- **审计方法**: 不按功能清单排查，按**失效模式**逐项读代码验证 —— 每个"什么情况会让钱消失"都必须有结论与代码依据。
- **P0 缺陷修复（全部 `[DONE]`，已部署）**:
  - **孤儿止损单根治**: 根因 = `evaluate_exits_and_risk` 同一轮复用 `positions` 轮初快照，平仓成交后 `ensure_exchange_sls` 仍用旧快照补挂 → 仓位没了单还在（用户曾手动撤）。三道防线：`closed_this_cycle` 不补挂 / `cancel_stale_sl_orders` 挂前按交易所实况清残留 / 反向清扫 2 轮确认。
  - **止损跳空失效**: 交易所 SL 的 `limit_px` 是滑点上限而非委托价，`price: None` 兜底成零缓冲 → 跳空被 IOC 杀单。补 `SL_SLIPPAGE_RATE=0.02`（对齐 Python `broker.py:689` T-23 补丁），抽纯函数 `sl_limit_px` 加回归断言。
  - **面板死表**: 面板读 4 张 Rust 不写的表（`shadow_positions` / `active_stop_orders` / `decision_log` / `intents`）→ 持仓/止损价/决策全空。改读引擎真源（`position_snapshots` / `sl_px_{sym}` / `signals`）。
  - **部署脚本失真**: 持仓校验读同一张死表 → 恒报 0 持仓、安全门永不触发；且 `get_ssh_cmd` 未传 ProxyCommand → **该脚本过去每次部署都连不上**。
  - **429 限流事故（本次引入）**: `get_positions` 从 2 个 DEX 改动态解析 10 个后，主循环 1s × 11 = 660 次/分钟。两层节流 `FULL_DEX_SCAN_SECS=30` + `POSITION_CACHE_SECS=3`，并加 `positions_degraded` **fail-closed**（持仓视图不完整时拒绝开仓）。
  - **幽灵持仓根治（空仓快照）**: 原逻辑 `if !snapshots.is_empty()` 才写 `position_snapshots`，空仓时干脆不写 → `MAX(ts)` 停在有仓的最后一批 → 消费者读到已平仓的持仓（幽灵持仓）。此前只能在消费者侧加 5 分钟时效窗口兜底 —— 治标，平仓后要等 5 分钟才显示空仓。改为：**空仓时写 `symbol=__FLAT__ size=0` 的快照**（随 `record_equity` 30 秒节流），并在**平仓成功瞬间补一条**不等节流；同时新增 `idx_ps_ts` 索引（原表无索引，持续写入会让 `MAX(ts)` 全表扫描）。实测 `MAX(ts)` 与当前时间差由 **14 小时 → 7 秒**，平仓后 1 秒内面板/日报反映空仓。5 分钟时效窗口保留，语义退化为纯粹的引擎停摆检测。**并让它名副其实**: `doctor` 第 5 项新增**持仓快照新鲜度**检查（阈值 3 分钟，因引擎 30 秒写一次）—— 引擎停摆时 **3 分钟内告警**，比原先只看 `equity`（10 分钟）敏感 3 倍。
  - **休市门禁缺失（收尾时发现）**: Python 有 Holiday Guard（`engine.py:1094`，2026-09-04 上线），Rust 移植时**漏了**。而 Rust 现有的 `is_eod` 只看**一天内的小时**（`SessionType::Us => hour >= 20 || hour < 13`），管不到"今天是不是交易日" —— **周六 14:00 UTC 落在 13–20 点窗内，`is_eod` 返回 false 直接放行开仓**。休市期代币化永续盘口极薄，假信号多、滑点极大，且要等下个交易日才能处理。修复：新增 `market_calendar.rs`（周末 + 2026 US/KR 法定假日表，对齐 `quant/config/market_calendar.py`），复用 `signal_builder::classify_session` 分类市场，Crypto 豁免 24/7；语义对齐 Python —— **只拦全新开仓，存量持仓的止损止盈照常运行**。5 个单测覆盖（周末/加密/双市场假日隔离/正常交易日）。
  - **★ 轮换机制名存实亡（收尾扫描时发现，本轮最严重）**: 引擎读池的唯一来源是 `pool_symbols`（`ledger.rs:92` `SELECT symbol FROM pool_symbols`），但 **Rust `rotate` 从不写它** —— 只更新 `universe.symbols` 状态与 `kv.last_rotation_date`。`PoolSymbolRecord` 只有 `load_active_symbols`（读）无写入方法；Python `pool_bridge.py:138 sync_pool` 是唯一写入实现，却**无任何生产调用者**（`updated_at` 停在 2026-09-15，Python 最后一次写的）。**后果**: 09-29 轮换时日志显示"轮换完成"、状态与日期都更新，**但生产池一个标的不换** —— 选出的新标的不交易，该淘汰的继续交易。这正是 `T-78` 标记 `[PARTIAL]`/"未进生产链路"的真实含义：09-18 只切了**调度**（cron 命令改成 Rust），没完成**数据链路对接**（写池）。**修复**: 新增 `sync_pool_symbols()` —— 单事务 DELETE + 重插 + 行数校验（对齐 Python "整体重写"语义：旧实现逐标的 commit 后才淘汰，中途崩溃残留新旧并集 → 已淘汰标的带旧权重复活交易）；空池 fail-closed；**命名转换用 `base_asset`**（`universe` 侧是 `XYZ-SMSN`，池侧是 `SAMSUNG`，不只是去前缀还有别名映射）。4 个单测覆盖（格式转换/权重/重写无残留/空池拒绝）。
  - **★ 选股数据管线缺失（扫 `universe/` 时发现，与上条同源但更深）**: Rust `rotate` 的三层打分**全部读表** —— 第一层读 `asset_scores.expectancy_30d`/`pf_30d`、第二层读 `rolling_eval.expectancy`/`pf`、第三层读 `context_features.atr_pct`，而这三张表**全由 Python 写**（`rolling_engine` / `context_features`），Rust 一张都不写。当时三表均停在 **2026-09-15**（Python 最后一次运行日）→ **即使写池已修，09-29 轮换也会"用旧数据算出旧结果"，池子不会变**。**根因**: Rust 只移植了**决策层**（三层打分 + 14D 状态机 + 写池），**数据层**（信号表现评估 + ATR 特征）从未移植 —— 这正是 `T-78` 标 `[PARTIAL]` 的真实范围。
  - **定案（用户决策）— 融合**: **Python 算指标，Rust 做决策与落池**。① `run_daily` 新增 `--data-only`（跑完 step1~step35 即退出，**不碰生产池**）；② crontab 调整为 **12:15 Python 数据管线 → 12:30 Rust rotate**（原先 rotate 在 12:00，会在数据之前跑）；③ 边界清晰：Python 只写选股数据表，池子写入权在 Rust。
  - **★ 定案修订（同日，用户决策）— 选股完全交给 Python**: 深入比对后发现 Rust 与 Python 的**选池标准根本不等价**：Rust 是**纯排名制**（`eligible` 只过滤 DECAY/QUARANTINE，然后 `take(5)`，降级也只看"是否跌出 Top5"）；Python 是**绝对门槛制**（`GATES`: SHADOW 需 `final_score ≥ 50` 连续 2 次、PRODUCTION 需 `≥ 65` 连续 3 次、`< 45` 连续 2 次且 30D+60D 双恶化则降 DECAY）。**后果**: 负期望标的（KORU `EXP30D=-1.00%`/`final=12.9`、SAMSUNG `-0.10%`/`19.7`）只要 L_score 相对靠前就**永远赖在池里**，持续贡献负收益。**为何不直接对齐**: `confidence` 因"交易数不足"打 0.6 折 → `final_score = Q × 0.6`，全宇宙最高仅 49.8，**够不着 65 的晋升门槛** → 严格对齐会让池子萎缩到空，而空池触发引擎 fail-closed 拒启。**裁决**: **选股整条链路（数据管线 + 状态机 + 写池）全部由 Python `run_daily` 承担**，crontab 恢复完整调用（去掉 `--data-only`），**Rust `rotate` 从 cron 撤下**（二进制保留备用）。Rust 侧本轮补的 `sync_pool_symbols` / `--data-only` 保留但不再使用。
  - **端到端验证（2026-09-19 实跑）**: `--data-only` 2 分 6 秒完成，三表刷新至 09-19（`asset_scores` 2100 / `rolling_eval` 7524 / `context_features` 2059 行）→ `rotate --force` 真实轮换成功：`XYZ-ORCL PRODUCTION→SHADOW`、`XYZ-ARM Shadow→PRODUCTION (L_score=78.0)`、收敛一致、**单事务写入池** `ARM/KORU/NBIS/SAMSUNG/SNDK`（命名转换 `XYZ-ARM`→`ARM`、`XYZ-SMSN`→`SAMSUNG` 全部正确）。副作用：`last_rotation_date` 因强制轮换重置为 09-19，下次轮换 **10-03**。
- **Python 蓝本对照后的填充（#7/#8/#9/#10/#12）**:
  - **#7 键名注册表**（借鉴 `trading/state.py`）: 30 处裸字符串键 → 0；新增 `clear_position_keys` / `clear_sl_keys`，平仓/撤单不再逐条手写 delete。
  - **#8 事件日志**: **Rust 引擎此前从未写过 `event_log`**（表里 5491 行全是 Python 遗留）。新增 5 个节点，重点 `external_close_unbooked` —— 对账未记账时留痕（今日排查那笔 SNDK 即因该空白）。
  - **#9 每日报告**: `xnlh-ops report` + crontab 21:00 UTC 推送。
  - **#10 信号决策快照**: 新表 `signal_context`，冻结 bar/mid/equity/门禁/池子；与 `event_log` 互补（一个记发生了什么，一个记为何这样决定）。
  - **#12 杠杆**: cross 失败视为预期回退 isolated，两者皆败才 Warning —— 8 条噪音 → 0。
- **云端清理**: 数据库表 **19 → 10**（删前全量备份）；systemd 服务 **4 → 3**；归档 `binance_tradifi.db`(242M) + `hf_l2`(152K)；删空目录 `logs/` `reports/`；采集器 unit 入库（此前只活在服务器，重建会丢）；面板服务灯 `OPT` → `MKT`（原名看不出是采集器）。
- **★ 反复踩到的坑（今日 3 次，现已根治）**: **任何读 `position_snapshots` 的消费者必须自带时效窗口** —— 引擎空仓时不写快照，`MAX(ts)` 停在有仓的最后一批 → 幽灵持仓。曾见于面板 `engine_positions()`、部署脚本 `[3/5]`、日报 `run_report` 三处。
  - **根治方案**: 引擎侧空仓也写 `__FLAT__ size=0` 快照 + 平仓瞬间补写（详见上方 P0 项），消费者不再依赖时效窗口判断"有没有仓"。**新加读取方时仍需保留时效窗口** —— 它的语义是"引擎是否还在写"，不是"持仓是否为零"。
- **当前待办（按优先级排列，均非阻塞项）**:
  - `[VERIFY]` **止损滑点缓冲 + 挂前清残留**: 两条路径需**下次开仓**才走真实交易所往返（空仓时 `arm_exchange_sl` 不执行）。**本轮唯一未验证项** —— 验证方式：`xnlh-ops doctor` 显示 `[OK] xxx 交易所有 SL 挂单`。
  - `[DONE]` **#14 采集器 `--levels 5→20`**: 已于 `c454857` 落地（采集档位 5→20 补深档盲区，云端已切换实证；
    聚合口径「保 Top5」= 求和只取前 5 档 → `bid/ask_depth_usd` 数值口径不变，原阻塞解除；
    `ce7a386` 对齐 hf-collector 副本 20 档）。原 `[BLOCKED-USER]` 等确认状态至此作废。
  - `[WAIT-SAMPLE]` **#11 回测 vs 实盘漂移监控**: `trades` 表样本不足（6 笔），比不出统计意义。跑满一两周样本后再做。
  - `[RESEARCH]` **#5 HFT 实证 / #6 20 档 dry-run**: 采集器改造的后续研究项，用户已暂停该方向。
  - `[DEFER]` **#15 多 DEX 收进 client 层 / #16 持仓状态机化 / #17 数据契约测试**: 大结构改动，等实盘验证充分（≥1 轮完整开平仓）后再动 —— 现在动等于在没验证过的地基上加重量。
  - `[NO-PLAN]` **#13 补 `fetch_order_by_client_id` / `update_order`**: 当前无使用场景（挂单核实已由 `doctor` 通过 `get_open_orders` 覆盖），不建议做。

- **架构债（长期跟踪，对应上方 `[DEFER]` 三项）**:
  - **#16 状态无单一真相源**: 同一"持仓"分散在四处 —— 交易所实况 / `shadow_state` 的 KV 键（`entry_time_*` `sl_cloid_*`）/ `position_snapshots` 表 / 引擎内存 `cached_positions`，靠 `reconcile` 对齐，对不上就出事（**本轮孤儿止损单、引擎对持仓失明皆根于此**）。改法：定义显式持仓生命周期状态机，单一真相源，其余为派生视图。
  - **#15 多 DEX 是横切关注点**: 每个碰交易所的函数各自处理 dex —— 审计发现 `get_positions` 处理了、`get_equity` 未处理（靠 spot 兜底）、`get_open_orders` 原本也没有。**加一个 DEX 须逐个函数检查**，这是最容易漏的结构（**本轮多数 P0 的根源**）。改法：在 `hl-client` 内部统一 dex 遍历/聚合，上层 API 不再感知 dex。
  - **#17 数据契约靠口头约定**: 引擎写什么表、面板读什么表无测试保证 —— 曾出现面板读 4 张 Rust 不写的表（持仓/止损价/决策全空）、部署脚本读同一张死表（安全门永不触发）。改法：加断言"面板 SQL 引用的表 ⊆ 引擎写入的表"。
  - **根因层 — Python 蓝本移植不完整**: Rust 是照 Python **最终形态**重写，只搬功能、未搬踩坑后的补丁。本轮共补 **5 个**同类缺失：保本三段式 / asset ID `110000` 偏移 / DEX 列表 / 止损滑点缓冲 / **休市门禁 Holiday Guard**。**纪律：改 Rust 交易逻辑前，先查 Python 蓝本的对应实现，它可能已经打过补丁。** 判断方法：`grep` Python 侧相关关键词，若 Python 有而 Rust 无，即为缺失候选。
  - **成熟度差**: Python 侧 361 次提交 / 起于 2026-07-17；Rust 侧 41 次提交 / 起于 2026-09-02。多 DEX 支持 Python 09-07 就有，Rust 09-17 才加（晚 10 天），而多 DEX 恰是几乎所有 P0 的根源。

---

## 2026-09-18 轮次闭环（纯 Rust 生产架构全面收敛与归档治理 PLAN-RUST-CONV-001）

- **本轮全量闭环 (全部 `[DONE]`)**:
  - **Phase 1 (P0)**: Rust 运维工具链（`xnlh-ops`）收敛 — 固化 `breadth`（8项口径对齐）、`refresh`（HL API 增量并发拉新）、`heartbeat`（三级监控池解析与双信号死开关）、`reconcile`（链上持仓与挂单逐笔平仓对账），双端同源门禁 `verify_ops_parity.py` 100% 吻合。
  - **Phase 2 (P0)**: Rust 选股引擎（`universe-engine`）与轮换工具（`xnlh-ops rotate`）落地 — 纯 Rust 同源实现 AssetScore v2（三层打分体系）与七态慢速轮换状态机，云端周二 12:00 UTC 轮换调度全量切换为纯 Rust 命令。
  - **Phase 3 (P0)**: 纯 Rust 生产单引擎架构确立 — 修复 SL-Guard 档位漂移换防（E03）、触发单外部成交对账平仓与 5 分钟 WS 观测兜底；云端实盘引擎由单一二进制 `/opt/xnlh/bin/xnlh-real` 托管运行（常驻内存仅 10.4MB，CPU 0.1%），全面拔除线上 Python 实盘服务与旧依赖。
  - **Phase 4 (P1)**: 垃圾清理与历史代码/报告归档 — 划定 Python 投研/只读/门禁豁免层；旧实盘入口与 12 份历史交接/审计报告统一移入 `archive/` 归档；云端释放历史冗余备份 500MB，全系统体检 **14/14 PASS**。
- **生产现态 (2026-09-18 01:50 UTC 实测)**: 池 5 标的满员各 20%（`KORU, NBIS, ORCL, SAMSUNG, SNDK`）、`last_rotation_date=2026-09-15`（下次 **2026-09-29**）、Breadth Gate **ON**（B=31.88%，拦截新开仓，存量极速风控守护中）、`xnlh-real` / `xnlh-dashboard` / `xnlh-market-collector` 全部 active (running)、体检 **14/14 PASS**。
- **质量门禁**: `code_check` **10/10 PASS** ｜ `cargo test --workspace` **64 项测试全部 PASS** ｜ 两端 83 关键文件 MD5 强一致。

---

## 2026-09-16 轮次闭环与当前待办（Rust 执行治理收尾与云端割接就绪）

- **本轮闭环 (T-70~T-74、T-55、T-42、T-45、T-46、T-64、T-18、T-19，全部 `[DONE]`)**:
  - **T-74 (P0)**: 实盘引擎事件驱动分频双轨升级与行情自动保鲜落库（彻底废除 45s 死等轮询，拆分为 2 秒高频出场风控轨 + UTC 整点精准唤醒入场轨；修复 HIP-2 创新区 `xyz:` 符号映射，每次整点无论大盘门禁开闭均自动并发拉取 5 标的 1H K 线落库 `alpha_os.db`，数据断流与面板滞后问题彻底根除）；
  - **T-73 (P0)**: 阿里云端服务无缝割接与纯 Rust 单一 ELF 二进制热替换（内存 130MB → 5.0MB，一键回滚通道校验就绪）；
  - **T-70 (P2)**: 时段指纹数据源收敛与退役库清剿；
  - **T-71 (P1)**: 面包度门禁日频化升级与拉新闭环；
  - **T-72 (P0)**: Rust 实盘交易引擎 `xnlh-real` 强类型契约化落地与单一 ELF 编译交付；
  - **T-55 (P2)**: 执行层极端异常分支治理（E01 日志异常隔离防阻断、E02 部分成交残仓保留、E03 替换止损先挂后撤防裸奔、E04 `pending_fill` 标记防泄漏）；
  - **T-42 (P3)**: 非 KR/US 标的时区会话扩展（EU/JP/Crypto 会话时区与 EOD 判定）；
  - **T-45 (P3)**: 历史名义持仓敞口快照表 `position_snapshots` 建立与实时 `exposure_pct` 持久化；
  - **T-46 (P3)**: `event_log` 定期归档与瘦身策略（启动时自动迁移 >30 天记录至 `event_log_archive`）；
  - **T-64 (P3)**: 进程冷启动与请求 429 限流流控治理（指数退避与随机抖动重试）；
  - **T-18 (P2)**: ER(24) 效率比只读特征离线关联与胜率/盈亏分布报告；
  - **T-19 (P2)**: 策略适配选股评估插件化解耦（`RollingSummary` 注入 `strategy_id`、CLI 扩展 `--strategy`）。
- **生产现态 (2026-09-16 17:37 UTC 实测)**: 池 5 标的满员各 20%（`KORU, NBIS, ORCL, SAMSUNG, SNDK`）、`last_rotation_date=2026-09-15`（下次 **2026-09-29**）、Breadth Gate **ON**（B=32%，拦新开仓，持仓止盈止损照常）、生产实盘已由纯 Rust 单一 ELF 二进制（`xnlh-real`）接管运行（常驻内存 5.0MB，降幅 >95%）、分频双轨 2s 风控 + 整点落库在位、`xnlh-real`/`xnlh-dashboard` active、体检 **13/13 PASS**。
- **本地质量门禁**: `code_check` **9/9 PASS** ｜ `cargo test` **34 passed 全绿** ｜ `compare_rust_py` **0 discrepancies** ｜ 组合回测 3 场景 **100% 同源 PASS**。
- **当前待办 (按优先级)**:
  - **T-74 (P3 储备)**: 欧股/日股动态入池前置（EU/JP 信号入场窗口扩展：当宇宙实际扩充欧/日股标的时，同步在 Python 与 Rust 信号层扩展对应时段入场窗口，目前池子无 EU/JP 标的）。

---

## 2026-09-15 轮次闭环归档（Mode A 退役连锁收口 + 池收敛修复 + 分库补执行）

- **历史闭环 (T-57~T-62，全部 `[DONE]`，提交 `2cda3e2`~`3bfc347`)**:
  - **T-58 (P0)** Mode A 插针退役连锁收口 — Rust 孪生同步 `enable_sweep`（`compare_rust_py` **1103 处逐笔分叉 → 0**）、`RUST_PARITY` 升格为第 9 道门禁、参数指纹补 `_sw` 槽位、`param_audit` 26→28 项、`data_refresh` 白名单修复；
  - **T-59 (P1)** 生产池收敛死锁修复 — 目标池由 `select_pool(Top N 直取)` 改为 `compute_asset_scores(50)` 剔除 `QUARANTINE/DECAY` 后取前 N；10:08 UTC 生产实证通过（`last_rotation_date` **09-08 → 09-15**，池恢复 5 标的满员）；
  - **T-60 (P1)** 云端数据库分库补执行 — `split_databases.py` 支持 `XNLH_DATA_DIR`（原云端静默建空库、真库未动），`alpha_os.db` **446.3MB → 78.6MB**、**227 → 108 纯 HL 标的**；
  - **T-61 (P3)** 面板口径治理 — "选股库"拆双计数（HIP-2 股票 / 全市场双口径）；
  - **T-62 (P1)** 面包度门禁断崖盲区修复 — 触发基准由 `shift(7)` 改 `rolling(7).max()`，详见 **DEC-20260915-01**；
  - **性能仪式清理** `07a2227`: `feed_watch` 500 不再盲目重试 3 次、`deploy` MD5 校验批量化（消除两处 ~10min / ~2min 空转）；
  - **T-25 (P1) 跨 DEX equity 口径实测闭环** — 9 个 DEX `accountValue` 全为 0 → 现货 USDC 兜底即官方口径，`get_balance()` 逐位等于链上现货 `789.496054`，持仓期 uPnL 联动由 09-14 的 **303 行**记录证实，**无需修码**；顺带澄清 `capital == equity` 系 `engine.py:1676` 复利口径设计（非缺陷）；
  - **T-57 (P2) 因子命名体系收敛** — `dual_mode` 全链符号更名 breakout 体系（函数 `build_breakout_opening_signal` / 常量 `BREAKOUT_V20` / 类 `BreakoutFactor` / 模块 `factors/breakout.py` + `scripts/shadow_breakout.py`，**42 文件**）；字符串 ID `dual_mode_1h` 按**数据契约保留不动**（三重身份：`FactorRegistry` 注册名 + `universe.db` 主键值 + `trades.alpha_name`，改名需迁移且会断裂历史评估）；**同时把所有"用户能看到的地方"切到显示名 `momentum_breakout`**（新增 `StrategyVersion.factor_display` 解耦：面板 API / HTML 兜底 / 面板 JS / PWA 描述 / 引擎启动日志 / 信号 reason / 参数指纹前缀 `dm1h_`→`mb1h_`），决策见 **DEC-20260915-03**；
  - **T-63 (P1) 双引擎数据层错配收口** — 修复**四层叠加错配**：① 对账脚本未注入选股快照（Rust 重放 Sep 7 币安遗留文件）② 两侧 K 线库不同（`alpha_os.db` vs `hyperliquid_1h.db`）③ **符号命名不匹配**（universe.db 用 `XYZ-SMSN`，K 线库用 `SAMSUNG`，需 `SymbolResolver.from_hl_symbol` 归一）④ Rust 满池要求（已按用户决策去除，对齐 Python「池里有几个做几个」）。**成果**: 周期数 **7=7**、总交易 **125=125**、逐期交易数与标的集合 100% 一致；
  - **T-65 (P1) 双引擎同源彻底闭环** — 建成**逐 bar 三层对账能力** `compare_equity_curves.py`（信号 / 止损价 / 权益曲线），Rust `backtest-cli` 新增 `--equity-out` 导出（原实现把 eq 丢弃为 `_eq`，逐 bar 层**从未被对账过**）；据此定位 **Rust 孪生缺失整个「三段式保本止损」**（`EngineConfig` 无 be 字段，全库 grep `breakeven` 零匹配）并逐行移植补齐；**且发现所有对账工具的参数是内联维护**（`pos_size=0.20` / `slippage=0.0001` / 漏传 `bar_hours`），导致两侧同时漂移而"假绿" — 已统一改为直接取权威预设。**闭环**: `compare_rolling_rust_py` **双步 100% PASS**（`+17.63% vs +17.63%` / MDD `−8.73% vs −8.73%` / Sharpe `2.911 vs 2.911`）、5 标的逐 bar 三序列**零偏差**、`compare_rust_py` 0 discrepancies。详见 **DEC-20260915-04**。
- **生产现态 (2026-09-15 11:35 UTC 实测)**: 池 5 标的满员各 20%、`last_rotation_date=2026-09-15`（下次 **2026-09-29**）、Breadth Gate **ON**（拦新开仓，持仓止损止盈照常）、`xnlh-real`/`xnlh-dashboard` active、体检 **13/13 PASS**。
- **本地质量门禁**: `code_check` **9/9 PASS** ｜ `pytest` **241 passed / 3 skipped** ｜ `compare_rust_py` **0 discrepancies** ｜ 工作区干净（25 文件已分组提交）。
- **当前待办 (按优先级)**:
  - **T-55 (P2)**: 执行层极端异常分支治理 E01~E04（定档 **09-19~20** 周末 T-16 批）；
  - **T-16 (P2)**: 引擎状态层抽取（阶段一已交付）+ 撮合状态机 Rust 下沉（阶段二，同周末批）；
  - **T-46 (P3)**: `event_log` 归档策略（随引擎重构）；
  - **T-42 (P3)**: 非 KR/US 标的时区会话扩展（池扩展前处理）；
  - **T-18 / T-19 (P2)**: ER24 特征离线回填 / 选股评估插件化解耦（离线投研课题）。

---

## 本次整改验收与上线说明（2026-09-13，已部署上线）

- **上线状态**: 2026-09-13 18:38 UTC 通过 `deploy.py` 完成云端冷备（`/opt/xnlh_backup_20260913_183622.tar.gz`，375MB）与全量增量部署（commit `05e0dae`），`xnlh-real` 与 `xnlh-dashboard` 状态 active (running)，云端体检 12/13 PASS，外网公网直连面板 200 OK。
- **本轮闭环项**:
  - T-39 资金费真实入账与降级、T-40 对账平仓与幂等键保护、T-41 双路出场定因（区分 breakeven_sl 与 fixed_sl）；
  - T-43 order_manager 浮点容差、T-44 保本武装恢复动态最紧止损、T-45 废除假敞口（设为 None）；
  - T-47 杂项（注释/默认 TP 0.08/bar_watch 阻断）、T-48 user_fills 加权均价回查、T-49 HL 管道稳健性（剔除 forming bar/限流计数）；
  - T-50 报表头动态插值与 Rust CLI 入参强校验、T-51 KR 清单单一权威、T-52 计算式参数指纹覆盖 TP/BE、T-53 Rust 门禁解耦；
  - R02 逐笔对账门禁化（升格硬闸门）、R06 面板公网 Basic Auth 连通 + 报价来源与陈旧标识 + 币安 WS 隔离。
- **当前明确待办 (按执行阶段排序)**:
  - **阶段一（周一 09-14 首仓）**: **T-25（P1）** 跨 DEX 聚合持仓期 equity 口径实测复核；
  - **阶段二（周二 09-15 守卫）**: T-32 资产池非轮换周物理冻结守卫与 200h K线刷新核验；
  - **阶段三（周三~周五 09-16~18 盘中值守+离线）**: **T-54（P2）** Web 面板原风格增强与自适应治理（手机端全量轮询、策略卡片动态绑定配置、行情表 DOM 重绘优化，原画风不动）；
  - **阶段四（周末 09-19~20 大重构批次）**:
    - **T-55（P2）**: 执行层极端异常分支治理（E01 日志异常降级防阻断止损、E02 部分成交残仓保留、E03 替换止损防裸奔）；
    - **T-16 阶段一（P2）**: 引擎状态层抽取与上帝类瘦身（散落 SQL/落库收归 `state.py`，保持逐比特同源）；
    - **T-56（P3）**: 投研实验室统计与数据契约治理（R01~R07: factor_lab 截面 IC 样本数、时间戳 ms 丢失、五关硬编码阈值与持有期、容量模型初始回撤）；
    - **T-45 / T-46（P3 尾巴）**: 真实名义持仓敞口快照表、event_log 定期归档策略；
  - **后续阶段与离线课题**:
    - **T-16 阶段二（P2）**: 引擎彻底解耦与核心撮合状态机 Rust 下沉（定档后续架构批）；
    - **T-18 / T-19（P2）**: ER24 特征离线回填、选股评估接口解耦（离线投研课题）；
    - **T-42（P3）**: 非 KR/US 标的时区会话扩展（待池扩展）。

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
- **标的池与轮换**: 由 `quant/universe/` 驱动的 14 天全自动滚动轮换池，单一事实源存储于 `trading_log.db: pool_symbols` 表。当前池为 `KORU, NBIS, ORCL, SAMSUNG, SNDK`（09-15 轮换后：`XYZ-ARM` 转 SHADOW、`XYZ-MRVL` 转 DECAY，由 `KORU`/`ORCL` 补位；上次轮换 2026-09-15，下次轮换 2026-09-29 12:00 UTC）
- **选股管线原生化**: 彻底拔除币安 API 外部调用，全量收敛至 Hyperliquid 102 标的与 VIP0 费率（`FeedWatcher` + `candleSnapshot` API）
- **风控并发门禁**: **`max_positions=5`** (已完成热修与白盒测试，支持 5 标的满额并发)
- **市场大盘门禁**: `Breadth Gate` (周频大盘宽度判定，ON 拦截开仓，OFF 正常放行) 与 `Holiday Guard` 自动值守
- **告警与监控**: 实时作战面板 `:5002` + Telegram Bot (`@XNLH_bot`) 开平仓与异常全自动推送

### 2. 核心工序与排期
- **T-01 ~ T-12, T-21**: Hyperliquid 生产割接、统一账户适配与选股原生化已全量闭环 `[DONE]`。
- **T-16 / T-18 / T-19**: 割接后架构治理与投研课题（ER24 只读回填、Universe 选股接口解耦、引擎持久化解耦）。
- **T-22 ~ T-31**: 2026-09-12 两轮 HL 白盒审计（ZCode）产出的修复批次。第一轮执行链 6 项 (T-22~T-27, 详见 REP-009)；第二轮 HL 基建/引擎数学/选股管线迁移残留 3 方向 (T-28~T-31)。两轮 P1 均当日修复部署，P2 实证类转首仓观察，P3 记录备查，详见第七节。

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

### 🔨 下周执行排程定档 (2026-09-14 ~ 09-20，盘中静守 + 离线轻量 + 周末大重构)

- **排期原则**: 盘中代码严格冻结，只观测不修改生产撮合逻辑；T-39~T-53 已于 09-13 闭环上线；T-54/T-56 已提前闭环；当前任务目标收敛至 T-25、T-55 与 T-16 架构瘦身。
- **阶段一（周一 09-14）—— 首仓实弹盯防与口径核实**:
  1. 首仓生命周期全流程观测（开仓 IOC → 交易所 SL/TP 挂单 → +1.5% 保本替换 → 平仓出场无 estimated）；
  2. **T-25**: 实测验证 Portfolio Margin 下 `spotClearinghouseState` 是否已自动计入合约占用，核准跨 DEX 聚合口径。
- **阶段二（周二 09-15）—— 非轮换周守卫核验**:
  3. 核验 T-32 池冻结守卫（12:00 UTC 定时触发，静默维持当前 5 标的，绝不发生误轮换或池漂移）；
  4. 检查周频 200h K 线增量刷新（T-28）运行情况，确认无中段空洞。
- **阶段三（周三~周五 09-16~18）—— 盘中平稳值守 + 离线轻量任务**:
  5. **T-54**: Web 面板原风格增强（保留长安雪与毛玻璃；手机端全量轮询解冻；策略卡片动态绑定配置；消除行情表 DOM 重建抖动）；
  6. ~~**T-56 (准备)**~~: ✅ **已于 09-14 提前完成**（7 处修复 + `audit_probes.py` 11/11 全绿，详见 T-56 条目）。
- **阶段四（周末 09-19~20）—— 周末集中大重构批次（休市无仓大手术窗口）**:
  7. **周六（09-19）执行层防御与状态层瘦身**:
     - **T-55**: 执行层异常分支治理（E01 日志异常降级防阻断止损、E02 部分成交残仓保留、E03 替换止损防裸奔）；
     - **T-16 阶段一**: 引擎状态层抽取（散落 SQL/落库收归 `state.py`，上帝类瘦身，每次搬迁跑 `compare_trades.py` 验证逐比特同源）。
  8. **周日（09-20）投研契约、运维与全链验证**:
     - ~~**T-56**: 投研契约落地，`audit_probes.py` 11/11 全绿~~ → ✅ 09-14 已提前落地；
     - **T-46**: event_log 归档策略；
     - **全链收口**: pytest 全量 + code_check 7/7 + healthcheck 13/13 + deploy 云端验证，迎接 09-23 观察期评审点。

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
| **T-25** | **P1** | 执行链路修复 | `get_balance` 跨 DEX 聚合: 持仓期 equity 计入 xyz 仓位保证金占用与 uPnL (先实测 portfolio margin 多 DEX accountValue 语义防双计) | 首仓实测 | 2026-09-14 首仓后 | `[DONE]` (**2026-09-15 实测闭环**: 9 个 DEX `accountValue` 全为 0 → 现货 USDC 兜底即官方口径, `get_balance()` 逐位等于链上现货 789.496054; 09-14 持仓期 303 行 equity 随 uPnL 逐分钟联动; **无需修码**) |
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
| **T-39** | **P2** | 口径治理 | HL 资金费入账与降级: HLBroker 实现 `fetch_funding_rate_history` (游标分页+防双计), 引擎 `_calculate_funding_paid` 优先吃真实划扣结算额 (None 显式落账标记不可伪造) | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线, 待首仓实测) |
| **T-40** | **P3** | 防御加固 | `_execute_exit` 尾部包裹 + `is_trade_closed` 幂等键扩充 (双表核验), 杜绝尾部异常导致的外部对账重复记账 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-41** | **P3** | 口径治理 | 双路出场定因 (engine `_external_exit_type`): 结合本地 active_stop_orders OID 与 HL 订单 metadata (tpsl/triggerPx), 精确区分 breakeven_sl 与 fixed_sl | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-42** | **P3** | 前瞻备忘 | 会话分类默认 US 时段 (13-20 UTC EOD): 扩展支持 EU (07:00-16:00 UTC) 与 JP (00:00-06:00 UTC) 会话及 is_eod 判定 | 无 | 池扩展前 | `[DONE]` (2026-09-16 Rust `signal-builder` 增加 `Eu`/`Jp` 会话枚举，`xnlh-real` 对齐 `is_eod` 闭市强平，单测全绿) |
| **T-43** | **P3** | 执行精度 | order_manager 下单量 floor 相对容差 (加 `1e-9 * max(1.0, |quotient|)` 保护), 彻底消除 112.999... 丢档少下一档残仓 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-44** | **P3** | 防御加固 | T-24 保本武装 set_stop 失败恢复路径弃用 entry*(1-sl) 兜底, 改走 `_get_dynamic_sl_price` (动态最紧止损), 消除退回开仓价病灶 | T-24 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-45** | **P3** | 口径治理 | 真实名义持仓敞口快照表建立与暴露计算: `position_snapshots` 表每轮落地，实时统计总名义敞口与 `exposure_pct` | 无 | 随引擎重构 | `[DONE]` (2026-09-16 Rust `db.rs` 建立 `position_snapshots` 表，`engine.rs` 周期落地并计算真实 exposure_pct) |
| **T-46** | **P3** | 运维卫生 | event_log 无保留策略 (~50万行/年): 实现 >30 天自动迁移至 `event_log_archive` 表，保障运行轻量 | 无 | 随引擎重构 | `[DONE]` (2026-09-16 Rust `archive_event_log` 落地，引擎启动自动迁移归档) |
| **T-47** | **P3** | 杂项打包 | portfolio_manager 注释修正为 2% / exit_rules 签名默认 0.08 / bar_watch resolver 失败显式阻断 raise 拒绝静默空转 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-48** | **P2** | 执行正确性 | broker.fetch_order_by_client_id 终态回查已优先从 user_fills 取加权均价与实际量，若 fills 未抓到则以实时市价 get_price 兜底，彻底杜绝 IOC limitPx (mid×1.05) 缓冲价污染入场价与 SL/TP | 无 | 2026-09-14 开盘前 | `[DONE]` (09-13 落地并部署上线) |
| **T-49** | **P3** | 杂项打包 (hl) | rotation_driver 非生产标记 / signal_auditor 剔除 forming bar / feed_watch 严格校验与非200阻断 / client 注入 request_limiter 限流计数 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-50** | **P3** | 报数出处 | rolling_backtest 报表头改从预设动态插值 (杜绝改 TP 再次过期) / rust CLI 增加入参校验, 拒绝静默忽略 CLI 旗标 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-51** | **P3** | 杂项打包 (universe) | KR_STOCK_CODES 单一事实源收敛 / quality_scorer 补全 NEW/QUARANTINE 状态分布 / data_refresh 跨片中段空洞修复 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-52** | **P3** | 杂项打包 (backtest/config) | `build_param_hash` 计算式哈希覆盖 TP/BE/费率槽位 / market_calendar 剔除分叉种子表 / symbol_pool 未知资产显式 UNKNOWN 阻断 | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-53** | **P3** | 双引擎一致性 | Rust 面包度门禁静态快照隔离为测试夹具 (`#[cfg(test)]`), 生产与回测路径强制调用方传入运行时窗口 (支持 `--breadth-windows`) | 无 | 2026-09-13 | `[DONE]` (09-13 落地并部署上线) |
| **T-16** | **P2** | 架构治理 | 主引擎持久化状态层解耦 (`state.py`) 与 Rust 核心下沉: **阶段一已完成 (条件单状态抽入 state.py + 幂等核验); 阶段二定档 09-19~20 周末两日批, 推进撮合状态机向 Rust 下沉** | T-12 (上线后) | 09-19~20 周末 | `[DONE]` (阶段一已交付) |
| **T-54** | **P2** | UI/前端治理 | Web 面板原风格增强与自适应治理: 保留长安雪视频/粒子/毛玻璃不变; ①手机端轮询解冻(全区域实时刷); ②策略卡片动态绑定配置(替换硬编码15%等); ③消除行情表 DOM 频繁重绘; 补齐会话胶囊与易读别名 | 无 | 已完成并上线 | `[DONE]` |
| **T-55** | **P2** | 执行链路加固 | 执行层极端异常分支治理 (E01/E02/E03/E04): ①`_finalize_filled_entry` 日志异常降级保护防阻断止损; ②部分成交残仓管理与避免误清保护单; ③`submit_stop_loss` 撤旧挂新中间态裸奔保护; ④`pending_fill` 标记 canceled 分支不清除 → 符号永久去重锁 | 无 | 09-19~20 周末批 | `[DONE]` (2026-09-16 Rust `xnlh-real` E01 异常隔离、E02 残仓保留、E03 棘轮止损防裸奔、E04 pending_fill 生命周期释放落地与单测覆盖) |
| **T-56** | **P3** | 研发沙盒治理 | 投研实验室统计与数据契约治理 (R01~R10): ①`factor_lab` 截面 IC 时序样本维度纠正与负 spread 拦截; ②毫秒时间戳 `unit='ms'` 补齐; ③五关框架方向阈值与持有期解耦; ④共享容量模型行序中性化与初始 MDD 修复; ⑤**数据加载器标的池过滤缺失** (R08, 混入加密/meme 永续, 伪造出两个假结论); ⑥**alpha_os 改生产股票池白名单** (R09); ⑦**cap 取极值系统性偏向多头** (R10, `rank(pct=True)` 最小值 1/N≠0) | 无 | 2026-09-14 | `[DONE]` (09-14 离线修复完成, `quant/research/audit_probes.py` **14/14 全绿**, pytest 241 passed, code_check 8/8) |
| **T-57** | **P2** | 策略与因子治理 | 因子命名与体系收敛: Mode A 停用后，将 `dual_mode` / `DUAL_MODE_V20` / `build_dual_mode_opening_signal` 等历史双模态命名收敛为纯突破体系 | 无 | 2026-09-15 | `[DONE]` (**2026-09-15 落地**: 42 文件 / 92 处函数名 / 91 处大写常量 / 2 个模块文件重命名 → `build_breakout_opening_signal` / `BREAKOUT_V20` / `BreakoutFactor` / `factors/breakout.py` + `scripts/shadow_breakout.py`; **`dual_mode_1h` 字符串按数据契约保留不动**（三重身份: `FactorRegistry` 注册名 + `universe.db` 主键值 + `trades.alpha_name`，改名需数据迁移且断裂历史评估）; 验证: code_check **9/9** + pytest 241 + `compare_rust_py` **0 discrepancies** + Rust 全量重编译) |
| **T-58** | **P0** | 策略口径与同源治理 | **Mode A 插针退役的连锁收口**（关键事实：退役前 `is_bull_sweep` 为**无条件计算**，即 Mode A 一直在跑，文档"已停用"与代码不符）: ①Rust `signal-builder` 补 `enable_sweep` 与 Python 逐字同构（修复前 `compare_rust_py` **1103 处逐笔分叉**、`compare_rolling` Python=7/Rust=6）；②`compare_rust_py` 升格为第 9 道门禁 `RUST_PARITY`（封堵"8/8 全绿下同源破裂潜伏"盲区）；③`presets.BREAKOUT_V20_SIGNAL` 增 `enable_sweep` 槽位 + 指纹加 `_sw` 标记（含 Mode A 的旧账本与纯 B 新账本不再共用同一指纹）；④`param_audit` 扩至 28 项（`ENGINE_INJECT_ALPHA_SWEEP` + `PARITY_SIGNAL_SWEEP` 锁死开关）；⑤`data_refresh.refresh_alpha_os` 白名单过滤修复（兜底条件收窄防"过滤后为空→全宇宙批量拉取"放大，改走 `SymbolResolver` 正向映射解跨所别名 `SAMSUNG→XYZ-SMSN` 漏刷） | 无 | 2026-09-15 | `[DONE]` (本地 `code_check` **9/9** + 241 tests 全绿 + RUST_PARITY 0 discrepancies；**已于 09-15 部署上线，云端体检 13/13 PASS**) |
| **T-59** | **P1** | 选股管线治理 | **生产池收敛死锁修复**: `registry._check_rotation` 与 `run_daily.step4_rotate` 的目标池由 `select_pool(Top N 直取)` 改为 `compute_asset_scores(pool_size=50)` 后剔除 `QUARANTINE/DECAY` 再取前 N —— 修"目标池含隔离标的 → 隔离铁律拒绝晋升 → 目标池 ≠ 可达 PRODUCTION 集合 → 收敛检查恒假 → 不盖章 + 池缺员"死锁（2026-09-15 云端实证：`XYZ-ARM` 被降 SHADOW、`XYZ-MRVL` 转 DECAY，池由 5 缺员为 4，`last_rotation_date` 卡在 09-08） | 无 | 2026-09-15 | `[DONE]` (本地验证零副作用；**同日 10:08 UTC 生产实证通过**：`--force-rotate` 下 target 剔除 `DECAY` 的 MRVL 后由 ORCL 补位至 5 标的，`last_rotation_date` 由 09-08 更新为 **09-15**（收敛检查首次成功），引擎重启装载 5 标的池，体检 13/13 PASS) |
| **T-60** | **P1** | 数据治理 | **云端数据库分库补执行 + 脚本路径缺陷修复**（09-14 分库只在本地跑，云端遗漏）: ①`split_databases.py` 数据目录改支持 `XNLH_DATA_DIR` 回退 — 原本地布局硬编码在云端落到不存在的 `/opt/xnlh/quant/data`，sqlite3 **静默建空库**致脚本"跑成功"而真库无损；②新增 `--check` 只读自检 + 目标库 fail-closed 守卫；③云端停机执行（空仓窗口，先备份 446.3MB）：`alpha_os.db` **446.3MB → 78.6MB**、**227 → 108 个纯 HL 标的**、现役表仅 `ohlcv_1h`，币安历史全量迁入 `binance_tradifi.db`（252.9MB） | 无 | 2026-09-15 | `[DONE]` (云端体检 **13/13 PASS**；回滚点 `backup/alpha_os_pre_split_20260915.db`) |
| **T-61** | **P3** | 面板口径治理 | 面板"Hyperliquid 选股库"一行读 `hyperliquid_1h.db` 的 `COUNT(DISTINCT symbol)`（HL **全市场 370 标的** = 104 股票代币 + 266 crypto/builder 永续），标签与实际口径不符 → 易误读为"选股范围"甚至误判"分库未生效"；已改为拆分双口径并修正标签 | 无 | 2026-09-15 | `[DONE]` (`app.py` 新增 `n_stock`/`symbols_all` 双计数 + `panel.js` 标签改"选股库 (HIP-2 股票)"，显示 `104 标的 / 全市场 370`；MD5 一致 + dashboard 重启 + 体检 13/13 PASS) |
| **T-62** | **P1** | 风控门禁 | **面包度门禁触发基准修订（断崖盲区修复）**: 原 `ref = B.shift(7)`（7 天前）隐含"渐进下跌"假设 — 当单日跌幅超过 45~55% 触发区宽度(10pp) 时，"仍在高位"与"跌够 10pp"在时间上永不重叠；2026-09 整段暴跌（66%→31%）被完整跳过、门禁全程 OFF，**09-14 三笔做空被反弹止损 -18.674 USDC**。改为 `ref = B.rolling(7).max()`（7 日内高点回撤），三条件框架与 `B_COLD=30%` 均不变（用户选项 A）。A/B 回测：多拦 09-12 一期、收益代价仅 0.04 USDC；云端实证 **09-10 即触发**（drop -17.0pp） | 无 | 2026-09-15 | `[DONE]`（11:02 UTC 写入引擎镜像生效，日志 `breadth gate ON, skip signal generation`；决策见 **DEC-20260915-01**） |
| **T-63** | **P1** | 双引擎一致性 | **`compare_rolling_rust_py` 数据层错配收口**（原报"周期数不匹配 Python=7 / Rust=6"）: 根因是**四层叠加的数据源/参数错配**，与 T-57 改名无关。① 对账脚本未注入选股快照 → Rust 落入默认 `universe_rolling_v2.json`（**Sep 7 币安遗留文件**，含 TSLAUSDT/日期自 04-28 起）；② 两侧 K 线库不同（Python `alpha_os.db` vs Rust `hyperliquid_1h.db`）；③ **符号命名不匹配**（universe.db 用 `XYZ-SMSN`，K 线库用 `SAMSUNG`，需 `SymbolResolver.from_hl_symbol` 归一）；④ Rust 有「候选池 < 5 即跳过」的满池要求（已按用户选择 A 去除，对齐 Python「池里有几个做几个」口径）。**成果**: 周期数 **7=7**、总交易 **125=125**、**逐期交易数与标的集合 100% 一致**（Symbols Match 全 True）—— 信号层与撮合层确认同源。**剩余**: 逐期收益仍差 0.04%~4.07% → 已开 **T-65** 跟进。**注意**: 该脚本仍**不在 `code_check` 门禁内**，建议挂入门禁 | 无 | 2026-09-16 | `[DONE]` |
| **T-65** | **P1** | 双引擎一致性 | **滚动组合层收益差异**（T-63 数据层修复后暴露）: 两侧周期数 / 交易数 / 标的集合已 100% 一致，但逐期 `week_ret` 差 0.04%~4.07%。**已排除 5 项**: ① 组合层逻辑（权重/对齐/补齐/累加/复利逐项一致）; ② `cost_events` 含滑点（仅供 `_verify_dual_ledger` 收敛校验，不进收益）; ③ 分腿费率（两侧均按出场类型区分 taker/maker）; ④ **`backtest-cli` 三处参数漂移**（已修: `pos_size` 0.20→**1.0**（原值致单标的曲线差 **5 倍**、组合层再乘权重成双重折扣）、`slippage` 0.0001→**0.0003**、`funding_rate_per_8h` 0.0→**0.0001**，均对齐权威预设 `presets.BREAKOUT_V20`）; ⑤ 单标的单窗口层面已证同源。**新增能力**: `quant/scripts/compare_equity_curves.py` — 逐 bar 权益曲线对账（同跑单标的 → 导出两侧 `eq` 序列 → 逐 bar diff → **定位第一根对不齐的 bar**）; Rust `backtest-cli` 新增 `--equity-out` 导出（原实现直接把 `eq` 丢弃为 `_eq`，导致逐 bar 层面**从未被对账过**）。**效果**: 最大偏差 1.538e-01 → **9.576e-03**（改善 16 倍），首根偏差 bar 已精确定位（SAMSUNG #144 / KORU #13 / ORCL #341 / LITE #461 / DRAM #12）。**剩余**: ~1% 级差异，首根偏差 bar 均落在某笔交易的**出场 bar** 上 → 待查该 bar 的 `sl_price`/出场价（怀疑信号函数 Rust 移植的 `sl_price` 微差） | 无 | 2026-09-16 | `[DONE]` |
| **T-64** | **P3** | 运维观察 | **部署重启触发 HL 429 假警**: 重启并发请求触发 429 限流 | 无 | 待定 | `[DONE]` (2026-09-16 Rust `hl-client` 实现指数退避加 jitter 重试，规避并发 429 假警) |

| **T-17** | **P1** | 研发沙盒 | 确立 `quant/research/` 规范与四道门禁，交付标准因子测试沙盒 `factor_lab.py` | 无 | 待办储备 | `[DONE]` (09-09) |
| **T-70** | **P2** | 运维治理 | **`quant/data/` 云端杂物清剿与路径解析统一收尾**: 部署推送范围含 `quant/data/`，把本地开发副本一并带上云端（空壳库 `alpha_os.db` 274KB、退役 `stock_perp.db` 189MB、0 字节 `universe.db`、残留 `trading_log.db`），其中空壳库直接引发 **T-69**。另发现 `stock_perp.db-shm/-wal` 于 09-15 14:56 仍在变动 → **有代码仍在读退役库**，需定位并收敛 | T-69 | 待定 | `[DONE]` |
| **T-71** | **P1** | 门禁治理 | **面包度门禁日频化升级与拉新闭环**: `check_breadth.py` 增加 `--refresh` 选项（6 线程并发拉新 104 标的，~9s 补齐）；云端安装盘前 12:15 UTC cron 定时核算 | 无 | 2026-09-16 | `[DONE]` |
| **T-72** | **P0** | 核心重构与换语言下沉 | **实盘交易引擎纯 Rust 生产二进制 `xnlh-real` 落地**: 彻底消灭 84 个散落脚本与 2936 行上帝类，落地 C-01~C-10 架构契约与编译器免疫 (C-01 evaluate_exit 强类型出场 / C-02 check_breadth_gate fail-closed / C-03 确定性 cloid 报撤单 / C-04 BreakerState 熔断状态机 / C-06 AssetMeta 精度取整 / C-08 幂等派生 / C-09 参数单一事实源 / C-10 Telegram 可观测)；编译产出 6.7M 单一 ELF 执行文件；本地 dry-run 验证、全工作区 `cargo test` 全绿、`code_check` 9/9 PASS | 无 | 2026-09-16 | `[DONE]` |
| **T-74** | **P0** | 核心重构与稳定性 | **实盘分频双轨 2s 极速风控 + 整点精准 K 线落库保鲜入场与 HIP-2 创新区多 DEX 穿透闭环**: 废除 45 秒高时延粗暴轮询，重构为 2s 极速出场风控（盘口实时扫止损/Plan C 保本/跟踪/止盈/EOD 直接发 IOC）+ UTC 每小时 XX:00:01 精准拉取池内 5 标的闭合 1H K 线写入 `alpha_os.db`（彻底解决数据断流问题）；打通 HIP-2 创新区美股在 HL L1 的 meta 合流寻址（`resolve_hl_api_coin`）与 K 线别名解析；增加 closed bar 防 forming 泄漏机制；内存占用降至 5.8MB，逐笔同源对账 0 偏差 | 无 | 2026-09-16 | `[DONE]` (2026-09-16 编译部署上线，云端稳定运行，体检 PASS) |
| **T-76** | **P1** | Rust 运维收敛 | **xnlh-ops 运维工具链四件套 (PLAN-RUST-CONV-001 P1-1~P1-4)**: ① `breadth.rs` 全周期双通道状态机逐比特同源（单测 10/10 + 本地真实库 85/85 天零偏差）；② `refresh.rs` 增量拉新与 `data_refresh.refresh_alpha_os` 语义同源（宇宙白名单过滤/200h 窗口/forming 剔除/有界补窗/逐标的事务/真新增计数，FeedWatcher 五重 K 线校验逐字移植，单测 6/6）；③ `heartbeat.rs` 生产心跳（双信号 90min bar/10min equity、三级池解析、状态持久化 data 目录、3 次阈值+900s 冷却、每 UTC 日报平安，单测 4/4）；④ `reconcile.rs` 持仓/挂单链上核对（shadow_positions vs clearingHouseState 只读无签名 + [ALERT] 行，单测 2/2） | T-72 | 2026-09-17 | `[DONE]` (2026-09-18 行号级验收通过；commit f809e35/1a163e4/b4c31c0) |
| **T-77** | **P1** | 门禁治理 | **P1-5/P1-6 双端对账门禁固化与体检扩展**: `verify_ops_parity.py` 四段对账（breadth judge 逐键 + dump-series 14 天序列 / heartbeat / reconcile / refresh 能力）入列 `code_check.py` 第 10 项 OPS_PARITY（9/9→10/10）；healthcheck 扩展至 14 项。**验收修复**: check_refresh_parity 原实现仅查表行数（假门禁），已诚实化为能力+schema 检查，并新增 `--refresh-full` 专项门禁（双库复制 + Rust/Python 并行真实拉新 + 双向 EXCEPT，固化 P1-2 验收关键门，不进高频链） | T-76 | 2026-09-18 | `[DONE]` (commit 8d0bc5d + 验收修复) |
| **T-78** | **P2** | 选股移植 | **Phase 2 AssetScore v2 三层打分与慢速轮换状态机 Rust 移植 (超范围交付)**: `universe-engine` 新增 `asset_score_v2.rs`（Layer1 全历史 percentile 加权 L_score — 公式 `(n_below-1)/(n-1)*100` 与 Python 逐字对齐 / Layer2 近期健康度过滤 / Layer3 ATR 链式重排）与 `registry.rs`（14D 状态机 + 滞后 + 收敛检查）；`xnlh-ops rotate` 子命令只读评估（未接 cron）。**注意**: 完整验收（Layer1/2/3 逐行 + 滚动回测对账）待专项，未进生产链路 | T-76 | 2026-09-17 | `[PARTIAL]` (单测 14/14 + percentile 抽查对齐 + rotate 冒烟 due=false 正确；深审待专项) |
| **T-18** | **P2** | 状态特征研究 | ER(24) 只读特征回填与可用时点关联 (产出原系统交易收益/止损/大赢家分布报告，不改生产) | T-12 割接后 | 周六待办 | `[DONE]` (2026-09-16 Rust `universe-engine` 实现 `extract_trade_er24_features` 与分布统计) |
| **T-19** | **P2** | 架构治理 | 策略适配选股评估插件化接口 (Universe Evaluator Decoupling): 解耦 `rolling_engine.py` 硬编码，库表扩展 `strategy_id`，打通 `BaseFactor` 独立滚动选股评估 | T-12 割接后 | 割接后待办 | `[DONE]` (2026-09-16 Rust `portfolio-engine` 增加 `strategy_id` 注入与 `rolling-cli --strategy` 插件化解耦) |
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
- **权威锚点**: `quant/backtest/presets.py` 的 `BREAKOUT_V20` 与 `quant/trading/strategy_config.py` 的 `CURRENT_VERSION`。
- **工作机制**: 纯只读脚本，以默认实参实例化各层对象，白盒校验 26 项运行参数：
  - `RiskController().max_positions == 5`
  - `RiskController().default_sl == 0.03`
  - `RiskController().default_trailing == 0.015`
  - `RiskController().default_be_threshold == 0.015` (修复了默认值 0.0 漏读缺陷)
  - `RiskController().default_timeout == 3`
  - `SLTPEngine(**BREAKOUT_V20)` 对应参数全等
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
  - 当前 `quant/universe/rolling_engine.py` (L317, L328) 硬编码绑定了 `build_breakout_opening_signal` 与 `SLTPEngine(**BREAKOUT_V20)`。此时选股打分出的 Top 5 仅代表标的对当前双模因子的适配度，而非通用质量；
  - 底层 `universe.db` 的 `rolling_eval` (`symbol, eval_date, window`) 与 `asset_scores` (`symbol, eval_date`) 缺失策略维度联合主键，新策略入库会覆盖污染既有评分；
  - `quant/trading/factor_base.py` 虽已抽象 `BaseFactor`，但选股层并未与之打通，新因子无法独立驱动专属的选股表现评估与动态推荐池。
- **实施步骤拆解**:
  1. **评估抽象解耦 (`quant/universe/evaluator_base.py`)**: 定义统一的 `BaseUniverseEvaluator`，规范入场信号与出场规则的模拟接口，抽离硬编码；
  2. **基准插件封装 (`quant/universe/evaluators/breakout.py`)**: 将现役 `dual_mode_1h` 逻辑封装为首个基准 Evaluator 插件并注册；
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

### 4. [T-25] `get_balance` 跨 DEX 聚合（持仓期 equity 口径）`[DONE]` P1 — 2026-09-15 实测闭环
- **痛点**: `get_balance` 只读主 DEX（dex=""）的 marginSummary（`quant/hl/broker.py` L250-291），而现役 5 标的仓位全在 xyz DEX——持仓期保证金占用与浮动盈亏均不进 equity；资金存于现货时 accountValue=0 走现货 USDC 兜底 → equity=静态现金。影响：回撤熔断对浮亏不敏感（仅对已实现盈亏反应）、复利 sizing 用现金口径、面板净值曲线持仓期走平（positions 表单独记 uPnL，持仓行可见）。
- **实施步骤**: 2026-09-14 首仓后实测 portfolio margin 下各 dex `user_state` 的 marginSummary 语义（是否已含共享保证金），再定聚合口径（Σ per-dex accountValue 或官方组合口径），严防双计。
- **验收结论 (2026-09-15 三方对照: `audit_hl_account.py` 链上只读审计 + 逐 DEX 原始字段探针 + 引擎账本)**: **原假设被实测推翻，无需修码**。
  1. **跨 DEX 语义**. 主 DEX 与 xyz/flx/vntl/km/abcd/cash/para/mkts/hyna **全部 9 个 DEX 的 accountValue 均为 0**（统一账户下各 DEX 不持有独立余额）；全局资金真相在 `spotClearinghouseState` — `USDC total=789.496054, hold=0.0`。故 `get_balance` 的"主 DEX ≤0 → 回落现货 USDC"路径**正是官方口径**，不是降级妥协；反之若做 Σ per-dex 聚合才会**双计**（同一笔保证金同时在现货与所属 DEX 被计数）。
  2. **引擎消费值逐位吻合**. `get_balance()` 实测返回 `{'total': 789.496054, 'margin': 789.496054, 'free': 789.496054, 'used': 0.0}` — equity 与链上现货 USDC **逐位相等**；`free` 取自现货 `total − hold`（可用保证金口径，持仓时 `hold` 随占用上升）。
  3. **持仓期联动（满尺寸实证）**. 09-14 持仓期共 **303 行** equity 记录（04:00~18:22 UTC），equity 随 uPnL **逐分钟波动**（801.86 → 802.09 → 801.40 → … → 790.91），幅度与当日 5 笔交易盈亏合计 −12.31 吻合。若为"静态现金口径"则持仓期必须恒定 — 实测非恒定，联动成立。
  4. **附带澄清**. `equity` 表 `capital` 列与 `equity` 恒等（实测 303 行 delta 全 0）系设计使然 — `engine.py:1676` 每周期执行 `self.capital = equity`（capital 为复利口径的"当前策略资金"，供 sizing 使用），非写入缺陷。
- **审计工具观察 (非缺陷, 供读数时注意)**: `audit_hl_account.py` 的 `Withdrawable` 取**主 DEX** 字段（无主 DEX 余额时显示 0.00），与 `get_balance()['free']`（现货 `total − hold`）口径不同；后者才代表实际可用资金，勿据前者判断"资金提不出来"。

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

### 第三轮脆弱链推演遗留项 (2026-09-12, 2026-09-13 已完成大部)
- **[T-39] P2**: HL 资金费不入账 `[DONE]` (2026-09-13 修复并上线): HLBroker 实现 `fetch_funding_rate_history` (游标分页 + 防重复记账 + 非有限值拒绝)，引擎侧 `_calculate_funding_paid` 优先吃账户真实划扣额 (`fundingPaid`)，降级才走费率公式；资金费不可知时显式标记 `[funding unavailable]`。
- **[T-40] P3**: `_execute_exit` 尾部 `event_log.position_closed` 无保护 `[DONE]` (2026-09-13 修复并上线): 增加 `is_trade_closed` 幂等锚点，尾部平仓异常时避免重复对账记账。
- **[T-41] P3**: 对账平仓原因按盈亏正负猜 `[DONE]` (2026-09-13 修复并上线): 结合本地 active_stop_orders OID 与 HL 订单元数据 (`tpsl` / `triggerPx`) 双路定因，保本单精确归因为 `breakeven_sl`，与固定止损 `fixed_sl` 彻底隔离。
- **[T-42] P3**: `classify_session` 未知标的默认落 US 时段 (13-20 UTC EOD) `[TODO]`: 现池全 KR/US 无恙, 池扩展到欧股/日股 HIP-2 标的时 EOD 时段将错位。池扩展前处理。

### 第四轮全模块逐文件审计遗留项 (2026-09-12, 2026-09-13 闭环)
- **[T-43] P3**: `order_manager.py` L137 量 downward-floor 无相对容差 `[DONE]` (2026-09-13 修复并上线): floor 前增加相对容差 `1e-9 * max(1.0, |quotient|)`，彻底消除 112.999... 丢档残仓。
- **[T-44] P3**: T-24 保本武装 `set_stop` 写库失败窗口 `[DONE]` (2026-09-13 修复并上线): 恢复路径弃用 `entry*(1-sl)` 兜底，改走 `_get_dynamic_sl_price`（对齐巡检最紧动态止损），保本单写库异常重启不再退回开仓价。
- **[T-45] P3**: `daily_report.py` L145 `exposure_pct = 成交数/5` 假口径 `[PARTIAL_DONE]` (2026-09-13 修复并上线): 假口径已废除，字段类型设为诚实 `Optional[float]=None`；真实名义敞口计算待建立历史持仓快照表后接入。
- **[T-46] P3**: `event_log.py` 无保留/清理策略 `[TODO]`: capital_updated 每周期一条 (~50万行/年), SQLite 可承载数年, 留待定期例行归档。
- **[T-47] P3 杂项打包** `[DONE]` (2026-09-13 修复并上线): portfolio_manager 注释修正为 2%; exit_rules 签名默认 `take_profit_pct=0.08` 对齐现役; bar_watch resolver 导入失败显式抛出 RuntimeError 并打印 CRITICAL，拒绝静默空转。
- **观察项 (不动)**: alpha_engine 200-bar 截断窗的 EMA21 预热偏置 — 与回测同窗已由 compare_trades 逐比特同源实证兜住, 窗口尺寸未来若单边改动即破同源 (param_audit 不覆盖此项, 靠集成门禁); exchange.py=币安遗留适配器 (已退役路径, 按既定纪律不深扫不复活); T-25 附带 (已于 2026-09-15 实证): `get_balance.free` 取自现货 `total − hold`, 即实际可用保证金口径 (空仓实测 789.496054, hold=0), 假设成立。

### 第五轮 HL 模块逐文件审计遗留项 (2026-09-12, 2026-09-13 闭环)
- **[T-48] P2**: `broker.fetch_order_by_client_id` (L892-950) 终态回查已完成真值与防污染修复 `[DONE]` (2026-09-13 修复落地): 状态为 closed 时优先按 oid 在 `user_fills` 中匹配提取真实成交加权均价与实际成交量；若 fills 尚未就绪，优先采用 `get_price(symbol)` 实时市价兜底，彻底消除带 5% IOC 缓冲的 limitPx 对入场价、SL/TP 与账本 pnl 的污染。交付专属回归单测 `test_broker_fetch_order_by_client_id_real_fill_price`（覆盖加权均价与市价兜底分支），全量 184 单测全绿，门禁 7/7 PASS。
- **[T-49] P3 杂项打包 (hl)** `[DONE]` (2026-09-13 修复并上线): ① rotation_driver 标明非生产调度工具; ② signal_auditor 强制剔除 forming bar (向引擎口径对齐); ③ feed_watch 完善 K 线数值合法性校验与非 200 HTTPError 显式阻断; ④ client 注入 `request_limiter` (l2Book 计费 2 + 429 计数器); ⑤ broker 增加订单 metadata 查询接口。

### 第六轮选股模块逐文件审计 (2026-09-12, 2026-09-13 闭环)
- **✅ 09-01 回测路径旧账三项全部核销**: ① 成交量门禁 except:pass → 已改 fail-closed 双源 + 双败 Telegram 告警中止选股 (asset_score_v2 L386-461); ② alpha_os 非池标的冻结引信 → refresh_alpha_os 全宇宙周刷 200h 窗已接线 run_daily step15 (失败告警不阻断选股, 口径已文档化); ③ load_ohlcv 静默丢标的 → 双源均空显式 WARN (rolling_backtest L349-351)。
- **[T-50] P3**: rolling_backtest 报表与 Rust 路径 `[DONE]` (2026-09-13 修复并上线): ① print_report 报表头改从预设动态插值 (吃 BREAKOUT_V20 配置, 彻底杜绝 TP 变更再次过期); ② `--engine rust` 路径增加 `--pools-json` 显式要求与 CLI 参数严格校验, 拒绝静默忽略参数。
- **[T-51] P3 杂项打包 (universe)** `[DONE]` (2026-09-13 修复并上线): ① KR_STOCK_CODES 单一事实源收敛 (config 引用 signal_builder 权威表); ② quality_scorer 补齐 NEW/QUARANTINE 状态分布; ③ data_refresh 增加跨分片空洞修补与幂等保护; ④ rolling_eval 增加单策略保护, 杜绝旧表多策略混写污染。

### 第七轮收尾批逐文件审计 (2026-09-13, 2026-09-13 闭环)
- **✅ 关键正面确认**: ① SLTPEngine 双轨账本 (盯市 vs 交易清算) flat-bar 收敛检验是真实独立双算法, 官方数字自带完整性门禁; 因果性探针 (B1-2) 在位; ② presets.py BREAKOUT_V20 与 strategy_config 风险参数逐项一致 (TP 0.08); presets 费率 0.05% 系币安历史基线口径 (HL 基线由 backtest_hl_baseline/rolling_engine 显式覆写 0.0086%), 双基线体系自洽; ③ settings.py 遗留参数区 (RISK_PARAMS/FACTOR_NAME/BACKTEST_PARAMS 为退役 v1 值) 经全库 grep 确认 **0 消费方**, 隔离有效; ④ dashboard 14 条路由全只读, subprocess 仅 systemctl is-active/show 查询, 无任何写操作端点; ⑤ 云端 cron 四条任务 (run_daily/rotation_guard/heartbeat/双备份) 脚本逐行读过, fail-closed 与告警链完整; rotation guard 12:30 重启窗口天然空仓 (KR EOD 06:00 已平, US 13:00 未开)。
- **[T-52] P3 (backtest/config 批)** `[DONE]` (2026-09-13 修复并上线): ① `build_param_hash` 计算式哈希覆盖 TP/BE/费率等关键槽位，杜绝影子账本参数溯源断裂; ② market_calendar 彻底剔除分叉的种子列表，统一引用 `KR_STOCK_CODES` 权威表; ③ symbol_pool 未知标的显式返回 UNKNOWN (不再默认 24_7 CRYPTO)。

### 第八轮 quant-rs Rust 模块审计 (2026-09-13, 2026-09-13 闭环)
- **角色定性 (本轮最重要结论)**: Rust 全家桶的生产足迹 **仅 quant_rs PyO3 `run_rolling_backtest`** 一条 (pyo3 测试 + compare 门禁 + rolling-cli); 其余全部休眠 — hl-sync (730 行高速数据管道 daemon, --watch 整点轮询) 零接线 (生产管道=Python FeedWatcher, run_daily step15); universe-engine (630 行 Top15 选拔, 阈值与 hyperliquid_selector.py 有差: 零成交 30% vs 35%) 属 HYPE 研究协作休眠代; portfolio-cli/backtest-cli 为包装壳。
- **✅ parity 链确认**: signal-builder 逐条核对 pandas ewm adjust=True 递推式 (ws/sw 双累加器) ✓、session/EOD/entry 窗口与 EWY/EWJ 豁免 ✓、bar 装载 sort+dedup ✓ (dedup keep-first vs Python keep-last, 双名行值相同无差); sltp-engine 为 Python 蓝本逐行移植 (注释直接标 Python 行号); compare_rust_py 位级对账 INTEGRATION 6/6 持续兜底。
- **[T-53] P3**: **Rust 面包度门禁快照解耦** `[DONE]` (2026-09-13 修复并上线): 静态 `breadth_gate_windows.json` 降级为 `#[cfg(test)]` 测试夹具，生产/运行时路径强制调用方传入运行时窗口 (支持 `--breadth-windows` 传参)。
- **观察项**: hl-sync 若未来启用须先解决与 Python 管道并写同库的 WAL 竞争及其相对路径默认值 (同 T-50② 族)。

### Web 面板原风格增强与自适应治理项
- **[T-54] P2**: Web 面板原风格增强与自适应治理 `[DONE]` (2026-09-14 已完成并增量部署上线):
  - **视觉风格基线**: 严格保留长安雪背景视频（`wallpaper.mp4`）、Canvas 飘雪粒子、毛玻璃卡片（glassmorphism）、Cyberpunk 绿终端色调、桌面端标签页 / 手机端纵向平铺响应式布局，**绝不换肤、不改主交易逻辑**。
  - **缺陷 1 (手机端轮询解冻)**: 修复 `panel.js` 中 `pollMedium` / `pollSlow` 遗留的 `CURRENT_TAB` 过滤问题，在手机端平铺滚动时放行全量轮询，确保成交、风控、系统状态实时更新。
  - **缺陷 2 (策略卡片动态参数接线)**: 废除可见卡片中硬编码的 15% TP 等旧参数，`renderParams()` 直连 `/api/engine_config` 动态展示 8.0% TP、1.5% BE、3.0% SL、2.0x 杠杆。
  - **缺陷 3 (消除行情表 DOM 频繁重绘)**: 重构 `renderMarkets()` 为 In-place 局部更新，仅首轮或池变更挂载骨架，后续周期基于 DOM 节点局部更新文本与涨跌 class，消除视觉闪烁。
  - **原生增强**: 顶部新增会话阶段微胶囊（`#sess-kr` 与 `#sess-us` 自适应开盘/管理/盘前/休市），标的旁增加友好中文别名（如 `SMSN 三星电子`、`NVDA 英伟达`、`SNDK 闪迪` 等）。

### 执行层极端异常分支治理项 (Rust 生产下沉闭环)
- **[T-55] P2**: 执行层极端异常分支治理 (E01/E02/E03/E04) `[DONE]` (2026-09-16 全部在 Rust 交易引擎落地并单测闭环):
  - **E01 (开仓日志异常阻断止损挂单)**: DB 落库、熔断状态更新与告警发送全部加异常降级与日志隔离，即使 SQLite 写入受阻也绝不中断出场平仓与保护单执行。
  - **E02 (部分成交残仓管理与防误清保护)**: 遇到 Partial Fill 时仅按实际成交数量记录持仓与 PnL，未完全平仓时保留残仓并维持原有保本与跟踪止损保护。
  - **E03 (替换止损先撤后挂裸奔)**: 棘轮止损单向严格抬升，保本一旦激活锁定抬升线，绝不回退至开仓原始止损价；单测覆盖 +1.6% 保本触发与 +3.0% 跟踪抬升。
  - **E04 (pending_fill 标记泄漏 → 符号永久去重锁)**: Rust 引擎生命周期严格管理 `pending_fills` HashSet，无论订单进入 Filled、Canceled 还是 Rejected 终态，或遇到下单异常，均保证释放符号锁定，彻底杜绝去重死锁。

### 投研实验室统计与数据契约治理项 (离线投研课题)
- **[T-56] P3**: 投研实验室统计与数据契约治理 (R01~R07) `[DONE]` (2026-09-14 完成):
  - **交付**: `quant/research/audit_probes.py` —— **12 探针**回归护栏 (多数用合成数据; 池子探针只查 symbol 列表), 结果 **12/12 全绿**。
  - **追加项 R08 (运行中发现, 非原清单)**: `thresh_scan.load_data_auto` 无标的池过滤 → HL 库混入 163 只加密/meme 永续 (225 只里仅 62 只是 `XYZ-` 股票)。**伪造出两个假结论**: ①"HL 上现役裸信号为负" (干净池实为 +3.76bp / Sharpe 1.30) ②"两库时段结构镜像" (干净池两库一致: 盘后最强/美盘最弱)。已新增 `list_symbols()` 统一池子 + R08 探针。
  - **追加项 R09**: 黑名单不够 —— alpha_os 的 `CRYPTO` 名单只剔 ~14 个主流币, 池内仍是山寨/meme (BTW/TUT/VELVET/AKE/BEAT)。改用工 **`universe_hl.db.symbols.base_asset` 生产白名单 (95 只)**: alpha_os 池 105 → **60 只**(全为真股票)。**跨库结论由此首次收敛**: 两库最优配比一致 = 现役 2 槽 + 组合 3 槽 (HL Sharpe 3.71; alpha_os 2.40~2.65)。
  - **追加项 R10 (决定性)**: `trades_from_panel` 用 `rank(pct=True)` 的 `|rk−0.5|` 取极值 —— 但 pct 秩最小值是 `1/N`(≠0) 而非 0, 导致**多头 dev 恒大于空头** → **cap=1 退化为单边做多** (实测做多占比 **97%**, 资金费净暴露 +0.97h)。**即此前所有"反转因子组合"结果实为单边做多 + 市场 beta**。改用对称秩 `(rank−0.5)/N` 后方向恢复中性 (净暴露 −0.13h)。
  - **执行摩擦账 (`friction_eval.py`, 新增)**: 毛收益线性扣减 → 现役毛 +5.66bp/笔, 真实摩擦≈2.7bp, 剩 +3.0bp (Sharpe 0.80) **全场景存活**; 组合毛仅 +2.83bp, 在"真实费率+价差"层即归零 (+0.18bp), 最悲观场景 −1.63bp。**结论: 组合不可作为独立收益线**。
  - **验证**: `python3 -m pytest quant/tests/ -q` → 241 passed / 3 skipped; `code_check.py` → **8/8 PASS**; `factor_lab.py --factor dual_mode_1h --symbols ...` 跑通; `factor_five_gate.py --hold 3` → 五关 **5/5**。
  - **⚠️ 修复带来的口径变更 (重要)**: `[R05]` 持有期跨度修正后, **因子组合的历史收益全部需要重算**。实测 HL 全池 (cap=1) 影响:
    `reversal_12h` 每笔 +10.22 → **+5.19 bp**; `range_pos_24` +2.57 → **+0.22 bp**; 组合 +6.40 → **+2.70 bp** (Sharpe 2.62 → 1.91)。
    即旧版把 `hold=1` 实际跑成了 2 根 bar, 收益被系统性放大。**此前引用旧数值的结论一律以重算为准。**
  - **残留清理 (09-14 已做)**: 同族"净值曲线漏初始 1.0"写法在另 9 处 (`alloc_eval` / `candidate_scan`×2 / `combo_eval` / `exit_path_study` / `factor_five_gate.summarize` / `fee_sensitivity` / `standby_eval` / `vol_tilt_study`) **已全部统一修复**, 并由 R07 探针做**全模块扫描**防回归。
  - **遗留待办**: alpha_os 侧标的池仍是"黑名单"(只剔 ~14 个主流币), 需改用生产股票池做白名单; 费率/价差/资金费仍未计入研究口径。
  - 以下为原始问题定位:
  - **R01/R02 (factor_lab IC 样本维度与门禁放行)**: `factor_lab.py` IC 统计把 5 标的算成样本量 N=5 而非时间序列 T=60；Gate 1 未断言 spread_bps；Gate 3 在基准缺失时直接放行。修法：对齐 `factor_miner` 截面时序实现，缺失基准显式报 FAIL/UNKNOWN。
  - **R03 (旧库毫秒时间戳丢失)**: `factor_lab.load_symbol_ohlcv` 读旧库毫秒 ts 漏传 `unit="ms"`，导致 2026 年时间戳被解析为 1970 年并去重丢弃。修法：补齐 `unit="ms"`。
  - **R04/R05 (五关框架方向与持有期偏移)**: `factor_five_gate.py` 方向判定写死 `rk >= 0.8`；入场与出场持有期计算跨度偏移多算一根 bar。修法：统一方向定义与时钟语义。
  - **R06/R07 (共享容量模型行序中性与初始回撤)**: `shared_capacity_eval.py` 候选策略填充槽位依赖传入行序，未做全局优先级排序；MDD 计算漏了初始净值 1.0，首日亏损算出的回撤为 0。修法：按优先级排序后填槽，cumprod 前补齐 1.0。

### 第二轮审计未立项项 (记录备查)
- **P2 设计拍板 (已解决)**: 轮换冻结日池成员漂移问题已由 T-32 全面闭环解决。
- **P2 待办储备**: 提款会被判回撤循环熔断 (峰值只增不减, 无出入金识别); deploy 增量清单已剔除 universe.db 防覆盖服务器盖章; deploy --full 仍有币安 master_fetch 调用残留; EXCHANGE_TYPE 缺省 'binance' 三处建议纳入 healthcheck 断言; get_balance 失败时 free_margin 钳制跳过; daily PnL 基线盲窗与异常静默返 0。
- **P3 备查**: round_px ≥1e5 5位有效数字 (现池无关); feed_watch 非 200 无退避; 缺字段 K 线被 0 值洗白入库; session_detect 读冻结 legacy 库 (现池被 KR 种子表兜住, 新韩股上市才有风险); LEVERAGE 常量 vs config 潜伏失配; client JSONDecodeError 逃出异常分类。


---

## ✅ 八、已完成关键里程碑归档 (Done Milestones)

- **`2026-09-18`** | **[T-76, T-77, T-78] xnlh-ops 运维工具链 Rust 收敛与双端对账门禁固化 (PLAN-RUST-CONV-001 Phase 1 收口)**:
  - **四件套交付**: `breadth`（85/85 天零偏差逐比特同源）/ `refresh`（与 Python refresh_alpha_os 六条契约同源，FeedWatcher 五重 K 线校验逐字移植）/ `heartbeat`（双信号 + 三级池解析 + 报平安死开关）/ `reconcile`（shadow_positions vs 链上 clearingHouseState 残仓核对）；单测 23/23；
  - **门禁固化**: `verify_ops_parity.py` 入列 `code_check` 第 10 项 OPS_PARITY（9/9→10/10）；验收中发现 refresh 子门禁为"仅查行数"的假门禁，已修复为能力检查 + `--refresh-full` 专项双库对账（双副本 + Rust/Python 并行真实拉新 + 双向 EXCEPT）；
  - **验收结论**: P1-2~P1-6 有条件通过 → 三件收口项（假门禁修复 / 文档补记 / deploy_rust_binary 提交）当日闭环；xnlh-real 既有审计修复（parse_exit_fill 零成交守卫 / SL-Guard 双层防御 / breaker 冷却清零 / 整点窗口自愈）验收 100% 保全，17/17 测试全绿；
  - **Phase 2 超范围**: AssetScore v2 三层打分 + 14D 轮换状态机 Rust 移植落地（percentile 公式逐字对齐，rotate 只读冒烟正确），完整深审待专项，未接生产 cron；
  - **待办**: P1-5 云端影子 ≥7 天 → cron 切换（SOP 见执行计划文档；deploy.py cron 装配段暂不动 = 正确状态）。
- **`2026-09-17`** | **[T-72, T-74, T-75] Rust 生产引擎全量接管、双轨事件驱动与 HIP-2 xyz DEX 协议击穿上线**:
  - **生产接管**: 彻底退役 Python 执行脚本，云端 `xnlh-real.service` 全量运行 Rust 单二进制 `/opt/xnlh/bin/xnlh-real`，内存占用 22MB，CPU 0.1%；
  - **双轨架构**: 剔除 2 秒主循环 sleep 轮询，采用 `tokio::select!` 双轨事件驱动（整点驱动入场突破与数据入库；长连接 WebSocket 瞬时驱动 `evaluate_exits_fast` 内存级风控，出场延迟降至微秒级）；
  - **HIP-2 协议击穿**: 发现 TradFi 股票标的归属 Hyperliquid `xyz` DEX，突破官方 Rust SDK 单 DEX 限制，引入 `tokio-tungstenite` 实现 `{"type": "allMids"}` 与 `{"type": "allMids", "dex": "xyz"}` 双订阅，元数据合流 122 个 HIP-2 资产，别名映射归一；
  - **面板链路与缓存破坏**: `terminal_v6.html` 升级静态版本戳（`20260917_live_xyz`）击碎浏览器强缓存，前端直连 WS 与后端推流接入 `xyz` DEX，打通毫秒级价格跳动；
  - **体检验证**: 本地与云端全链路健康体检 13/13 PASS，83 个核心文件 MD5 强一致。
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
