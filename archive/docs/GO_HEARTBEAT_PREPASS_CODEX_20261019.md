# Go 心跳采集收尾与最终门禁指引（codex）

- 候选 agy/T-FIX-20261019-GO-HEARTBEAT@cc6c9defaed75148686c3199b267020342f8bb5b，主干83a74d6。
- B1、协议键存在性/未知与矛盾状态、base64失败传播及同源片段测试的主要返工已完成。生产wrapper已传zero clock，日志分段、严格时间等前轮改动保留。本轮独立定向 `go test -count=1 -run 'TestCheckHeartbeat|TestRunRemoteCheck|TestCodexHeartbeat|TestRemoteHeartbeatBash' ./pkg/ops` 通过（0.057s）；不重复race/全套pytest。
- 最终门禁前只收尾以下同一编码采集环节。完成定向验证后可直接固定业务SHA跑一次全量，再交codex终验，无需再申请阶段开工；仍不授权合main或生产操作。

## 必须收尾：编码链路保持只读且完整传播失败

### 1. 新增临时文件副作用

HeartbeatRemoteScriptSnippet正常采集时调用mktemp、`base64 2>文件`和rm；因此默认远程check新增服务器文件写入，不再是只读查询。它虽未在本次开发期间实际连接生产，后续一旦使用该入口就会执行这些写入。不能通过“读后立即清理”把写入归类只读，也不能为这个临时文件扩大运维权限。

改为仅内存/进程管道捕获编码结果与错误，无远端临时文件、重定向落盘或rm；避免mktemp失败后固定/tmp路径的回退。保持现有日志文件只读。

### 2. 最后tr处理仍吞掉错误

新代码正确检查base64返回码，但将HB_STATUS先置OK后执行 `printf B64_OUT | tr -d`，未检查最后处理退出码。独立使用真实HeartbeatRemoteScriptSnippet，在私有fixture中注入tr：只输出旧OK对应的合法base64然后退出17。实际日志含旧OK及最新FAIL，采集仍输出HB_STATUS=OK、HB_READ_ERR为空、载荷丢失FAIL；真实消费者对该载荷显示HEALTHY，strict返回0。原始记录scratch/go-heartbeat-codex-finish.json及全文驱动见附录。

收尾时将整个编码/规范化链路的各命令错误纳入同一失败判定，失败清空载荷并明确诊断。可简化为现役Linux工具支持的单行编码，减少额外处理；但不能通过关闭错误检查或只验证base64字符合法来放行部分输出。保留base64部分合法输出后非零与新协议正负例。

定向补：普通成功、编码器非零（空/部分输出）、若保留规范化步骤则该步骤非零（空/部分输出），以及采集不创建任何临时文件的断言。测试继续直接执行生产共用片段，不复制一份条件逻辑。无需改Rust、cron、策略或引入存储/日志平台。

## 最终交付顺序

只处理上述收尾→定向Go/race/vet/格式检查→固定最终业务SHA→一次code_check.py --full。通过Python子进程直接捕获数字退出码，保存原始日志及SHA，保留已有失败轮；记录解释器、数据源、实际Rust后端路径/摘要与skip范围，不另外再跑完整pytest。

若门禁暴露新失败原样报告，不改断言迁就。报告旧逻辑同构辅助函数与真实候选入口证据分开；生产wrapper测试的函数调用与源码接线分别说明。最终业务与测试若再变须按实际影响验证。完成交codex终验后由用户批准合main，部署另行授权；不要合入本codex文档分支。

## 附录：独立探针及原始结果

