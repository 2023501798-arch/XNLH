# Go 心跳返工复核（codex）

- 候选：agy/T-FIX-20261019-GO-HEARTBEAT@96ce3fd930861f7d8010e25706c18b4c9571793d；主干83a74d6。
- 结论：前轮严格终态、未知后续块、未来/非法后缀、常见解码失败反例已修；仍有两组接线缺口，集中补齐后再复核。暂不全量、合main或部署。
- 本轮独立运行 `go test -count=1 -run 'TestCheckHeartbeat|TestRunRemoteCheck|TestCodexHeartbeat|TestRemoteHeartbeatBash' ./pkg/ops` 通过，0.041s；不是独立重跑race/全包。git diff --check通过。

## B1 / P2：采集后取时没有接到生产入口

check.go的runRemoteCheck仍传 `time.Now().UTC()` 给runRemoteCheckWithRunner。新增的采集后now分支仅在clockNow.IsZero时触发，生产调用永远非零；报告“生产未注入时在SSH返回后采样”与接线不符。

独立真实入口模拟SSH期间新生成心跳：给与当前成功记录一致的响应，传生产同形态的提前5秒非零clock→strict返回1/未来错误；同响应传zero clock→返回0、无未来错误。不是要求容忍真正未来时间，而是不能拿请求前时刻判断响应中的新记录。

最小修复：生产调用使用真正响应后时钟路径（例如传zero），测试需要固定时钟时显式注入。保留now相等与+1秒反例，补“采集过程中自然产生成功记录”正例，并核对生产wrapper实际调用，不只测未启用的分支。无需修改SSH/时间平台。

## B2 / P1：协议分型未按字段存在性/状态一致性检查，编码失败仍被洗白

### 2a. 新协议仍可降为旧响应或无视异常状态

isNewProtocol按字段值非空判断，而非map键是否存在；HB_MTIME/HB_READ_ERR也未完整参与识别。独立调用真实runRemoteCheckWithRunner，三类输入均strict返回0且整体HEALTHY：

- 所有HB_*键存在但值为空，同时HEARTBEAT为新鲜OK；被当成真正旧协议回退。
- HB_STATUS=UNKNOWN_STATUS、HB_EXISTS=1、有效OK payload；未知采集状态被无条件接受。
- HB_STATUS=EMPTY但含有效OK payload；与“空文件”矛盾的载荷优先被解码，仍正常。

修复：按键存在性识别新协议；仅确实无任何新字段才能走旧兼容。枚举采集状态和必要字段组合，未知/矛盾/残缺明确非OK。错误状态不能由好payload覆盖。旧协议仅HEARTBEAT的正负例继续保留；不要只给本次三个字符串加黑名单。

### 2b. 实际编码管道没有传播失败

生产采集只捕获tail状态，`printf | base64 | tr`依然没有捕获各阶段退出码。独立从候选check.go真实remoteScript字符串提取HB采集片段，仅将日志路径换成私有fixture；PATH注入受控base64：输出旧OK的合法base64后退出13。原始日志实际是旧OK后跟最新FAIL，采集结果却为STATUS=OK、ERR空、payload只剩旧OK，脚本退出0。消费者对这类OK+合法旧记录将正常放行；不能把“输出合法base64”当成编码完整成功。

修复：对完整编码管道传播错误，失败生成明确状态与安全诊断；不要继续消费可能部分成功的payload或旧HEARTBEAT。补tail读取失败、编码器非零（无输出与部分合法输出）、后续管道处理失败场景，验证最终消费者非OK。

正式TestRemoteHeartbeatBashSnippet_LocalFixture当前手写一份bashTemplate，未从生产字符串提取/共用；与报告“提取真实脚本”不符，可能实现改了而测试仍绿。改为从fake runner捕获的生产脚本提取实际片段或复用最小同一构造函数；只更换私有路径/受控命令依赖，不复制待测条件逻辑。不运行包含真实数据库路径的整个远端探针，不连接SSH或生产。

## 证据表述与交付

新增legacyEvaluateHeartbeat依然是测试内重写旧逻辑，不能称从旧提交执行真实入口；其用途可保留，但报告明确为同构说明。当前新实现的正式回归才是实际候选入口。

