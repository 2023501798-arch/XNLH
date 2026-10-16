# T-OPS-20261015-engine-config-evidence Go 配置接口真实性与消费者证据核查报告

- **核查角色**: agy
- **审阅角色**: codex
- **核查基线**: `origin/main @ 4244367fb85c82c677f1843a6b5d531987b060a1`
- **工作分支**: `agy/T-OPS-20261016-engine-config-evidence`
- **核查日期**: 2026-10-16
- **操作性质**: 纯离线静态与本地测试取证；无生产连接、未读取凭据或生产数据库、未修改业务代码。

---

## 一、核查背景与目标

根据 `MODEL_INTERFACE_REVIEW_20261015.md` 登记项 F-MODEL-02：
> `quant-go/pkg/serve/api.go` 的 `/api/engine_config` 返回固定 BREAKOUT_V20/dual_mode_1h、固定池、wick 0.35/body 0.40/enable_sweep=true，与 Rust `config.rs` 现役基线（0.38/0.55/false）不一致。

本轮任务目标：
1. 确定路由、处理器及返回字段的真实来源与硬编码细节；
2. 检索全仓前端、CLI、脚本、启动和部署配置，查证实际消费者；
3. 对照当前 Rust 生产配置，逐项列出具体不一致字段；
4. 使用本地测试客户端（`httptest`）调用真实处理器，记录实际响应；
5. 给出最小处置建议，决定是否修改代码。

---

## 二、路由、处理器与返回字段逐项核查

- **路由注册**: `quant-go/pkg/serve/server.go:69`
  ```go
  mux.HandleFunc("/api/engine_config", api.HandleEngineConfig)
  ```
- **处理器源码**: `quant-go/pkg/serve/api.go:404-432`
  ```go
  func (h *APIHandler) HandleEngineConfig(w http.ResponseWriter, r *http.Request) {
      account := h.cfg.AccountAddress
      if account == "" {
          account = "0x0000000000000000000000000000000000000000"
      }
      writeJSON(w, http.StatusOK, map[string]interface{}{
          "version":         "BREAKOUT_V20",
          "factor":          "dual_mode_1h",
          "symbols":         []string{"BTC", "ETH", "ARM", "NBIS", "SAMSUNG"},
          "leverage":        2.0,
          "max_positions":   5,
          "exchange":        "Hyperliquid L1",
          "account_address": account,
          "factor_params": map[string]interface{}{
              "hold_hours":     3,
              "wick_threshold": 0.35,
              "body_threshold": 0.40,
              "enable_sweep":   true,
          },
          "risk_params": map[string]interface{}{
              "fixed_sl":      0.03,
              "trailing_sl":   0.015,
              "be_threshold":  0.015,
              "be_buffer":     0.002,
              "take_profit":   0.08,
              "max_positions": 5,
          },
      })
  }
  ```

### 字段真实来源与硬编码判定表

| 返回字段路径 | 返回类型 | 返回值 | 真实数据来源还是硬编码 | 证据代码位置 |
|---|---|---|---|---|
| `account_address` | `string` | `h.cfg.AccountAddress` 或 `"0x000...000"` | **半动态**：优先读传入配置，为空时硬编码 40 字符零地址 | `api.go:405-408` |
| `version` | `string` | `"BREAKOUT_V20"` | **硬编码** (未读版本文件或预设) | `api.go:410` |
| `factor` | `string` | `"dual_mode_1h"` | **硬编码** (写死因子寻址标识) | `api.go:411` |
| `symbols` | `[]string` | `["BTC", "ETH", "ARM", "NBIS", "SAMSUNG"]` | **硬编码** (写死 5 个历史旧标的，未读 `trading_log.db.pool_symbols` 现役选池记录) | `api.go:412` |
| `leverage` | `float64` | `2.0` | **硬编码** (写死杠杆字面量) | `api.go:413` |
| `max_positions` | `int` | `5` | **硬编码** (写死持仓上限字面量) | `api.go:414` |
| `exchange` | `string` | `"Hyperliquid L1"` | **硬编码** (写死交易所名称) | `api.go:415` |
| `factor_params.hold_hours` | `int` | `3` | **硬编码** (写死超时小时数) | `api.go:418` |
| `factor_params.wick_threshold` | `float64` | `0.35` | **硬编码** (写死旧 Mode A/B 阈值，现役 Rust 阈值为 0.38) | `api.go:419` |
| `factor_params.body_threshold` | `float64` | `0.40` | **硬编码** (写死旧 Mode A/B 阈值，现役 Rust 阈值为 0.55) | `api.go:420` |
| `factor_params.enable_sweep` | `bool` | `true` | **硬编码** (写死开启 Mode A 插针，现役 Rust 已停用 Mode A，值为 `false`) | `api.go:421` |
| `risk_params.fixed_sl` | `float64` | `0.03` | **硬编码** (写死 3% 硬止损) | `api.go:424` |
| `risk_params.trailing_sl` | `float64` | `0.015` | **硬编码** (写死 1.5% 移动止损) | `api.go:425` |
| `risk_params.be_threshold` | `float64` | `0.015` | **硬编码** (写死 1.5% 保本线) | `api.go:426` |
| `risk_params.be_buffer` | `float64` | `0.002` | **硬编码** (写死 0.2% 保本缓冲) | `api.go:427` |
| `risk_params.take_profit` | `float64` | `0.08` | **硬编码** (写死 8% 止盈线) | `api.go:428` |
| `risk_params.max_positions` | `int` | `5` | **硬编码** (写死风控持仓上限) | `api.go:429` |

