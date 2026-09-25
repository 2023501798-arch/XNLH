---
doc_id: MOD-013
title: Go 外测机动运维与统一管控工具集
type: module
status: active
owner: quant-team
created_utc: 2026-09-23T08:00:00Z
updated_utc: 2026-09-24T14:20:00Z
supersedes: null
related:
  - quant/docs/GO_OPS_CONTRACT.md
  - quant/docs/INDEX.md
---

# Go 外测机动运维与统一管控工具集 (`quant-go`)

> **模块定位**: XNLH 平台三线架构中的外测运维与交互管控层（Ops & Control Tier）  
> **核心产物**: `bin/xnlh-ctl`（单静态二进制，冷启动 < 5ms，零私钥，自适应网络代理）  
> **设计契约**: 严格遵循 [GO_OPS_CONTRACT.md](../quant/docs/GO_OPS_CONTRACT.md)

---

## 一、目录结构

```text
quant-go/
├── cmd/
│   └── xnlh-ctl/          # 统一命令行入口
│       ├── main.go
│       └── main_test.go
├── pkg/
│   ├── config/            # 数据路径探测与环境变量/地址解析
│   │   ├── paths.go
│   │   └── paths_test.go
│   ├── db/                # 纯只读 SQLite 数据访问 (mode=ro)
│   │   ├── trading_log.go
│   │   └── trading_log_test.go
│   ├── hyperliquid/       # 零私钥全 DEX 并发只读客户端 (自适应 10808/7897 代理与 T-25 现货兜底)
│   │   ├── client.go
│   │   └── client_test.go
│   ├── ops/               # 核心运维业务逻辑
│   │   ├── account.go     # 全 DEX 链上资产与持仓审计 (替代 audit_hl_account.py)
│   │   ├── breadth.go     # 面包度门禁即时核验与三要素看板 (替代 check_breadth.py)
│   │   ├── check.go       # 毫秒级本地与云端远程深度体检 (替代 healthcheck.py)
│   │   ├── control.go     # 生产机状态查询、受控拉停与注入断路器熔断
│   │   ├── deploy.go      # 71 项发布清单 100% 同源并发代码部署与断链保护
│   │   ├── diff.go        # 本地 vs 云端生产数据库状态差分对账
│   │   ├── liquidity.go   # L2 订单簿深度与滑点穿透探针 (替代 audit_hl_liquidity.py)
│   │   ├── logs.go        # 生产多服务远程日志穿透与高亮流式跟踪
│   │   ├── probe.go       # 单标的机动秒级穿透探针
│   │   ├── sync.go        # 防 WAL 撕裂云端生产库安全快照拉取与镜像
│   │   └── trades.go      # 最近平仓成交对账与胜率汇总 (替代 compare_trades.py)
│   └── serve/             # 轻量无依赖极速监控面板 (单文件内嵌静态资源, 替代 Python Flask)
│       ├── api.go
│       ├── embed.go
│       ├── server.go
│       └── system.go
├── go.mod                 # 依赖声明 (锁定 modernc.org/sqlite v1.33.1)
├── go.sum
└── README.md
```

---

## 二、子命令快速参考

