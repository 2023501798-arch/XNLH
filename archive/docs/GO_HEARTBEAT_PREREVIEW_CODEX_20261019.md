# Go 心跳巡检集中预审（codex）

- 候选：agy/T-FIX-20261019-GO-HEARTBEAT@b871c65，基线 origin/main@83a74d6。
- 结论：需要一次集中返工；暂不全量门禁、合main或部署。解耦执行/评估、避免漏项及多行base64传输的方向成立，但仍能复现错误/未知输入被显示正常。
- 独立执行现有 `go test -count=1 -run 'TestCheckHeartbeat|TestRunRemoteCheck' ./pkg/ops` 通过（0.010s）。这只能证明已有断言，不推论下列未覆盖场景。
- 使用Go overlay将临时探针附加到正式check_test.go，直接调用候选真实EvaluateHeartbeatStatus/runRemoteCheckWithRunner；原文件未改。私有离线输入，没有SSH/生产库/凭据或网络调用。驱动与原始输出见附录；JSON留主仓scratch/go-heartbeat-codex-probe.json。

## R1 / P1：旧OK仍掩盖新一轮未完成/未知记录，子串还能把失败行当成功

check.go:660–705 从任意包含[OK]的行取最后一个成功，仅检查后续是否命中错误关键词。只要后续没有已知错误词，仍使用旧OK返回正常。

独立实测：
- 新鲜 `[OK] 2026-10-19 12:59:00` 后追加真实生产格式 `[heartbeat] 监控池 (pool_symbols): [CRWV]`，判定OK。新一轮已经开始但尚未结束，旧成功不证明新一轮成功。
- 旧OK后追加 `UNRECOGNIZED NEW RUN FAILURE`，仍OK。
- 单行 `[FAIL 1] bad state containing [OK] 2026-10-19 13:00:00`，仍OK；因为Contains定位OK后从下一行才查错，连当前FAIL都被略过。

修复要求：成功必须是实际协议的独立完整终态行，不是任意文本子串。先识别最新日志块/终态，明确失败优先；旧OK后未知或未完成的新块至少WARN/未知，不能HEALTHY。合法完整成功与旧失败后新成功须正常恢复；不要仅追加错误关键词掩盖分段缺陷。保持有界tail读取，不新建日志平台。

## R2 / P1：新协议解码/采集失败会被旧HEARTBEAT回退洗白，ReadErr未接线

check.go:501–519 把缺字段、空payload、base64解码错误全折叠为空字符串，再无条件从旧HEARTBEAT取值，且从不传入ReadErr。独立通过真实runRemoteCheckWithRunner注入新协议字段已存在但payload为非法base64或空值，同时旧HEARTBEAT为新鲜OK，两者均显示整体HEALTHY，strict退出0。

远端采集也未传播tail/stat/base64读取错误：tail stderr丢弃，无pipefail/明确采集状态。因而报告“读取失败无条件CRIT”目前只在直接手造ReadErr时成立，真实入口没有该错误输入。

修复要求：区分真正旧协议（新字段缺席）与新协议坏/空数据。新协议解码失败或明确读取失败必须非OK，不能用旧单行兜底；空日志也不能借旧值变正常。采集增加最小明确状态/错误字段并接入ReadErr或等价类型，检测管道各环节错误，错误消息安全传输。保留真正旧响应兼容，不以兼容吞掉已知失败。无须改Rust或cron。

测试同时覆盖纯评估、真实远端入口及实际采集脚本/片段在私有文件上的失败输出；不要仅用一个忽略传入命令的fake runner来声称已验证远端采集。可由runner获取生产真实脚本后在本地受控fixture执行相关片段，禁止连接生产。

## R3 / P2：时间并非严格解析，擅自引入未来60秒容差；分级来源需准确

check.go:722–747 将时间截断19字符，丢弃非法尾部；又将未来≤60秒归零为正常。实测 `[OK] 2026-10-19 13:00:00MALFORMED` 及未来30秒均OK。原工单要求非法/未来时间不能正常，没有批准新增未来容差。

修复要求：按真实Rust成功行完整匹配并校验UTC时间，不截掉未知后缀假装有效；now相等可过、now之前正常、实际未来必须非OK。`runRemoteCheck`当前在SSH前取时，需避免把采集中自然新产生的记录与旧now比较；可在取得响应后读可注入的时钟，不用硬加60秒掩盖时间口径。

