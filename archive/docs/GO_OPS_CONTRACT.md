---
doc_id: GO-CONTRACT-001
title: XNLH Go 外测运维工具 · 架构设计与红线契约
type: standard
status: active
owner: quant-team
created_utc: 2026-09-23T08:00:00Z
updated_utc: 2026-09-23T08:00:00Z
supersedes: null
related:
  - CLAUDE.md
  - AGENTS.md
  - quant/docs/RUST_ENGINE_CONTRACT.md
---

# XNLH Go 外测运维工具 · 架构设计与红线契约 (GO_OPS_CONTRACT)

> **版本定位**: XNLH 平台 Go 运维与管控层（`quant-go/`）核心设计准则、红线约束与验收基线  
> **核心原则**: 零私钥黑盒穿透、只读绝对防御、同源数值对齐、本地原生构建

---

## 一、三线架构定位与职责边界

| 层次 | 载体 | 职责与环境 | 核心红线 |
| :--- | :--- | :--- | :--- |
| **生产执行 (Rust)** | `xnlh-real` + `xnlh-ops` | 云端生产主机内部运行；交易撮合、纳秒风控、内部 cron 面包度与心跳。 | 独占交易私钥，零 GC，确定性执行。 |
| **外测管控 (Go)** | `quant-go/bin/xnlh-ctl` | 本地终端、外测机、应急排障机；高频体检、全 DEX 链上穿透、平仓对账、极速发布。 | **严禁持有私钥，默认只读无副作用**。 |
| **离线研发 (Python)** | `quant/research/` | 纯离线沙盒；因子挖掘、多因子组合、统计检验与 Jupyter 实验。 | 彻底退出线上生产与运维调度。 |

---

## 二、四大工程红线 (Non-Negotiable Redlines)

### 1. 绝对只读边界 (Read-Only by Default)
- 所有查看、审计、探针类命令（`check`、`account`、`probe`、`trades`、`liquidity`、`diff`）**必须以 `mode=ro` 打开 SQLite 数据库**；
- 严禁在上述命令中执行任何 `INSERT`、`UPDATE`、`DELETE` 或 DDL 语句；
- 仅有极速发布（`deploy`）与未来资产轮换（`rotate`）允许执行写操作，且必须提供显式参数与 `--dry-run` 预览护栏。

### 2. 零私钥与零信任原则 (Zero-Trust Zero-Key)
- Go 外测工具**绝不加载、解析或持有任何以太坊/Hyperliquid 私钥（`HL_AGENT_PRIVATE_KEY` 等）**；
- 链上交互仅限只读公钥接口（如 `clearinghouseState`、`spotClearinghouseState`、`frontendOpenOrders`、`l2Book`）；
- 即使运行环境注入了私钥变量，Go 模块亦严禁读取或使用。

### 3. T-25 统一账户数值口径 (Portfolio Margin Fallback)
- **权威事实**：在 Hyperliquid 统一账户（Portfolio Margin）模式下，全 11 个 DEX 永续侧的 `accountValue` 恒为 0，全局实际保证金存放在现货清算所 `spotClearinghouseState` 的 USDC 余额中；
- **计算契约**：当主永续合约 `accountValue <= 0` 时，**必须自动回落至现货清算所读取 `USDC` 的 `total` 与 `free` (total - hold)**；
- 严禁跨 DEX 做 `accountValue` 的简单累加（Σ per-dex），防止将同一笔保证金在现货与对应 DEX 重复双计。

### 4. 严格退出码约定 (Deterministic Exit Codes)
- 正常执行成功：退出码 **`0`**；
- 运行时致命异常（参数解析错误、文件缺失 `[MISSING]`、MD5 校验失败）：退出码 **`1`**；
- 代理探测全部失败：退出码 **`2`**；
- 脏树拒绝部署（工作树存在未提交改动且未传 `--allow-dirty`）：退出码 **`6`**；
- 在自动化门禁模式（带 `--strict` 参数）下，若体检/审计检出 `CRIT` 致命隐患（如断路器熔断、表缺失、数据严重滞后），必须返回非零退出码 **`1`**。

