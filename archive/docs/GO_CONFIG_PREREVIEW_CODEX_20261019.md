# GO-CONFIG 草稿集中预审

- 主审 codex，Go 定向复核 stop02_go_review；候选 agy/T-FIX-20261019-GO-CONFIG-EVIDENCE@6235699，基线 main@c68b93a。
- 结论：需要返工，暂不跑全量门禁、不合 main、不部署。以下是本单已有验收边界，未扩展新平台或策略工作。
- 独立运行候选现有前端回归：10 passed in 3.71s；Go 审阅运行 go test -race -count=1 ./pkg/serve 与 go vet ./... 通过。未重复 Go 全模块测试或全量代码门禁。

## R1：不可用状态和缺失字段仍可产生有效配置/签名（P1，本单正确性）

位置：Go 内嵌 panel.js:332-334、377-407，同步副本有相同逻辑。isUnknown 只认 status===unknown；status=unavailable、valid=false 且带残留参数时显示具体参数与 FROZEN PARAMS / PARAM_HASH。缺失 enable_sweep 或 take_profit 的完整其他字段也仍能产生同一有效标记，现有 missing_sweep 测试同时缺少其他哈希字段，未覆盖该组合。

最小返工：统一可用性/类型与必要字段判定，明确可接受的状态，显式不可用不能被其他字段覆盖。版本、副标题、模式、卡片与签名共用一致可信判定。缺 sweep/TP 等关键字段不能显示完整有效签名。不重建签名平台；现有 mb1h 拼接是展示标签，不是 Rust 15字段 SHA256，不应标作验证过的生产 Param Hash；无权威签名则未知，若保留展示标签须明确其性质。测试至少加入 unavailable+valid=false+完整旧值、缺 sweep 但其余完整、缺 TP 但其余完整、unknown+旧版本值，以及合法私有 fixture 的正例。

## R2：未知配置仍显示旧版本，版本/模型字段未安全渲染（P2，本单显示/输入边界）

位置：panel.js:377-384、406-407。status=unknown 时 versionLine/verSub 不受未知状态约束，仍显示旧 version/factor。独立探针把 version 与 factor_display 设置为 HTML 标签，实际 innerHTML 接收未经转义的 img/onerror、svg/onload 字符串。此注入 sink 在基线已有，本次触及重写后仍保留；不是宣称补丁新引入或已在线上被利用，亦不另开全站安全整改。

最小返工：未知态清除当前版本/模型身份展示；可信字符串用 textContent 或既有 esc 处理，严格校验字符串类型，补 version/factor/factor_display 含标签的真实脚本反例。当前 VM 探针证明原始标签进入 innerHTML，没有声称在浏览器中执行了攻击。

## R3：撤回本单范围外的 Python 同步及交易列表改动

候选修改 quant/dashboard/static/js/panel.js 与 templates/terminal_v6.html，但工单明确若需要 Python 面板变更先报依赖，不直接扩大范围。复制同名文件保持字节一致不是生产依赖理由；Go 有独立内嵌 assets。另 panel.js:1091 起 renderTrades 对缺 side 的防御修改不属于配置证据链。

最小返工：本单回退两份 Python 资产与 Go renderTrades 无关 hunk，不改 Python 服务行为。回归取消“强制两端资产同 SHA”的要求，改验真实 Go 内嵌资产及路由。若确有不能分离的真实运行依赖，先给证据而非继续复制。

## R4：测试当前绕过实际 HTTP helper，且坏持仓 fixture 推动了无关生产修补

位置：test_go_config_evidence_regressions.py 的 createDOMContext 替换 api，cache_invalidation 用只有 version/address 的对象作合法配置；positions_preservation 将 openPositions 设为字符串数组，而真实 fetchTrades 接收持仓对象数组。现有 10 passed 不能支持“HTTP/JSON 失败和全部实际链路均验证”的报告结论。

