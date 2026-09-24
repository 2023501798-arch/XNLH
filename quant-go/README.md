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
# 1. 状态健康体检 (耗时 ~30ms, 替代 healthcheck.py)
./bin/xnlh-ctl check                      # 检查本地 SQLite 完整性、断路器、时效
./bin/xnlh-ctl check --remote             # 远程直连云端生产机，核验 3 大常驻服务、断路器与时效
./bin/xnlh-ctl check --strict             # 存在 CRIT 致命项时退出码非零 (门禁使用)
./bin/xnlh-ctl check --json               # JSON 结构输出

# 2. 面包度见顶拐点门禁即时核验 (耗时 < 10ms, 替代 check_breadth.py)
./bin/xnlh-ctl breadth                    # 读取本地数据库判定
./bin/xnlh-ctl breadth --remote           # 读取云端生产机最新判定快照
./bin/xnlh-ctl breadth --json

# 3. 全 11 个 DEX 链上资产与持仓审计 (零私钥, 自适应代理, 替代 audit_hl_account.py)
./bin/xnlh-ctl account
./bin/xnlh-ctl account --json
./bin/xnlh-ctl account --account 0x<ADDR> # 临时覆盖查询地址

# 4. 机动标的秒级穿透探针 (查本地 DB 键值 + 链上真实持仓与挂单)
./bin/xnlh-ctl probe --symbol KORU
./bin/xnlh-ctl probe --symbol BTC

# 5. 最近平仓成交对账 (耗时 ~15ms, 替代 compare_trades.py)
./bin/xnlh-ctl trades --limit 20
./bin/xnlh-ctl trades --json

# 6. 本地 vs 云端生产数据库状态差分比对 (排查数据落后与参数漂移)
./bin/xnlh-ctl diff
./bin/xnlh-ctl diff --strict              # 数据漂移时退出码非零

# 7. 云端生产数据库安全拉取与快照镜像 (防 WAL 撕裂)
./bin/xnlh-ctl sync --db trading --backup # 拉取前备份既有本地库

# 8. L2 订单簿深度与滑点穿透探针 (替代 audit_hl_liquidity.py)
./bin/xnlh-ctl liquidity --symbols ARM,NBIS,SAMSUNG

# 9. 生产远程日志穿透与流式跟踪
./bin/xnlh-ctl logs --service real --lines 50
./bin/xnlh-ctl logs --service real -f

# 10. 云端实盘引擎安全控制 (带 --confirm 护栏)
./bin/xnlh-ctl status                     # 查看服务与断路器当前状态 (免确认)
./bin/xnlh-ctl halt --confirm             # 停止云端实盘撮合引擎 (保留仓位与止损单)
./bin/xnlh-ctl trip --confirm --reason "黑天鹅急跌"  # 注入硬熔断 (停止开仓, 维持出场)
./bin/xnlh-ctl untrip --confirm           # 复位熔断状态

# 11. 极速并发代码发布 (替代 deploy.py)
./bin/xnlh-ctl deploy --dry-run           # 71 项发布清单校验与 MD5 预估
./bin/xnlh-ctl deploy --binary            # 带 Rust release 二进制发布并自动留底

# 12. 轻量无依赖极速监控面板 (替代 Python Flask app.py)
./bin/xnlh-ctl serve --port 8080 --no-auth
```

---

## 三、构建与测试

```bash
# 代码静态检查
go vet ./...

# 单元测试 (全套秒级通过)
go test ./...

# 本地原生纯净构建 (禁止自动下载新 toolchain)
GOTOOLCHAIN=local go build -o bin/xnlh-ctl ./cmd/xnlh-ctl
```