同一分支一次处理B1/B2及真实采集测试，已有R1–R3反例保持。定向Go/race/vet通过后回交codex；不提前全量、不扩大交易/风控/cron范围，不合codex文档分支。原反例和本轮探针各按实际层级说明，不以“生产接线已修”替代调用点证据。

独立探针使用Go overlay，未修改候选文件；原始JSON保存在主仓scratch/go-heartbeat-codex-recheck.json。完整驱动与输出见下方，临时脚本归档后清理。

## 附录：完整驱动与原始结果

```python
from pathlib import Path
import base64
import json
import os
import subprocess
import tempfile

repo = Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-HEARTBEAT')
scratch = Path('/mnt/d/XNLH/scratch')
source = repo / 'quant-go/pkg/ops/check_test.go'
extra = r'''

func TestCodexHeartbeatRecheckRemaining(t *testing.T) {
    now := time.Now().UTC()
    ok := "[OK] " + now.Format("2006-01-02 15:04:05")
    healthy := buildMockRemoteProbeOutput(true, now.Unix(), ok, now)
    allEmpty := strings.Split(healthy,"\n")
    for i,line := range allEmpty { if strings.HasPrefix(line,"HB_") { allEmpty[i]=strings.SplitN(line,":",2)[0]+":" } }
    cases := map[string]string{
        "unknown_status_with_payload":buildMockRemoteProbeOutputFull(true,"UNKNOWN_STATUS",now.Unix(),"",ok,now),
        "empty_status_with_payload":buildMockRemoteProbeOutputFull(true,"EMPTY",now.Unix(),"",ok,now),
        "empty_new_keys_legacy_ok":strings.Join(allEmpty,"\n"),
    }
    for name,output := range cases {
        var code int; var err error
        rendered:=captureStdout(func(){code,err=runRemoteCheckWithRunner(&config.Config{},CheckOptions{Strict:true,JSON:true},&fakeSSHCommandRunner{output:output},now)})
        t.Logf("PROTOCOL %s code=%d err=%v healthy=%v",name,code,err,strings.Contains(rendered, `"overall_status": "HEALTHY"`))
    }
    for name,clock := range map[string]time.Time{"production_nonzero_clock":now.Add(-5*time.Second),"zero_clock_after_response":{}} {
        var code int; var err error
        rendered:=captureStdout(func(){code,err=runRemoteCheckWithRunner(&config.Config{},CheckOptions{Strict:true,JSON:true},&fakeSSHCommandRunner{output:healthy},clock)})
        t.Logf("CLOCK %s code=%d err=%v future_error=%v",name,code,err,strings.Contains(rendered,"心跳时间来自未来"))
    }
}
'''
overlay_source = scratch/'go_heartbeat_recheck_overlay_test.go'
overlay = scratch/'go_heartbeat_recheck_overlay.json'
overlay_source.write_text(source.read_text()+extra)
overlay.write_text(json.dumps({'Replace':{str(source):str(overlay_source)}}))
results={}
try:
    p=subprocess.run(['go','test','-count=1','-overlay',str(overlay),'-run','^TestCodexHeartbeatRecheckRemaining$','-v','./pkg/ops'],cwd=repo/'quant-go',text=True,capture_output=True,timeout=120)
    assert p.returncode==0, p.stderr
    results['go']={'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'extra_test_source':extra}
    print(p.stdout)
    text=(repo/'quant-go/pkg/ops/check.go').read_text()
    block=text.split('remoteScript := `',1)[1].split('`',1)[0]
    snippet=block[block.index('HB_PATH='):block.index('echo "SVC_REAL:')]
    with tempfile.TemporaryDirectory(dir=scratch,prefix='hb-encoding-') as temp:
        d=Path(temp)
        log=d/'heartbeat.log'
        ok='[OK] 2026-10-19 13:00:00'
        log.write_text(ok+'\n[FAIL 1] latest run failed\n')
        bindir=d/'bin';bindir.mkdir()
        encoder=bindir/'base64'
        encoder.write_text('#!/bin/sh\nprintf "%s" "'+base64.b64encode(ok.encode()).decode()+'"\nexit 13\n')
        encoder.chmod(0o755)
        env=os.environ.copy();env['PATH']=str(bindir)+':'+env['PATH']
        snippet=snippet.replace('/opt/xnlh/data/logs/heartbeat.log',str(log))
        p=subprocess.run(['bash','-c',snippet+'\nprintf "STATUS=%s\\nB64=%s\\nERR=%s\\n" "$HB_STATUS" "$HB_TAIL_B64" "$HB_READ_ERR"'],env=env,text=True,capture_output=True,timeout=10)
        results['actual_collection_encoding_failure']={'stdout':p.stdout,'stderr':p.stderr,'returncode':p.returncode,'decoded_payload':base64.b64decode(p.stdout.split('B64=',1)[1].splitlines()[0]).decode()}
        print(json.dumps(results['actual_collection_encoding_failure'],ensure_ascii=False))
    (scratch/'go-heartbeat-codex-recheck.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
finally:
    overlay.unlink(missing_ok=True);overlay_source.unlink(missing_ok=True)
```