### 5. 发布与断链防护红线 (Deploy Safety & Parity)
- **断链绝对拦截**：清单扫描阶段若发现本地任何文件缺失，必须输出 `[MISSING] <path>` 并以退出码 1 终止，严禁不完全发布；
- **增量打包与代理穿透**：增量代码发布必须先在本地打包为单一 `tar.gz` 补丁，通过探测命中（7897/10808）的代理以 `scp -O` 传输并远端解包，严禁单文件循环传输；
- **MD5 前置校验 (Fail-Closed)**：在远端重启服务前，必须批量比对远端与本地 MD5，任一不匹配立即中止，严禁重启服务；
- **二进制自动留底**：发布 Rust ELF 二进制（`xnlh-real` / `xnlh-ops`）时，必须先在远端抓取旧文件 SHA256 并复制留底为 `.bak-<old_sha>`，方可原子覆盖。

### 6. 数据拉取与快照防损坏红线 (Sync Snapshot Integrity)
- **严禁直接 SCP 活跃 WAL 库**：云端生产数据库（`trading_log.db` / `alpha_os.db`）正被交易引擎高频写入，严禁直接复制活库导致本地数据库发生页撕裂（Page Torn / Corruption）；
- **强制事务快照**：远端必须先调用 `sqlite3 <db> ".backup '<tmp>'"` 生成单事务点强一致快照，方可传输；传输完毕立即清理远端临时文件；
- **本地落库强制 Integrity Check**：拉取到本地后，必须以只读模式执行 `PRAGMA integrity_check(1);`，确认返回 `ok` 后方可覆盖本地库，确保后续所有本地体检与对账数据 100% 真实可靠。

### 7. 远程日志穿透与诊断红线 (Remote Logging Integrity)
- **自动代理穿透**：必须通过探测命中的代理端口（7897/10808）建立 SSH 隧道，避免因本地代理变动而中断排障；
- **安全转义与按需流式**：通过 `grep` 正则过滤时必须进行严格的 Shell 参数转义，防止命令注入；流式跟踪（`--follow`）必须监听系统中断信号（SIGINT），支持通过 Ctrl+C 优雅早退并清理远端/本地进程。

### 8. 流动性探针与深度审计红线 (Liquidity Probe Redlines)
- **速率预算与节流防 429**：并发请求 L2 订单簿必须遵守官方 1200 请求/分预算上限，标的间微节流（≥100ms），严禁无控突发并发导致 IP 封禁；
- **真实吃单 VWAP 算法同源**：买单滑点必须使用逐档向上吃单的名义价值均价公式 `(VWAP - bestAsk) / bestAsk * 100%`，吃不满或吃穿直接判定为 FAIL，禁止简化为一档粗糙价差；
- **三道硬门禁判定确定性**：价差（≤20bps）、累计名义深度（≥$2000）、吃单滑点（≤0.15%）任一不达标即判定 FAIL，若有 FAIL/ERROR 则命令退出码恒为 1。

### 9. 自动化单测与防空转契约 (Test Coverage & Anti-Vacuum)
- **全包测试覆盖**：`quant-go` 下所有 package（`cmd/xnlh-ctl`、`pkg/config`、`pkg/db`、`pkg/hyperliquid`、`pkg/ops`）必须全部包含物理单元测试文件（`*_test.go`）；
- **杜绝虚假绿灯**：严禁出现 `[no test files]` 门禁半空转；
- **覆盖核心逻辑**：单测必须涵盖配置解析容错、SQLite 只读与 `__FLAT__` 哨兵过滤、HL 统一账户现货 USDC 兜底、L2 深度与滑点算法、CLI 路由与退出码断言；
- **顶层门禁联动**：`code_check.py` 第 12 道门禁 `GO` 必须实时触发全包单测，确保零回归。

### 10. 零私钥应急控盘与断路器熔断红线 (Emergency Control & Breaker Guard)
- **零私钥安全注入**：`trip` / `untrip` 严禁碰触任何以太坊私钥，仅通过受控 SSH 隧道向云端生产数据库 `shadow_state` 写入 `kill_switch_stopped` / `kill_switch_reason` / `stopped_at` 触发引擎级 fail-closed；
- **二次确认强制护栏**：`halt`、`trip`、`untrip` 必须强制携带 `--confirm` 二次确认参数；若未传 `--confirm`，本地必须在发起任何网络请求前直接拦截并返回退出码 1，输出显式警告；
- **只读状态探针**：`status` 支持免确认安全查询云端 `systemd` 服务存活与数据库熔断状态。