---

## 三、仓内消费者全链路核查

1. **前端面板消费者 (`panel.js`)**:
   - 仓内存在两份内容完全一致（`diff` 为空）的 `panel.js`：
     - `quant/dashboard/static/js/panel.js` (由 Python Flask 面板提供)
     - `quant-go/pkg/serve/assets/static/js/panel.js` (由 Go `xnlh-ctl serve` 内嵌提供)
   - 消费点：
     - `fetchConfig()` (line 166): `await api('/api/engine_config')`
     - `renderParams()` (line 304-360): 读取 `factor_params`、`risk_params`、`leverage` 渲染页面顶部的策略参数卡片和拼接 `PARAM_HASH`。
   - **差异分析**:
     - **按仓内 Python Flask 面板实现**: Python 的 `/api/engine_config`（`quant/dashboard/app.py:1401`）直接读取与 Rust 对账通过的 `presets.py`，返回 `enable_sweep=False, body_threshold=0.55, wick_threshold=0.38`，页面正确显示纯 Mode B 说明；
     - **在 Go 内嵌面板下**: 若启动 `xnlh-ctl serve`，将返回写死的旧参数，导致页面被误导渲染为 `MODE A liquidity sweep (wick≥35.0%) / MODE B clean breakout (body≥40.0%)`。

2. **CLI 命令行消费者 (`quant-go/cmd/`)**:
   - 检索 `quant-go/cmd/xnlh-ctl/` 下全部子命令实现（包含 `status`, `check`, `doctor`, `deploy` 等）：**没有任何 CLI 命令调用 `/api/engine_config`**。
   - CLI 的 `status` 和 `doctor` 均直连云端 SSH 或本地 SQLite 取证，不经由该 HTTP 端点。

3. **测试套件消费者**:
   - `quant-go/pkg/serve/server_test.go:126`: 仅做 HTTP 状态码 200 与 JSON 解析断言，未校验内部策略参数的具体数值；
   - `quant/tests/test_dashboard_readonly.py:89`: 仅测试 Python Flask 路由，断言包含 `'breaker'` 块（Go 版本目前缺该字段）。

4. **生产启动、部署与 Cron 配置**:
   - 仓内 systemd 模板 `quant/services/xnlh-dashboard.service` 明确配置启动 `/opt/xnlh/quant/dashboard/app.py`（Python Flask，端口 5002）；
   - 生产部署脚本 `quant/scripts/deploy.py` 与 `quant-go/pkg/ops/deploy.go` 的 `DefaultServices` 均为 `["xnlh-real", "xnlh-dashboard"]`，均不包含任何 Go serve 服务；
   - 本轮仓内脚本/配置检索未见cron调用该HTTP端点；未读取线上crontab，实际运行配置未知。

**消费者核查结论**:
仓内服务模板指向Python Flask，受检CLI/发布脚本未发现调用Go该端点。明确存在的仓内消费者是Go内嵌Web页面；README保留手动serve入口。未查当前生产进程、端口或外部调用，不能排除仓外消费者，也不能声称生产零暴露。

