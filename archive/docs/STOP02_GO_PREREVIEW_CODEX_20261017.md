# STOP02 Go预审与独立反例（codex；2026-10-17）

- 候选：agy/T-FIX-20261017-STOP02-GO @0473aec，基点ac40d8d。
- 结论：需要返工，暂不进入最终门禁/合入，也不开始Rust子项B。核心方向有效，但尚有下列本单范围内的缺口。
- codex独立追踪真实runReconcile/CLI，go-reviewer子agent独立审client完整性及共享调用者；均未操作生产。

## 已验证的基础修复

在独立worktree原样候选，env取消HL私钥/TG配置，执行quant-go目录：

```bash
go test -count=1 ./pkg/ops ./pkg/hyperliquid ./cmd/xnlh-ctl
```

三个包全部通过（ops17.390s、hyperliquid0.050s、CLI0.219s，退出0）。Go reviewer独立go vet ./...通过；staticcheck未安装，没有称其通过。原有仓缺SL反向检查和真实client部分失败透传已落地，不因此将所有保护判据记为完成。

## R1 / P1：必须正向证明触发方向，并保留真实HTTP字段有效性

reconcile.go isQualifyingStopLoss仅排除反向条件，未要求正向条件存在。独立真实runReconcile把TriggerCondition置空、其他条件保持有效，仍is_matched=true、missing_protection=false。未知/空条件不得判有效SL；应明确接受有效below/<=或above/>=形式，非法/矛盾/未解析内容明确拒绝，不只排关键词。

更深一层：client.fetchOrdersForDEX把任意非BUY/B的side默认为SELL。独立复用候选真实httptest→Client→Summary→runReconcile，把原有效订单HTTP side改为NOT_A_SIDE，仍is_matched=true（0.05s，进程退出0）。仅在纯函数验证SELL不能堵住真实数据路径。至少对方向、数量、触发等保护必需字段的解析失败/缺失明确失败或未知，不默认形成有效保护/空仓。

## R2 / P1：缺少归属证据仍显示已跟踪

bestOrd归属分支只有“双方CLOID都非空但不等”才报DIFF。独立反例：本地cloid存在而远端cloid为空；或本地只有sl_px、没有cloid。两者仍is_matched=true，并宣称“受本地跟踪”。

要求：区分有保护证据与已确认引擎归属，缺任一必要凭据不得MATCH/宣称跟踪。归属未知也不能误说实际没有交易所保护。补这两个真实入口反例及JSON/CLI状态断言；是否有保护与本地归属分别处理。

## R3 / P1：0.0001不能同时用作零仓阈值和覆盖容差

独立反例：远端与本地仓位均0.00005、无订单，循环直接跳过，最终is_matched=true且没有ORDER行。另一反例：仓位0.0002、止损数量0.00011，覆盖只有55%，仍MATCH。

最小要求：分开“有效非零持仓”“持仓比对误差”“保护数量覆盖”三种语义。参考现有Rust confirms_owned_stop的非零与数值容差契约，或可追溯资产精度，不拿0.0001的对账差异容差抹掉真实残仓或大比例欠保护。仍保留reduce-only数量充分偏大可覆盖，禁止改真实风控/交易阈值。

主审责任：原工单写沿用既有容差不够精确，未明确其适用范围；此轮明确以上区分，不把规格澄清全部归咎执行者。

## R4 / P2：新增绝对价格阈值导致可接受圆整误报

本地期望240，远端trigger240.1且CLOID/方向/数量正确，差约0.0417%，Go却因绝对差>0.0001报DIFF、missing_protection=true。实际Rust保护判据按相对价格0.1%容差接受，见engine.rs confirms_owned_stop。该绝对价格阈值不是既有Go保护价格契约（此前只展示delta，无此判失败）。

要求：以实际保护价格精度/既有同源契约定义一致的容差，不混用数量阈值；补容差内通过、外失败、多价格尺度反例。价格与期望不一致并不自动等于没有止损，文案/退出语义清楚区分。

## R5 / P2：新增诊断writer并发写竞争

原样候选执行：

```bash
go test -race -count=3 -run TestRunReconcile_HTTPTest_ClientToSummaryToReconcile ./pkg/ops
```

实际退出1，WARNING: DATA RACE；client.go:206 fetchAllPositions和:319 fetchAllOpenTriggerOrders由FetchAccountSummary两个goroutine同时Fprintf到DiagnosticWriter。候选真实集成测试将其设为同一bytes.Buffer，race在bytes.Buffer.Write/grow中确认；测试输出“race detected during execution of test”。默认os.Stderr不据此声称必然崩溃，但新增可注入writer契约确实不安全。

要求：最小串行聚合/同步或实例级安全诊断，保留stderr而不是stdout，避免可变全局污染。不能关闭race或删除覆盖。上述定向race必须通过，必要时对三受影响包跑一次race以验证改动。

## 独立反例结果与可复现方式

反例追加在独立工作树现有reconcile_test.go，复用候选真实reader/私有SQLite和httptest，不改业务。五场景首跑0.22s退出0：empty_condition / missing_remote_cloid / price_only_tracking / tiny_unprotected均is_matched=true、missing_protection=false；rounded_stop_price为false/true。另跑tiny_undercovered为true/false（0.05s），HTTP invalid side为true（0.05s）。这些是错误行为刻画，通过表示复现缺陷，不可原样变成正常回归提交。

在0473aec独立worktree根目录按以下脚本顺序执行（scripts保存在scratch），然后quant-go执行：