仓内CronHeartbeat确实为5分钟，Go权益已有15分钟显示阈值；但这不是Rust权益10分钟阈值，也不自动构成“心跳60分钟严重停更”的现役契约。保留保守非OK状态，15分钟推导要明确是本批显示策略；60分钟没有独立来源时不要冒称既有契约。无需扩大到修改Rust或全系统SLA。

## 证据与测试表述校准

- `TestCheckHeartbeat_LegacyBugReproduction`手写oldItemFail.Level="OK"，属于旧行为说明，不是对旧提交真实入口的红测。不要把常量断言包装成旧实现反例实测；可用旧提交的隔离源码复现，或如实保留静态证据等级。
- 报告“端到端”目前覆盖runRemoteCheckWithRunner到输出，不包含SSH采集脚本实际执行，也不是编译CLI的OS退出码。返回code与操作系统进程退出要分别描述。
- CRIT导致退出1仅在既有Strict=true路径；普通模式仍返回0。不是本批新增问题，不要求顺手改CLI语义，但报告不能省略--strict条件。
- 现有测试captureStdout会改全局os.Stdout，当前未t.Parallel；不要为并发测试引入全局环境/CWD或输出竞争。

## 一次返工与交付

同一分支集中修R1–R3，先固化附录反例与真正旧协议正例；补新成功覆盖旧失败、未知/半块、失败行内含OK、非法/空base64、读取/编码失败、now相等及+1秒、尾部非法字符与采集后时钟。检查JSON汇总和Strict开关，不扩大资金/交易路径。

定向Go单测、race/vet/格式检查通过后，提交原分支交codex复核。暂不全量门禁，不合入codex审阅分支、不合main、不操作生产。报告列真实执行结果、来源与未验证项，不以测试数量代替场景覆盖。

## 附录：完整复现驱动与原始输出

```python
from pathlib import Path
import json
import subprocess

repo = Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-HEARTBEAT')
scratch = Path('/mnt/d/XNLH/scratch')
source = repo / 'quant-go/pkg/ops/check_test.go'
extra = r'''

func TestCodexHeartbeatReviewEdges(t *testing.T) {
    now := time.Date(2026, 10, 19, 13, 0, 0, 0, time.UTC)
    ok := "[OK] " + now.Add(-time.Minute).Format("2006-01-02 15:04:05")
    cases := map[string]string{
        "unfinished_new_run": ok + "\n[heartbeat] 监控池 (pool_symbols): [CRWV]",
        "unknown_after_ok": ok + "\nUNRECOGNIZED NEW RUN FAILURE",
        "inline_ok_in_failure": "[FAIL 1] bad state containing [OK] " + now.Format("2006-01-02 15:04:05"),
        "future_30s": "[OK] " + now.Add(30*time.Second).Format("2006-01-02 15:04:05"),
        "invalid_timestamp_suffix": "[OK] " + now.Format("2006-01-02 15:04:05") + "MALFORMED",
    }
    for name, log := range cases {
        item := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{FileExists:true, MTime:now.Unix(), LogTail:log, Now:now})
        t.Logf("EVAL case=%s level=%s detail=%s", name, item.Level, item.Detail)
    }
    output := buildMockRemoteProbeOutput(true, now.Unix(), ok, now)
    goodEncoded := base64.StdEncoding.EncodeToString([]byte(ok))
    for _, name := range []string{"invalid_new_base64", "empty_new_base64"} {
        replacement := "%%%CORRUPT%%%"
        if name == "empty_new_base64" { replacement = "" }
        bad := strings.Replace(output, "HB_TAIL_B64:"+goodEncoded, "HB_TAIL_B64:"+replacement, 1)
        var code int
        var err error
        rendered := captureStdout(func(){ code,err=runRemoteCheckWithRunner(&config.Config{}, CheckOptions{Strict:true, JSON:true}, &fakeSSHCommandRunner{output:bad}, now) })
        t.Logf("REMOTE case=%s code=%d err=%v healthy=%v",name,code,err,strings.Contains(rendered, `"overall_status": "HEALTHY"`))
    }
}
'''
overlay_source = scratch / 'go_heartbeat_overlay_test.go'
overlay = scratch / 'go_heartbeat_overlay.json'
overlay_source.write_text(source.read_text() + extra)
overlay.write_text(json.dumps({'Replace': {str(source): str(overlay_source)}}))
try:
    proc = subprocess.run(['go','test','-count=1','-overlay',str(overlay),'-run','^TestCodexHeartbeatReviewEdges$','-v','./pkg/ops'],cwd=repo/'quant-go',text=True,capture_output=True,timeout=120)
    receipt = {'candidate':subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip(),'command':proc.args,'returncode':proc.returncode,'stdout':proc.stdout,'stderr':proc.stderr,'extra_test_source':extra}
    (scratch/'go-heartbeat-codex-probe.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    print(proc.stdout)
    print(proc.stderr)
    assert proc.returncode == 0
finally:
    overlay.unlink(missing_ok=True)
    overlay_source.unlink(missing_ok=True)
```

