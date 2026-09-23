---
doc_id: MOD-013
title: Go 外测机动运维与统一管控工具集
type: module
status: active
owner: quant-team
created_utc: 2026-09-23T08:00:00Z
updated_utc: 2026-09-23T08:00:00Z
supersedes: null
related:
  - quant/docs/GO_OPS_CONTRACT.md
  - quant/docs/INDEX.md
---

# Go 外测机动运维与统一管控工具集 (`quant-go`)

> **模块定位**: XNLH 平台三线架构中的外测运维与交互管控层（Ops & Control Tier）  
> **核心产物**: `bin/xnlh-ctl`（单静态二进制，冷启动 < 5ms，零私钥）  
> **设计契约**: 严格遵循 [GO_OPS_CONTRACT.md](../quant/docs/GO_OPS_CONTRACT.md)

---

## 一、目录结构

```text
quant-go/
├── cmd/
│   └── xnlh-ctl/          # 统一命令行入口
│       └── main.go
├── pkg/
│   ├── config/            # 数据路径探测与环境变量/地址解析
│   │   └── paths.go
│   ├── db/                # 纯只读 SQLite 数据访问 (mode=ro)
│   │   └── trading_log.go
│   ├── hyperliquid/       # 零私钥全 DEX 并发只读客户端 (T-25 现货兜底)
│   │   └── client.go
│   └── ops/               # 各运维子命令业务逻辑
│       ├── account.go     # 全 DEX 链上资产与持仓审计
│       ├── check.go       # 毫秒级本地状态与健康体检
│       ├── probe.go       # 单标的机动秒级穿透探针
│       └── trades.go      # 最近平仓成交对账与胜率汇总
├── go.mod                 # 依赖声明 (锁定 modernc.org/sqlite v1.33.1)
├── go.sum
└── README.md
```

---

## 二、子命令快速参考

```bash
# 1. 本地状态健康体检 (耗时 ~30ms, 替代 healthcheck.py 本地段)
./bin/xnlh-ctl check
./bin/xnlh-ctl check --strict    # 存在 CRIT 致命项时退出码非零 (门禁使用)
./bin/xnlh-ctl check --json      # JSON 结构输出

# 2. 全 11 个 DEX 链上资产与持仓审计 (耗时 ~1.1s, 零私钥, 替代 audit_hl_account.py)
./bin/xnlh-ctl account
./bin/xnlh-ctl account --json
./bin/xnlh-ctl account --account 0x<ADDR>  # 临时覆盖查询地址

# 3. 机动标的秒级穿透探针 (查本地 DB 键值 + 链上真实持仓与挂单)
./bin/xnlh-ctl probe --symbol KORU
./bin/xnlh-ctl probe --symbol BTC

# 4. 最近平仓成交对账 (耗时 ~30ms, 替代 compare_trades.py)
./bin/xnlh-ctl trades --limit 20
./bin/xnlh-ctl trades --json
```

---

## 三、构建与测试

```bash
# 代码静态检查
go vet ./...

# 单元测试
go test ./...

# 本地原生纯净构建 (禁止自动下载新 toolchain)
GOTOOLCHAIN=local go build -o bin/xnlh-ctl ./cmd/xnlh-ctl
```