```bash
go test -count=1 -v -run '^TestCodexSTOP02RemainingFalseGreen$' ./pkg/ops
go test -count=1 -v -run '^TestCodexSTOP02HTTPInvalidSideFalseGreen$' ./pkg/ops
```

本次probe完成后已恢复原测试文件，只提交本报告与看板，临时脚本清理。不跑全量门禁，不操作生产。

## 交接

agy只在原分支一次修R1–R5，保留既有Go正向/缺保护/不完整/CLI测试，补本报告边界并翻转为正确行为断言；定向、race、gofmt/vet通过后交codex复核，暂不跑code_check --full，不实施Rust子项。候选报告中的工单路径当前未在主干/候选，改成52d25f5的Git对象引用或纳入那一份工单文档，不整条cherry-pick其他审阅历史。

共享account/doctor/probe的既有完整性局限不自动塞入本单；当前只确保真正reconcile读取链路有效。Rust/hl-client/xnlh-real/策略参数不改，不合main、不部署。

### probe_stop02.py

```python
from pathlib import Path
p = Path('quant-go/pkg/ops/reconcile_test.go')
s = p.read_text()
s += r'''

// Codex characterization probes: passing means the candidate still has these bad behaviours.
func TestCodexSTOP02RemainingFalseGreen(t *testing.T) {
    cases := []string{"empty_condition", "missing_remote_cloid", "price_only_tracking", "tiny_unprotected", "rounded_stop_price"}
    for _, name := range cases { t.Run(name, func(t *testing.T) {
        tmp := t.TempDir()
        dbPath := filepath.Join(tmp, "trading_log.db")
        createMockTradingDB(t, dbPath)
        d, err := sql.Open("sqlite", dbPath); if err != nil { t.Fatal(err) }
        if _, err := d.Exec("INSERT INTO shadow_state VALUES ('sl_cloid_NBIS','0xabc123'),('sl_px_NBIS','240')"); err != nil { t.Fatal(err) }
        pos := hyperliquid.OnchainPosition{Symbol:"NBIS", DEX:"", Size:1.27, EntryPx:247.70}
        order := hyperliquid.TriggerOrder{Symbol:"NBIS", DEX:"", Side:"SELL", Size:1.27, OID:8888, Cloid:"0xabc123", TriggerCondition:"Price below 240", TriggerPx:240, LimitPx:238, IsReduceOnly:true}
        orders := []hyperliquid.TriggerOrder{order}
        switch name {
        case "empty_condition": orders[0].TriggerCondition = ""
        case "missing_remote_cloid": orders[0].Cloid = ""
        case "price_only_tracking":
            if _, err := d.Exec("DELETE FROM shadow_state WHERE key='sl_cloid_NBIS'"); err != nil { t.Fatal(err) }
        case "tiny_unprotected":
            pos.Size = 0.00005; orders = nil
            if _, err := d.Exec("UPDATE position_snapshots SET size=?",pos.Size); err != nil { t.Fatal(err) }
        case "rounded_stop_price":
            orders[0].TriggerPx = 240.1
            orders[0].TriggerCondition = "Price below 240.1"
        }
        if err := d.Close(); err != nil { t.Fatal(err) }
        var out, diag bytes.Buffer
        printer := output.NewPrinter(&out,&diag,output.FormatJSON,true,false,false)
        cfg := &config.Config{TradingDBPath:dbPath, AccountAddress:"0xABC"}
        source := fixedAccountSummary{value:&hyperliquid.AccountSummary{AccountValue:789.64,Positions:[]hyperliquid.OnchainPosition{pos},OpenOrders:orders,IsComplete:true}}
        report, err := runReconcile(context.Background(),cfg,printer,source)
        if err != nil { t.Fatal(err) }
        t.Logf("CODEX %s is_matched=%v missing_protection=%v JSON=%s",name,report.IsMatched,report.HasMissingProtection(),out.String())
        if name == "rounded_stop_price" {
            if report.IsMatched || !report.HasMissingProtection() { t.Fatal("expected characterization of false alarm") }
        } else if !report.IsMatched { t.Fatal("expected characterization of remaining false green") }
    }) }
}
'''
p.write_text(s)
```

### probe_http_side.py

```python
from pathlib import Path
p = Path('quant-go/pkg/ops/reconcile_test.go')
s = p.read_text()
original = s[:s.index('// Codex characterization probes')]
body = original[original.index('func TestRunReconcile_HTTPTest_ClientToSummaryToReconcile('):]
body = body.replace('TestRunReconcile_HTTPTest_ClientToSummaryToReconcile', 'TestCodexSTOP02HTTPInvalidSideFalseGreen', 1)
a = body.index('\t// 1. 部分 DEX')
b = body.index('\t// 2. 全部 DEX', a)
body = body[:a] + body[b:]
body = body.replace('"side": "SELL"', '"side": "NOT_A_SIDE"')
body = body.replace('if !report.IsMatched {', 't.Logf("CODEX HTTP invalid side is_matched=%v", report.IsMatched)\n\t\tif !report.IsMatched {')
p.write_text(s + '\n' + body)
```

### extend_probe.py

```python
from pathlib import Path
p = Path('quant-go/pkg/ops/reconcile_test.go')
s = p.read_text().replace('"tiny_unprotected", "rounded_stop_price"', '"tiny_unprotected", "tiny_undercovered", "rounded_stop_price"')
s = s.replace('case "rounded_stop_price":\n', 'case "tiny_undercovered":\n            pos.Size = 0.0002; orders[0].Size = 0.00011\n            if _, err := d.Exec("UPDATE position_snapshots SET size=?",pos.Size); err != nil { t.Fatal(err) }\n        case "rounded_stop_price":\n')
p.write_text(s)
```