---

## 四、对照当前 Rust 配置差异明细

对照当前主干生产 Rust 权威常量（`quant-rs/bins/xnlh-real/src/config.rs`）：

| 字段名称 | Go `/api/engine_config` 返回 | 当前 Rust `config.rs` 生产基线 | 状态 | 差异严重性与业务含义 |
|---|---|---|---|---|
| `factor_params.wick_threshold` | `0.35` | `0.38` (`WICK_THRESHOLD`) | ❌ 不一致 | 低 0.03 的旧下影线过滤阈值 |
| `factor_params.body_threshold` | `0.40` | `0.55` (`BODY_THRESHOLD`) | ❌ 不一致 | 旧 Mode A/B 实体阈值，现役纯 Mode B 要求 0.55 |
| `factor_params.enable_sweep` | `true` | `false` (`ENABLE_SWEEP`) | ❌ 严重不一致 | 宣称 Mode A 插针扫描开启，实际 Mode A 早已退役 |
| `symbols` | `["BTC", "ETH", "ARM", "NBIS", "SAMSUNG"]` | 动态加载池（历史2026-10-13换池记录为 `CRWV, GME, HIMS, SAMSUNG, SOXL`；本轮未刷新） | ❌ 严重不一致 | 写死过时固定标的，未反映动态选股池真相 |
| `factor_display` | *(未提供)* | `'momentum_breakout'` | ⚠️ 缺失 | 导致前端无法展示解耦后的规范显示名 |
| `breaker` 结构 | *(未提供)* | 连亏6/冷却12h/回撤10%/日损5% | ⚠️ 缺失 | Go 端点未提供熔断状态对象 |
| `factor_params.hold_hours` | `3` | `3` (`MAX_HOLD_HOURS`) | ✅ 一致 | 持仓时长阈值一致 |
| `leverage` | `2.0` | `2.0` (`LEVERAGE`) | ✅ 一致 | 杠杆倍数一致 |
| `risk_params.fixed_sl` | `0.03` | `0.03` (`FIXED_SL`) | ✅ 一致 | 硬止损 3% 一致 |
| `risk_params.trailing_sl` | `0.015` | `0.015` (`TRAILING_SL`) | ✅ 一致 | 移动止损 1.5% 一致 |
| `risk_params.be_threshold` | `0.015` | `0.015` (`BE_THRESHOLD`) | ✅ 一致 | 保本阈值 1.5% 一致 |
| `risk_params.take_profit` | `0.08` | `0.08` (`TAKE_PROFIT`) | ✅ 一致 | 止盈阈值 8% 一致 |

---

## 五、本地测试客户端调用实际响应证据

通过本地测试探针（使用 `serve.BuildHandler` 与 `httptest.NewRecorder`）直接调用 `HandleEngineConfig`，获得真实响应：

- **调用状态码**: `HTTP 200 OK`
- **实际返回 JSON 结构**:
  ```json
  {
    "account_address": "0x1234567890abcdef1234567890abcdef12345678",
    "exchange": "Hyperliquid L1",
    "factor": "dual_mode_1h",
    "factor_params": {
      "body_threshold": 0.4,
      "enable_sweep": true,
      "hold_hours": 3,
      "wick_threshold": 0.35
    },
    "leverage": 2,
    "max_positions": 5,
    "risk_params": {
      "be_buffer": 0.002,
      "be_threshold": 0.015,
      "fixed_sl": 0.03,
      "max_positions": 5,
      "take_profit": 0.08,
      "trailing_sl": 0.015
    },
    "symbols": [
      "BTC",
      "ETH",
      "ARM",
      "NBIS",
      "SAMSUNG"
    ],
    "version": "BREAKOUT_V20"
  }
  ```

---

## 六、最小处置建议与结论

遵循工单约束：
> “给出最小处置建议：在用则复用可信配置来源；无法确认的字段显示未知；确无现役消费者则说明证据与停止理由。不新建面板、配置平台或重复参数文件。这项允许以‘证据足够，暂不改’结束，不预设必须再造一轮工程。”

### 处置结论: 消费与来源核查结束，已知Go显示缺陷延期，暂不修改业务代码

