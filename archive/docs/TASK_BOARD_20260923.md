# XNLH 历史任务看板归档 (2026-09-23 轮次: Go 外测运维工具集 xnlh-ctl 与生产去杂)

> **归档说明**: 2026-09-23 轮次及相关已交付工单（`T-OPS-01` ~ `T-OPS-13`、`T-FIX-05` ~ `T-FIX-08`）已全量验收并交付。为保持活跃看板聚焦，正文流水归档至此。
> **原文溯源**: 精简自 `origin/main@85c6264` 的 `quant/docs/TASK_BOARD.md`，完整原文见该提交。
> **归档时间**: 2026-10-07 UTC

---

## 2026-09-23 轮次（三线架构演进：Go 外部运维工具集 xnlh-ctl 与生产去杂）

### 最终架构设想 (The Three-Line Vision)
彻底消除技术栈重叠、面子工程与冗余维护，建立严格分层的三线架构：
1. **Rust 生产内核 (Execution Tier)**：
   - `xnlh-real`（实盘撮合引擎、状态机、纳秒硬止损、0 GC、独占交易私钥）；
   - `xnlh-ops`（生产服务器内部带私钥运维：cron 面包度拉新、心跳自检、紧急清场 `cancel-all`）；
   - **终态**：生产服务器仅运行已编译纯二进制，云端彻底卸载 Python 运行时。
2. **Go 外测运维与管控 (Ops & Control Tier)**：
   - 产物：`quant-go/bin/xnlh-ctl`（单静态二进制 ~10.2MiB，本地/外测节点免安装运行，冷启动 < 5ms）；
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

### 演进细分任务清单

- [x] `T-OPS-01` **Go 基础底座搭建与首批高频命令实装 (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/` 模块与 `bin/xnlh-ctl`（单静态二进制，锁定 `modernc.org/sqlite v1.33.1`，适配本地 Go 1.22.2 原生直编）。
  - 已实装命令: `check` (本地 DB 完整性、断路器、新鲜度核验), `account` (零私钥并发扫全 11 个 DEX), `probe --symbol <S>` (单标的穿透探针), `trades [--limit N]` (最近平仓成交对账表与胜率汇总)。
  - 验收与回滚: 已通过独立复验，`deploy.py --dry-run` 0 断链，现货兜底逐比特吻合。

- [x] `T-OPS-07G` **Go 模块工程护栏、轻契约与顶层门禁接入 (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物:
    1. `quant/scripts/code_check.py` 接入第 12 道门禁 `GO`（`go vet` + `go test` + `GOTOOLCHAIN=local go build`，实测 12/12 PASS）；
    2. 制定并交付 `quant/docs/GO_OPS_CONTRACT.md`（STD-001 标准，定义只读红线、零私钥、T-25 统一账户兜底口径与退出码标准）；
    3. 交付 `quant-go/README.md` 并完成 `quant/docs/INDEX.md` 正式双向登记。

- [x] `T-OPS-04` **极速并发代码发布与断链保护工具 (`xnlh-ctl deploy`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/deploy.go` 与 `xnlh-ctl deploy` 子命令。
  - 核心语义复制与增强: 清单 100% 同源 (81 项 manifest), 计划级逐字对账 (MD5 逐比特吻合), 双端口代理穿透 (7897/10808), 脏树拒绝拦截 (退出码 6), 二进制自动留底 (`.bak-<old_sha>`)。
  - 验收证据: 单测 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-02` **L2 订单簿深度与滑点穿透探针 (`xnlh-ctl liquidity`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/hyperliquid/client.go` (扩展 `GetL2Book`)、`quant-go/pkg/ops/liquidity.go` 与 `xnlh-ctl liquidity` 子命令。
  - 替代与闭环: 替代 Python 孤立脚本 `quant/scripts/audit_hl_liquidity.py`；落地 Spread (≤20bps)、前 5 档深度 (≥$2000)、$1000 吃单滑点 (≤0.15%)；支持别名自动映射。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-03` **本地 vs 云端影子状态与数据库比对 (`xnlh-ctl diff`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/diff.go`、`quant-go/pkg/ops/diff_test.go` 与 `xnlh-ctl diff` 子命令。
  - 核心能力: 覆盖表行数比对、最新权益偏差、断路器状态比对、持仓比对、影子状态参数比对；解耦纯计算函数与单测覆盖。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-05` **轻量无依赖单静态文件监控看板 (`xnlh-ctl serve`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/serve/` 全套实现与 `xnlh-ctl serve` 命令。
  - 核心防护: 静态资产 `//go:embed` 打包 (大媒体外置), 冷启动 < 5ms, 内存 < 15MB, SQLite 只读连接, Basic Auth 鉴权。
  - 验收证据: 单元测试 4 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-06G` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full`) (100% 同源闭环 / DEC-20260925-02)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: Rust 选股引擎已完整实现 AssetScore v2 与七态慢速状态机；核验 Top 5 标的、排名与换防动作逐字吻合。