```bash
# 0. 全局通用选项 (统一规范)
--output <table|json|compact|raw>  # 指定输出格式 (默认: table)
--json                             # --output json 的极简快捷开关
--quiet, -q                        # 静默模式，只在错误时输出或精简输出
--verbose, -v                      # 调试详细输出模式
--no-color                         # 禁用 ANSI 颜色转义符
--timeout <duration>               # 全局命令执行超时 (默认 15s 或命令特化)
--config <file>                    # 指定配置文件路径

# 1. 集中配置与环境变量查看/自检 (pkg/config)
./bin/xnlh-ctl config show         # 显示当前生效配置 (敏感私钥/地址自动脱敏掩码)
./bin/xnlh-ctl config check        # 自检核心数据目录、云端 Host、API 与代理链路健康度

# 2. 全系统自动综合诊断 (替代逐项手工排查)
./bin/xnlh-ctl doctor              # 全维度一键探测本地DB、网络代理、HL API、全 DEX 账户、云端 SSH、实盘引擎状态

# 3. 链上事实 vs 本地 SQLite 纯只读同源对账 (reconcile)
./bin/xnlh-ctl reconcile           # 对账总资产 (Equity)、实时持仓 (Positions)、挂单 (Orders)，标出 MATCH/DIFF/MISSING

# 4. 状态健康体检 (耗时 ~30ms, 替代 healthcheck.py)
./bin/xnlh-ctl check               # 检查本地 SQLite 完整性、断路器、时效
./bin/xnlh-ctl check --remote      # 远程单次 SSH 复合探测云端磁盘、内存、开机时长、服务健康、最新成交

# 5. 全 11 个 DEX 链上资产与持仓审计 (零私钥, 自适应代理, 替代 audit_hl_account.py)
./bin/xnlh-ctl account             # 账户资产与持仓总览
./bin/xnlh-ctl account positions   # 活跃持仓列表 (杠杆、未结盈亏、开仓/标记价、清算价)
./bin/xnlh-ctl account orders      # 当前有效条件触发挂单与限价单
./bin/xnlh-ctl account fills       # 链上历史成交流水明细 (包含撮合类型、手续费、时间)
./bin/xnlh-ctl account --watch     # 流式每 3 秒刷新看板

# 6. SQLite 生产数据库只读诊断工具箱 (db)
./bin/xnlh-ctl db freshness        # 核心业务表数据新鲜度看板 (动态列自适应、自动标记 STALE)
./bin/xnlh-ctl db stats            # 数据库磁盘物理体积与总记录数统计
./bin/xnlh-ctl db tables           # 查指定库的数据表结构与行数分布 (默认 trading)
./bin/xnlh-ctl db integrity        # 生产 SQLite 快速完整性校验 (PRAGMA quick_check)

# 7. 面包度见顶拐点门禁即时核验 (耗时 < 10ms, 替代 check_breadth.py)
./bin/xnlh-ctl breadth             # 读取本地数据库判定
./bin/xnlh-ctl breadth --remote    # 读取云端生产机最新判定快照

# 8. 机动标的秒级穿透探针 (查本地 DB 键值 + 链上真实持仓与挂单)
./bin/xnlh-ctl probe --symbol KORU
./bin/xnlh-ctl probe --symbol BTC

# 9. 最近平仓成交对账 (耗时 ~15ms, 替代 compare_trades.py)
./bin/xnlh-ctl trades --limit 20

# 10. 本地 vs 云端生产数据库状态差分比对 (排查数据落后与参数漂移)
./bin/xnlh-ctl diff
./bin/xnlh-ctl diff --strict       # 数据漂移时退出码非零

# 11. 云端生产数据库安全拉取与快照镜像 (防 WAL 撕裂)
./bin/xnlh-ctl sync --db trading --backup # 拉取前备份既有本地库

# 12. L2 订单簿深度与滑点穿透探针 (替代 audit_hl_liquidity.py)
./bin/xnlh-ctl liquidity --symbols ARM,NBIS,SAMSUNG

# 13. 生产远程日志穿透与流式跟踪
./bin/xnlh-ctl logs --service real --lines 50
./bin/xnlh-ctl logs --service real -f

# 14. 云端实盘引擎安全控制 (带 --confirm 护栏)
./bin/xnlh-ctl status              # 查看服务与断路器当前状态 (免确认)
./bin/xnlh-ctl halt --confirm      # 停止云端实盘撮合引擎 (保留仓位与止损单)
./bin/xnlh-ctl trip --confirm --reason "黑天鹅急跌"  # 注入硬熔断 (停止开仓, 维持出场)
./bin/xnlh-ctl untrip --confirm    # 复位熔断状态

# 15. 极速并发代码发布 (替代 deploy.py)
./bin/xnlh-ctl deploy --dry-run    # 71 项发布清单校验与 MD5 预估
./bin/xnlh-ctl deploy --binary     # 带 Rust release 二进制发布并自动留底

# 16. 轻量无依赖极速监控面板 (替代 Python Flask app.py)
./bin/xnlh-ctl serve --port 8080 --no-auth
```

---

## 三、构建与测试

```bash
# 静态检查
go vet ./...

# 单元测试 (全套秒级通过)
go test ./...

# 本地原生确定性可复现构建 (禁止自动下载新 toolchain, 剥离 VCS 与符号表实现跨环境同源可复现)
GOTOOLCHAIN=local go build -buildvcs=false -trimpath -ldflags="-s -w" -o bin/xnlh-ctl ./cmd/xnlh-ctl
```