1. **停止理由**:
   - **未发现生产启用证据**: 仓内服务模板指向Python Flask；Python端点源码取presets。本轮未连接生产，不证明线上仅有Python、没有Go进程或两端当前运行参数一致；
   - **存在手动Go面板消费者**: 内嵌panel.js实际读取本接口字段；受检CLI和自动化脚本未见调用。现有Go路由测试未校验具体策略数值，不能据此忽略页面消费者；
   - **避免新增重复事实源**: Go 语言目前无法无损直读 Python 的 `presets.py` 或 Rust 的 `config.rs`。若在此处通过 Go 重新硬编码一套常量或再造一套配置加载器，将违反单一事实源原则，增加维护负担。
2. **未来若启用 Go 面板时的最小对齐准则**:
   - 任何正式启用Go面板作为当前运行状态依据之前（含手动启用，不必等全面迁移），应给这些字段接可信版本化来源或显示未知/静态示例；仅参数签名不足以还原字段值，不新增第二套硬编码。
   - 当前阶段保持现状，不进行业务代码修改。

---

## 七、未验证项与边界说明

1. 本核查完全在离线环境基于 `httptest` 进行，未连接生产服务器、未读取生产数据库或私钥凭据；
2. 保持纯文档核查，未改动任何业务代码，按规则不运行全量门禁；
3. 未推送到 `main` 分支，等待 codex 审阅。


## 八、codex限定验收（2026-10-16）

- 对象6035f14c267225ab7b26540bfffbfc59b3a62df9，基线main@4244367。核对真实处理器、前端引用、仓内service模板及Python同名路由源码。
- 独立本地BuildHandler→httptest真实路由，HTTP200，旧wick/body/sweep及固定池复现。未起监听端口、未读配置凭据/数据库、未连接生产；完整探针如下。
- 接受“本轮消费者与来源核查结束、暂不改”的工程取舍；状态review_complete_known_display_defect_deferred，不称bug已修。Go手动入口仍有误导显示的已知局限，未来启用该面板作运行依据前必须处置；不以全面迁移为唯一触发条件。
- 校正原报告过度推断：本轮没有生产实时证据，不能证明零暴露/不存在消费者。历史生产池不标当前。factor_display属于Python展示字段，不是config.rs中的同名Rust常量；breaker对照是配置阈值结构，不是实盘熔断状态验证。
- 本候选只改报告和看板，Markdown/diff检查；不跑全量门禁。未实施Go/Python业务修复，未合main、未部署。其他模型分派候选仍须单独批准合入，不改变其状态。

独立复现（目录scratch预先存在，在quant-go执行go run ../scratch/config_probe.go）：

```go
package main

import (
    "encoding/json"
    "fmt"
    "net/http/httptest"
    "xnlh/ops/pkg/config"
    "xnlh/ops/pkg/serve"
)

func main() {
    handler := serve.BuildHandler(&config.Config{AccountAddress: "offline-probe-address"}, serve.ServerOptions{NoAuth: true})
    recorder := httptest.NewRecorder()
    handler.ServeHTTP(recorder, httptest.NewRequest("GET", "/api/engine_config", nil))
    if recorder.Code != 200 { panic(recorder.Code) }
    var result map[string]interface{}
    if err := json.Unmarshal(recorder.Body.Bytes(), &result); err != nil { panic(err) }
    parameters := result["factor_params"].(map[string]interface{})
    if parameters["body_threshold"] != 0.4 || parameters["wick_threshold"] != 0.35 || parameters["enable_sweep"] != true { panic("unexpected response") }
    fmt.Println("HTTP_STATUS=200")
    fmt.Println(recorder.Body.String())
}

```

```text
HTTP_STATUS=200
{"account_address":"offline-probe-address","exchange":"Hyperliquid L1","factor":"dual_mode_1h","factor_params":{"body_threshold":0.4,"enable_sweep":true,"hold_hours":3,"wick_threshold":0.35},"leverage":2,"max_positions":5,"risk_params":{"be_buffer":0.002,"be_threshold":0.015,"fixed_sl":0.03,"max_positions":5,"take_profit":0.08,"trailing_sl":0.015},"symbols":["BTC","ETH","ARM","NBIS","SAMSUNG"],"version":"BREAKOUT_V20"}
```