- [x] `T-OPS-08` **Go 极速监控面板全端点契约补齐与前端双副本防漂移 (100% 契约闭环 / DEC-20260925-06)**
  - owner: quant-team | status: ready_for_cutover (2026-09-25)
  - 闭环事实: 逆向对齐前端 `panel.js` 全部 17 个端点；补齐 4 个核心端点；单静态二进制 `xnlh-ctl` 构建就绪。

- [x] `T-OPS-09` **云端生产数据库安全拉取与快照镜像 (`xnlh-ctl sync`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/sync.go` 与 `xnlh-ctl sync` 子命令。
  - 核心防护: 远端强制 `sqlite3 .backup` 生成单事务点快照，传输后 `PRAGMA integrity_check` 核验通过方可落地。
  - 验收证据: 单元测试 2 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-10` **生产多服务远程日志流穿透与诊断 (`xnlh-ctl logs`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/logs.go` 与 `xnlh-ctl logs` 子命令。
  - 核心能力: 覆盖 7 类服务日志流穿透、代理双端口探测、ANSI 语法高亮、安全捕获 SIGINT。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-11` **零私钥应急熔断与拉停控制通道 (`xnlh-ctl halt / trip / untrip / status`) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `quant-go/pkg/ops/control.go` 与相关子命令。
  - 核心防护: 零私钥写入 `shadow_state` 触发熔断，二次确认 `--confirm` 强制护栏，免确认状态秒级回显。
  - 验收证据: 单元测试 3 项全通过，顶层门禁 `code_check.py` 12/12 PASS。

- [x] `T-OPS-12G` **实盘 vs 回测孪生逐笔同源对账闭环 (闭环 G2 缺口) (已交付 / 2026-09-26 验毕)**
  - owner: quant-team | status: done (2026-09-26)
  - 交付物: `quant-go/pkg/ops/compare.go` 与 `xnlh-ctl compare` 子命令。
  - 核心防护: 调度底层纯 Rust `backtest-cli --json` 引擎，一对一单射匹配，时差 ≤ 120s，滑点 ≤ 2.0%。
  - 验收证据: 单元测试 6 项全通过，顶层门禁 `code_check.py` 13/13 PASS。

- [x] `T-OPS-13` **Go 运维模块单元测试全覆盖 (消除 O5 门禁空转) (已交付 / 2026-09-23 验毕)**
  - owner: quant-team | status: done (2026-09-23)
  - 交付物: `cmd/xnlh-ctl/main_test.go`、`pkg/config/paths_test.go`、`pkg/db/trading_log_test.go`、`pkg/hyperliquid/client_test.go` 等。
  - 验收证据: `go test -v ./...` 实测 5/5 包通过，顶层门禁 `GO` 消除一切 `[no test files]`。

- [x] `T-FIX-05` **持仓视图降级时禁止外部平仓误判** (已于 2026-09-25 交付)
- [x] `T-FIX-06` **入场下单模糊结果按 cloid 闭环** (已于 2026-09-25 交付)
- [x] `T-FIX-07` **外部平仓账务写入幂等化** (已于 2026-09-25 交付)
- [x] `T-FIX-08` **恢复 Rust workspace 格式与 Clippy 硬门禁** (已于 2026-09-25 交付)