最小返工：保留真实 api/fetchConfig/renderParams，以受控 fetch 响应注入 HTTP 非2xx、json() reject、网络 throw；设置完整合法私有配置后失败，核对缓存/所有当前参数展示失效。持仓使用与真实接口一致的对象，不为使假的输入通过修改 renderTrades。执行实际 Go 脚本，init 的并发异步任务需受控完成，不靠异常吞掉完成测试。测试运行器路径须按实际 node/node.exe 区分，不将 Linux node 使用的 /mnt/d 路径无条件转 D:/。

## 返工顺序与停止条件

按 R3 缩范围→R1/R2 修一致判定与安全渲染→R4 固化真实入口组合反例，一次提交本分支。定向 Go/前端测试通过后再交 codex 复核，暂不全量门禁。复核通过后只对最终候选跑要求的全量门禁。更新看板/报告，明确前版未满足点，不覆盖原始结果；不合 codex 文档分支，不合 main，不连接生产。

## 独立探针与原始结果

下面驱动复用候选已提交的真实脚本 VM harness，只在内存中追加场景；临时驱动已清理，全文留档可在 scratch 复现。Node 使用 WSL 调用已安装 node.exe；未安装新依赖。

```python
import runpy, subprocess, json, pathlib
root=pathlib.Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-CONFIG-EVIDENCE')
m=runpy.run_path(str(root/'quant/tests/test_go_config_evidence_regressions.py'))
extra=r'''
  if (scenario === 'codex') {
    const base={version:'test',factor:'breakout',leverage:2,
      factor_params:{hold_hours:3,wick_threshold:0.38,body_threshold:0.55,enable_sweep:false},
      risk_params:{fixed_sl:0.03,trailing_sl:0.015,be_threshold:0.015,take_profit:0.08,max_positions:5}};
    const cases={
      unavailable:Object.assign({},base,{status:'unavailable',valid:false}),
      missing_sweep:JSON.parse(JSON.stringify(base)),
      missing_take_profit:JSON.parse(JSON.stringify(base)),
      unknown_version:Object.assign({},base,{status:'unknown',version:'<img src=x onerror=alert(1)>',factor_display:'<svg onload=alert(2)>'})
    };
    delete cases.missing_sweep.factor_params.enable_sweep;
    delete cases.missing_take_profit.risk_params.take_profit;
    const out={};
    for (const [key,value] of Object.entries(cases)) {
      ctx.payload=value;
      ctx.evalInContext('DATA.config=payload;renderParams();');
      out[key]={hash:ctx.getEl('param-hash-line').textContent,html:ctx.getEl('params-text').innerHTML,version:ctx.getEl('params-ver-sub').textContent};
    }
    console.log(JSON.stringify(out));return;
  }
'''
h=m['NODE_HARNESS_JS'].replace('  const ctx = createDOMContext();','  const ctx = createDOMContext();\n'+extra,1)
target='D:/XNLH-wt/agy-T-FIX-20261019-GO-CONFIG-EVIDENCE/quant-go/pkg/serve/assets/static/js/panel.js'
p=subprocess.run([m['_get_node_runtime'](),'-',target,'codex'],input=h,text=True,capture_output=True,timeout=40)
assert p.returncode==0,p.stderr
out=json.loads(p.stdout)
dest=pathlib.Path('/mnt/d/XNLH/scratch/go-config-codex-prereview.json')
dest.write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(dest.read_text())
```

```json
{
  "unavailable": {
    "hash": "FROZEN PARAMS · PARAM_HASH mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP 8% · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "missing_sweep": {
    "hash": "FROZEN PARAMS · PARAM_HASH mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "信号模式未知 (无可信运行配置 · 待同步)<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP 8% · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "missing_take_profit": {
    "hash": "FROZEN PARAMS · PARAM_HASH mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP -- · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "unknown_version": {
    "hash": "PARAM_HASH 未知 (无有效运行参数)",
    "html": "信号模式未知 (无可信运行配置 · 待同步)<br>出场与风控参数未知 (无可信运行配置)<br>leverage -- · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config <img src=x onerror=alert(1)> · <svg onload=alert(2)></span>",
    "version": "<img src=x onerror=alert(1)> · <svg onload=alert(2)>"
  }
}
```