```python
from pathlib import Path
import json
import subprocess

repo=Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-HEARTBEAT')
scratch=Path('/mnt/d/XNLH/scratch')
source=repo/'quant-go/pkg/ops/check_test.go'
extra=r'''
func TestCodexHeartbeatFinalEncodingEdge(t *testing.T) {
    dir,err:=os.MkdirTemp("/mnt/d/XNLH/scratch","hb-normalise-");if err!=nil{t.Fatal(err)};defer os.RemoveAll(dir)
    now:=time.Now().UTC().Truncate(time.Second)
    old:="[OK] "+now.Format("2006-01-02 15:04:05")
    content:=old+"\n[FAIL 1] latest run failed\n"
    path:=filepath.Join(dir,"heartbeat.log");if err:=os.WriteFile(path,[]byte(content),0600);err!=nil{t.Fatal(err)}
    partial:=base64.StdEncoding.EncodeToString([]byte(old))
    stub:="tr() { printf '%s' '"+partial+"'; return 17; }\n"
    script:=stub+HeartbeatRemoteScriptSnippet(path)+"\nprintf 'HB_STATUS:%s\\nHB_READ_ERR:%s\\nHB_TAIL_B64:%s\\n' \"$HB_STATUS\" \"$HB_READ_ERR\" \"$HB_TAIL_B64\""
    cmd:=exec.Command("bash","-c",script);cmd.Env=append(os.Environ(),"TMPDIR="+dir)
    out,err:=cmd.CombinedOutput();if err!=nil{t.Fatalf("snippet %v %s",err,out)}
    t.Logf("ACTUAL_SNIPPET %s",out)
    fake:=buildMockRemoteProbeOutputFull(true,"OK",now.Unix(),"",old,now)
    var code int
    rendered:=captureStdout(func(){code,_=runRemoteCheckWithRunner(&config.Config{},CheckOptions{Strict:true,JSON:true},&fakeSSHCommandRunner{output:fake},now)})
    t.Logf("CONSUMER partial_valid_payload strict_code=%d healthy=%v",code,strings.Contains(rendered,`"overall_status": "HEALTHY"`))
    item:=EvaluateHeartbeatStatus(HeartbeatEvaluationInput{FileExists:true,MTime:now.Unix(),LogTail:old,Now:now})
    t.Logf("EVALUATOR partial_valid_payload level=%s",item.Level)
}
'''
replacement=scratch/'hb_finish_overlay_test.go'; overlay=scratch/'hb_finish_overlay.json'
replacement.write_text(source.read_text()+extra)
overlay.write_text(json.dumps({'Replace':{str(source):str(replacement)}}))
try:
    p=subprocess.run(['go','test','-count=1','-overlay',str(overlay),'-run','^TestCodexHeartbeatFinalEncodingEdge$','-v','./pkg/ops'],cwd=repo/'quant-go',text=True,capture_output=True,timeout=120)
    result={'candidate':subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip(),'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'extra_test_source':extra}
    (scratch/'go-heartbeat-codex-finish.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(p.stdout,p.stderr)
    assert p.returncode==0
finally:
    replacement.unlink(missing_ok=True);overlay.unlink(missing_ok=True)
```

```json
{
  "candidate": "cc6c9defaed75148686c3199b267020342f8bb5b",
  "returncode": 0,
  "stdout": "=== RUN   TestCodexHeartbeatFinalEncodingEdge\n    check_test.go:962: ACTUAL_SNIPPET HB_STATUS:OK\n        HB_READ_ERR:\n        HB_TAIL_B64:W09LXSAyMDI2LTEwLTE5IDE0OjIxOjE5\n    check_test.go:966: CONSUMER partial_valid_payload strict_code=0 healthy=true\n    check_test.go:968: EVALUATOR partial_valid_payload level=OK\n--- PASS: TestCodexHeartbeatFinalEncodingEdge (0.04s)\nPASS\nok  \txnlh/ops/pkg/ops\t0.046s\n",
  "stderr": "",
  "extra_test_source": "\nfunc TestCodexHeartbeatFinalEncodingEdge(t *testing.T) {\n    dir,err:=os.MkdirTemp(\"/mnt/d/XNLH/scratch\",\"hb-normalise-\");if err!=nil{t.Fatal(err)};defer os.RemoveAll(dir)\n    now:=time.Now().UTC().Truncate(time.Second)\n    old:=\"[OK] \"+now.Format(\"2006-01-02 15:04:05\")\n    content:=old+\"\\n[FAIL 1] latest run failed\\n\"\n    path:=filepath.Join(dir,\"heartbeat.log\");if err:=os.WriteFile(path,[]byte(content),0600);err!=nil{t.Fatal(err)}\n    partial:=base64.StdEncoding.EncodeToString([]byte(old))\n    stub:=\"tr() { printf '%s' '\"+partial+\"'; return 17; }\\n\"\n    script:=stub+HeartbeatRemoteScriptSnippet(path)+\"\\nprintf 'HB_STATUS:%s\\\\nHB_READ_ERR:%s\\\\nHB_TAIL_B64:%s\\\\n' \\\"$HB_STATUS\\\" \\\"$HB_READ_ERR\\\" \\\"$HB_TAIL_B64\\\"\"\n    cmd:=exec.Command(\"bash\",\"-c\",script);cmd.Env=append(os.Environ(),\"TMPDIR=\"+dir)\n    out,err:=cmd.CombinedOutput();if err!=nil{t.Fatalf(\"snippet %v %s\",err,out)}\n    t.Logf(\"ACTUAL_SNIPPET %s\",out)\n    fake:=buildMockRemoteProbeOutputFull(true,\"OK\",now.Unix(),\"\",old,now)\n    var code int\n    rendered:=captureStdout(func(){code,_=runRemoteCheckWithRunner(&config.Config{},CheckOptions{Strict:true,JSON:true},&fakeSSHCommandRunner{output:fake},now)})\n    t.Logf(\"CONSUMER partial_valid_payload strict_code=%d healthy=%v\",code,strings.Contains(rendered,`\"overall_status\": \"HEALTHY\"`))\n    item:=EvaluateHeartbeatStatus(HeartbeatEvaluationInput{FileExists:true,MTime:now.Unix(),LogTail:old,Now:now})\n    t.Logf(\"EVALUATOR partial_valid_payload level=%s\",item.Level)\n}\n"
}
```
