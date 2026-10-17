# STOP02 Go返工复核（codex；2026-10-17）

- 候选：agy/T-FIX-20261017-STOP02-GO @5fb07bb，基点ac40d8d。
- 结论：R2–R5及原错误side反例已关闭；R1还剩真实HTTP持仓数量解析失败被转为零的假绿，需限定补齐后再进入最终门禁。Rust子项B不在本次实施范围。
- codex独立审reconcile并执行3包race与真实HTTP反例；go-reviewer独立审客户端差分/诊断同步与测试鉴别力。未连接生产、未合main、未部署。

## 已验证

独立worktree原样候选，quant-go目录执行：

```bash
env -u HL_AGENT_PRIVATE_KEY -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID go test -race -count=1 ./pkg/ops ./pkg/hyperliquid ./cmd/xnlh-ctl
```

退出0：ops23.393s，hyperliquid1.135s，CLI3.200s。原小额仓位、欠保护、归属与圆整价边界回归通过；两处诊断写与setter使用相同mutex，原写竞争关闭。没有为通过race删除原HTTP覆盖。go-reviewer另独立vet通过。无全量门禁结果，本轮不重复跑。

## R1剩余 / P1：非法持仓数量仍会被报告为完整空仓

client.go:265–267仍为sz,_:=strconv.ParseFloat(p.Szi,64)；解析失败得到0，随后continue，DEX被当成功完整扫描。这是主干继承的解析缺陷，本次真实取数完整性路径尚未覆盖它，并非新mutex改动引入。前轮R1已要求关键数量解析失败/缺失不得默认成空仓；本轮补足这一具体场景，不扩大为全API清理。

codex真实HTTP→Client→AccountSummary→runReconcile独立复现：仅主DEX返回一个NBIS持仓，szi="not-a-number"；其他DEX均为空，订单均为空。本地私有库写合法__FLAT__完整批次、equity.positions=0，删除SL影子键。结果无错误，is_matched=true、missing_protection=false，报告仅EQUITY MATCH，证明无法判定数量却变成正常空仓。

```text
TestCodexSTOP02HTTPScopedFacts/bad_position_size
CODEX bad_position_size matched=true missing_protection=false
items=[{Category:EQUITY Symbol:USDC Status:MATCH ...}]
PASS; xnlh/ops/pkg/ops 0.073s; exit_code=0
```

该PASS为错误行为刻画，不可原样作为正确回归提交。修复要求：针对实际持仓szi的parse错误、缺失、NaN/Inf明确返回解析错误或失败DEX/未知，使既有完整性路径阻断成功报告；真实0可过滤，有限多/空保留。保留失败上下文与DEX；不读取私钥，不改变下单/风控，不同时重写其他所有API数值处理。

补真实单DEX HTTP反向与正常0、多/空正向；模拟另一DEX成功空结果，确认不稀释掉失败信号。CLI应沿现有unknown/error退出2，stdout不能是成功报告。复用已有接口即可，无需新平台/新状态机。

## 校正一项测试鉴别力

候选reconcile_test.go:1173的HTTPTest_InvalidSide没有按请求DEX过滤，11个DEX都返回同NBIS与OID8888；即使旧版默认SELL，也会因重复OID仅被消费一次而产生缺保护，现有末尾断言仍会通过。应改为仅目标DEX返回仓单、其他DEX空，并以合法A/SELL必须MATCH作正向对照，再让未知/空side失败；证明测试能检出旧逻辑。

codex用这一独立单DEX方案验证当前业务side确实已修：valid_side matched=true；invalid_side matched=false、missing_protection=true；三场景合跑1.27s、退出0。这里是测试证据问题，不把已修好的side重新写成代码缺陷。

主审上一轮只实测了订单side代表用例，没有实测szi到完整性出口的链路；本轮明确补齐，不把漏测责任全推给执行者。现有Account/doctor/probe继承局限继续独立，不扩大本单。

## 本轮停止条件

agy在原分支只处理上述szi错误传播和HTTP fixture鉴别力，保留R2–R5；补反向/正向及CLI语义，go定向/race/gofmt/vet通过后提交推送交codex。暂不跑code_check.py --full，不开始Rust子项，不合main、不部署。不要将本轮复核/过程分支整支cherry-pick回来。