```json
{
  "candidate": "b871c652890404ac9885a801c90b6880c8cc3dc2",
  "command": [
    "go",
    "test",
    "-count=1",
    "-overlay",
    "/mnt/d/XNLH/scratch/go_heartbeat_overlay.json",
    "-run",
    "^TestCodexHeartbeatReviewEdges$",
    "-v",
    "./pkg/ops"
  ],
  "returncode": 0,
  "stdout": "=== RUN   TestCodexHeartbeatReviewEdges\n    check_test.go:490: EVAL case=unfinished_new_run level=OK detail=正常: 2026-10-19 12:59:00 (1.0 分钟前更新)\n    check_test.go:490: EVAL case=unknown_after_ok level=OK detail=正常: 2026-10-19 12:59:00 (1.0 分钟前更新)\n    check_test.go:490: EVAL case=inline_ok_in_failure level=OK detail=正常: 2026-10-19 13:00:00 (0.0 分钟前更新)\n    check_test.go:490: EVAL case=future_30s level=OK detail=正常: 2026-10-19 13:00:30 (0.0 分钟前更新)\n    check_test.go:490: EVAL case=invalid_timestamp_suffix level=OK detail=正常: 2026-10-19 13:00:00 (0.0 分钟前更新)\n    check_test.go:501: REMOTE case=invalid_new_base64 code=0 err=<nil> healthy=true\n    check_test.go:501: REMOTE case=empty_new_base64 code=0 err=<nil> healthy=true\n--- PASS: TestCodexHeartbeatReviewEdges (0.00s)\nPASS\nok  \txnlh/ops/pkg/ops\t0.006s\n",
  "stderr": "",
  "extra_test_source": "\n\nfunc TestCodexHeartbeatReviewEdges(t *testing.T) {\n    now := time.Date(2026, 10, 19, 13, 0, 0, 0, time.UTC)\n    ok := \"[OK] \" + now.Add(-time.Minute).Format(\"2006-01-02 15:04:05\")\n    cases := map[string]string{\n        \"unfinished_new_run\": ok + \"\\n[heartbeat] 监控池 (pool_symbols): [CRWV]\",\n        \"unknown_after_ok\": ok + \"\\nUNRECOGNIZED NEW RUN FAILURE\",\n        \"inline_ok_in_failure\": \"[FAIL 1] bad state containing [OK] \" + now.Format(\"2006-01-02 15:04:05\"),\n        \"future_30s\": \"[OK] \" + now.Add(30*time.Second).Format(\"2006-01-02 15:04:05\"),\n        \"invalid_timestamp_suffix\": \"[OK] \" + now.Format(\"2006-01-02 15:04:05\") + \"MALFORMED\",\n    }\n    for name, log := range cases {\n        item := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{FileExists:true, MTime:now.Unix(), LogTail:log, Now:now})\n        t.Logf(\"EVAL case=%s level=%s detail=%s\", name, item.Level, item.Detail)\n    }\n    output := buildMockRemoteProbeOutput(true, now.Unix(), ok, now)\n    goodEncoded := base64.StdEncoding.EncodeToString([]byte(ok))\n    for _, name := range []string{\"invalid_new_base64\", \"empty_new_base64\"} {\n        replacement := \"%%%CORRUPT%%%\"\n        if name == \"empty_new_base64\" { replacement = \"\" }\n        bad := strings.Replace(output, \"HB_TAIL_B64:\"+goodEncoded, \"HB_TAIL_B64:\"+replacement, 1)\n        var code int\n        var err error\n        rendered := captureStdout(func(){ code,err=runRemoteCheckWithRunner(&config.Config{}, CheckOptions{Strict:true, JSON:true}, &fakeSSHCommandRunner{output:bad}, now) })\n        t.Logf(\"REMOTE case=%s code=%d err=%v healthy=%v\",name,code,err,strings.Contains(rendered, `\"overall_status\": \"HEALTHY\"`))\n    }\n}\n"
}
```