### 11. 数据库差分与状态漂移对账红线 (DB Diff & State Drift Audit)
- **纯 DB 层数据对账**：`diff` 严格限定于纯数据库状态对账（表行数、最新权益时差、断路器闩锁、持仓批次、shadow_state 关键参数），严禁介入跨语言物理撮合对账（该职责由 Python `compare_rust_py.py` 独立担当，杜绝自指偏见）；
- **只读零副作用**：两端（本地与云端）查询必须全部以只读模式进行，不得产生任何写操作；
- **确定性判定算法**：对账算法必须解耦为纯函数（`ComputeDiff`），支持独立离线测试；在 `--strict` 模式下，存在数据漂移或显著滞后必须以退出码 1 终止。



### 12. 监控面板无依赖轻量内嵌红线 (Embedded Lightweight Dashboard)
- **纯静态资源内嵌**：前端 HTML、CSS、JS、Manifest、Poster 必须通过 `//go:embed` 完整打包进单二进制，严禁外部静态文件强依赖；
- **大体积媒体防膨胀隔离**：如 `wallpaper.mp4` 等视频素材绝对禁止内嵌进二进制（避免体积膨胀 14MB+），改为通过 HTTP Handler 动态探测外部路径流式提供，缺失时平滑降级；
- **全链路只读（mode=ro）**：所有 15 个核心 REST API 仅连接只读 SQLite 连接，零私钥暴露，杜绝任何写操作；
- **时序单调递增保证**：前端资金曲线 `/api/equity` 必须内存反转为时间升序（oldest first），杜绝折线图逆向反转渲染；
- **生产与本地平滑兼容**：通过 `DASHBOARD_USER` / `DASHBOARD_PASS` 支持安全 Basic Auth 鉴权，支持 `--no-auth` 用于本地离线免密查看。

### 13. 实盘 vs 回测逐笔对账红线 (Live vs Backtest Parity Redlines)
- **杜绝第三套策略实现**：Go 仅作为对账调度与裁决器（`xnlh-ctl compare`），严禁手写第三套开盘突破因子与 SL/TP 状态机，防止策略与风控分叉；
- **权威 Rust 引擎极速驱动**：统一调用底层同源审计过的 `quant-rs/target/release/backtest-cli --json` 生成孪生回测单（执行耗时 < 20ms）；
- **单射匹配防虚假对账**：每笔实盘平仓单至多匹配 1 笔回测单，已被匹配的回测单立即自候选集移出，杜绝单笔回测单被多笔实盘单复用双计；
- **两级容差红线**：时间差 $|\Delta t| \le 120$s、入出场价格滑点 $|\Delta P / P| \le 2.0\%$，任一超标或漏单即判定 `FAIL` 并以非零退出码（1）终止。

---

## 三、构建与依赖约束

1. **纯 Go 驱动，消除 CGO**：
   - 数据库驱动固定为现代纯 Go SQLite 实现（`modernc.org/sqlite v1.33.1`），严禁引入 CGO 编译器依赖；
2. **工具链本地向下兼容**：
   - `go.mod` 保持 `go 1.22` 标准，支持宿主机本地原生 Go（如 `go1.22.2`）通过 `GOTOOLCHAIN=local` 直接构建，严禁在构建期静默拉取外部 Go toolchain；
3. **交付产物单二进制**：
   - 产物编译为单一静态文件 `quant-go/bin/xnlh-ctl`（2026-10-02 实测 10,739,972 B ≈ 10.2 MiB；早期交付记录中的 ~15MB 为当时值），可在主流 Linux/WSL 环境免安装即用。

---

## 四、双轨演进与对账纪律 (Strangler Pattern)

1. **计划级与输出级对账**：
   - 新增功能在接管 Python 脚本前，必须与 Python 现行脚本进行输出级或计划级逐项比对，对账一致后方可宣布成熟；
2. **异构判官保留**：
   - 跨语言物理同源对账（`compare_rust_py.py`、`param_audit.py`）作为第三方独立裁判，永久保留在 Python 侧，Go 模块仅作 DB 层数据对账，防止自指失效。