```json
{
  "go": {
    "returncode": 0,
    "stdout": "=== RUN   TestCodexHeartbeatRecheckRemaining\n    check_test.go:862: PROTOCOL unknown_status_with_payload code=0 err=<nil> healthy=true\n    check_test.go:862: PROTOCOL empty_status_with_payload code=0 err=<nil> healthy=true\n    check_test.go:862: PROTOCOL empty_new_keys_legacy_ok code=0 err=<nil> healthy=true\n    check_test.go:867: CLOCK zero_clock_after_response code=0 err=<nil> future_error=false\n    check_test.go:867: CLOCK production_nonzero_clock code=1 err=<nil> future_error=true\n--- PASS: TestCodexHeartbeatRecheckRemaining (0.00s)\nPASS\nok  \txnlh/ops/pkg/ops\t0.006s\n",
    "stderr": "",
    "extra_test_source": "\n\nfunc TestCodexHeartbeatRecheckRemaining(t *testing.T) {\n    now := time.Now().UTC()\n    ok := \"[OK] \" + now.Format(\"2006-01-02 15:04:05\")\n    healthy := buildMockRemoteProbeOutput(true, now.Unix(), ok, now)\n    allEmpty := strings.Split(healthy,\"\\n\")\n    for i,line := range allEmpty { if strings.HasPrefix(line,\"HB_\") { allEmpty[i]=strings.SplitN(line,\":\",2)[0]+\":\" } }\n    cases := map[string]string{\n        \"unknown_status_with_payload\":buildMockRemoteProbeOutputFull(true,\"UNKNOWN_STATUS\",now.Unix(),\"\",ok,now),\n        \"empty_status_with_payload\":buildMockRemoteProbeOutputFull(true,\"EMPTY\",now.Unix(),\"\",ok,now),\n        \"empty_new_keys_legacy_ok\":strings.Join(allEmpty,\"\\n\"),\n    }\n    for name,output := range cases {\n        var code int; var err error\n        rendered:=captureStdout(func(){code,err=runRemoteCheckWithRunner(&config.Config{},CheckOptions{Strict:true,JSON:true},&fakeSSHCommandRunner{output:output},now)})\n        t.Logf(\"PROTOCOL %s code=%d err=%v healthy=%v\",name,code,err,strings.Contains(rendered, `\"overall_status\": \"HEALTHY\"`))\n    }\n    for name,clock := range map[string]time.Time{\"production_nonzero_clock\":now.Add(-5*time.Second),\"zero_clock_after_response\":{}} {\n        var code int; var err error\n        rendered:=captureStdout(func(){code,err=runRemoteCheckWithRunner(&config.Config{},CheckOptions{Strict:true,JSON:true},&fakeSSHCommandRunner{output:healthy},clock)})\n        t.Logf(\"CLOCK %s code=%d err=%v future_error=%v\",name,code,err,strings.Contains(rendered,\"心跳时间来自未来\"))\n    }\n}\n"
  },
  "actual_collection_encoding_failure": {
    "stdout": "STATUS=OK\nB64=W09LXSAyMDI2LTEwLTE5IDEzOjAwOjAw\nERR=\n",
    "stderr": "",
    "returncode": 0,
    "decoded_payload": "[OK] 2026-10-19 13:00:00"
  }
}
```