## 独立反例源码

以下脚本在5fb07bb独立worktree根目录执行，仅向现有测试文件追加临时测试。之后quant-go目录执行go test -count=1 -v -run '^TestCodexSTOP02HTTPScopedFacts$' ./pkg/ops。bad_position_size仍是错误刻画，修复后必须改为期望明确错误。临时文件及测试追加已恢复清理，本次只提交报告/看板。

```python
from pathlib import Path
p = Path('quant-go/pkg/ops/reconcile_test.go')
s = p.read_text()
s += r'''

func TestCodexSTOP02HTTPScopedFacts(t *testing.T) {
    for _, mode := range []string{"valid_side", "invalid_side", "bad_position_size"} {
        t.Run(mode,func(t *testing.T) {
            tmp := t.TempDir(); dbPath := filepath.Join(tmp,"trading_log.db")
            createMockTradingDB(t,dbPath)
            d, err := sql.Open("sqlite",dbPath); if err != nil { t.Fatal(err) }
            if _, err := d.Exec("INSERT INTO shadow_state VALUES ('sl_cloid_NBIS','0xabc123'),('sl_px_NBIS','240')"); err != nil { t.Fatal(err) }
            if mode=="bad_position_size" {
                if _,err:=d.Exec("DELETE FROM position_snapshots");err!=nil{t.Fatal(err)}
                if _,err:=d.Exec("INSERT INTO position_snapshots VALUES ('__FLAT__',0,0,0,'2026-09-24T17:00:00Z')");err!=nil{t.Fatal(err)}
                if _,err:=d.Exec("DELETE FROM shadow_state WHERE key LIKE 'sl_%'");err!=nil{t.Fatal(err)}
                if _,err:=d.Exec("UPDATE equity SET positions=0");err!=nil{t.Fatal(err)}
            }
            if err:=d.Close();err!=nil{t.Fatal(err)}
            server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request) {
                var req struct{ Type string `json:"type"`; DEX string `json:"dex"` }
                if err:=json.NewDecoder(r.Body).Decode(&req);err!=nil{t.Error(err);return}
                switch req.Type {
                case "clearinghouseState":
                    positions:=[]any{}
                    if req.DEX=="" {
                        size:="1.27";if mode=="bad_position_size"{size="not-a-number"}
                        positions=append(positions,map[string]any{"position":map[string]any{"coin":"NBIS","szi":size,"entryPx":"247.70","unrealizedPnl":"0","liquidationPx":"180"}})
                    }
                    _=json.NewEncoder(w).Encode(map[string]any{"marginSummary":map[string]string{"accountValue":"789.64","totalMarginUsed":"0"},"withdrawable":"789.64","assetPositions":positions})
                case "frontendOpenOrders":
                    orders:=[]any{}
                    if req.DEX=="" && mode!="bad_position_size" {
                        side:="A";if mode=="invalid_side"{side="NOT_A_SIDE"}
                        orders=append(orders,map[string]any{"coin":"NBIS","oid":8888,"cloid":"0xabc123","side":side,"sz":"1.27","triggerCondition":"Price below 240","triggerPx":"240","limitPx":"238","reduceOnly":true,"orderType":"Stop Market"})
                    }
                    _=json.NewEncoder(w).Encode(orders)
                default:
                    _=json.NewEncoder(w).Encode(map[string]any{"balances":[]any{}})
                }
            }));defer server.Close()
            client:=hyperliquid.NewClientWithBaseURL(server.Client(),server.URL)
            var out,diag bytes.Buffer
            p:=output.NewPrinter(&out,&diag,output.FormatJSON,true,false,false)
            cfg:=&config.Config{TradingDBPath:dbPath,AccountAddress:"0xABC"}
            report,err:=runReconcile(context.Background(),cfg,p,client)
            if err!=nil{t.Fatal(err)}
            t.Logf("CODEX %s matched=%v missing_protection=%v items=%+v",mode,report.IsMatched,report.HasMissingProtection(),report.Items)
            expected:=mode!="invalid_side"
            if report.IsMatched!=expected{t.Fatalf("expected matched=%v",expected)}
        })
    }
}
'''
p.write_text(s)
```
