# GO-CONFIG 返工复核

- codex；候选 defdcc9afd5a51a79de8ec107894032da7a5e4dc，基线 main@c68b93a。
- 已核实：两份 Python 资产对主干差分为空，renderTrades 无关 hunk 撤回；缺关键字段不显示完整参数，unknown 清除版本；字符串安全转义；展示标签明确非生产权威 Param Hash；测试保留真实 api()/受控 fetch、使用对象持仓 fixture。
- 独立运行前端回归 10 passed in 3.72s，候选 diff --check 与工作树状态检查通过。Go 业务/测试相对6235699未变，复用上轮独立 race/vet 结果，不重跑；本轮未全量门禁、未连接生产。
- 结论：R2–R4 及 R1 既有四反例落实；R1 显式状态字段校验仍有一处遗漏。只修下述尾项，不扩大范围。

## R1 尾项：显式状态字段采用黑名单，未识别状态/类型被当有效（P2）

parseTrustedConfig（Go 内嵌 panel.js:328 起）仅 valid===false 拒绝，status 为字符串时只拒绝六个名称。完整参数加 status=stale、degraded、status=false 或 valid="false"，均实际渲染具体模式、版本、杠杆与完整展示标签。与“非预期响应不当作可信”目标不符；这不是当前 Go 端点已产生这些响应或生产出错的证据，输入为隔离反例。

最小修复：

1. 显式有 valid 字段时必须为布尔 true，否则不可用；不允许字符串/数字被静默忽略。
2. 显式有 status 字段时必须为字符串且属于明确的可用状态白名单（例如 available；记录实际认可值），其他状态/空串/非字符串一律未知。不要继续枚举坏状态黑名单。
3. 兼容确实缺少 status/valid 的既有完整响应可以保留，但必须说明这是完整旧响应兼容，不将显式错误状态也兼容进去。不创建新配置来源、不改 Python。
4. 在真实脚本/真实 fetch 下加入以上四种反例、任意未识别状态与正向可用状态/完整旧响应，断言所有参数卡、副标与展示标签一致失效。合法账户订阅仍独立。

定向通过后提交原分支复核。暂不跑全量门禁；确认该尾项及原反例通过后再对最终候选跑要求的全量。无须改 Go 返回契约、其他业务或新写一批文档；更新看板及简短结果即可。不合 main、不操作生产、不合 codex 文档分支。

## 可复现驱动及原始输出

复用候选真实脚本测试 harness，在内存增加场景；未修改候选业务与测试文件。临时驱动执行后删除，全文如下。

```python
from pathlib import Path
import runpy,subprocess,json
r=Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-CONFIG-EVIDENCE')
m=runpy.run_path(str(r/'quant/tests/test_go_config_evidence_regressions.py'))
h=m['NODE_HARNESS_JS'].replace("unavailable: Object.assign({}, base, { status: 'unavailable', valid: false }),", """unavailable: Object.assign({}, base, { status: 'unavailable', valid: false }),
      stale: Object.assign({}, base, { status: 'stale' }),
      degraded: Object.assign({}, base, { status: 'degraded' }),
      invalid_status_type: Object.assign({}, base, { status: false }),
      invalid_valid_type: Object.assign({}, base, { valid: 'false' }),""")
node=m['_get_node_runtime']()
target=str(r/'quant-go/pkg/serve/assets/static/js/panel.js')
if node.endswith('.exe'):
    target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
p=subprocess.run([node,'-',target,'codex_cases'],input=h,text=True,capture_output=True,timeout=30)
assert p.returncode==0,p.stderr
out=json.loads(p.stdout)
Path('/mnt/d/XNLH/scratch/go-config-codex-recheck.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
for key,value in out.items(): print(key,json.dumps(value,ensure_ascii=False))
```

```json
{
  "unavailable": {
    "hash": "PARAM_HASH 未知 (无有效运行参数)",
    "html": "信号模式未知 (无可信运行配置 · 待同步)<br>出场与风控参数未知 (无可信运行配置)<br>leverage -- · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">运行配置状态: 未知 / 待同步</span>",
    "version": "运行配置未知 (无可信源)"
  },
  "stale": {
    "hash": "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP 8% · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "degraded": {
    "hash": "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP 8% · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "invalid_status_type": {
    "hash": "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP 8% · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "invalid_valid_type": {
    "hash": "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "html": "纯 MODE B clean breakout (body&ge;55%, wick&ge;38%) · Mode A 插针已退役<br>HOLD 3h · dynamic SL 前2根极值±0.3% · hard SL 3% · trailing 1.5% (BE 1.5%) · TP 8% · maxpos 5<br>leverage 2x · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">config test · breakout</span>",
    "version": "test · breakout"
  },
  "missing_sweep": {
    "hash": "PARAM_HASH 未知 (无有效运行参数)",
    "html": "信号模式未知 (无可信运行配置 · 待同步)<br>出场与风控参数未知 (无可信运行配置)<br>leverage -- · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">运行配置状态: 未知 / 待同步</span>",
    "version": "运行配置未知 (无可信源)"
  },
  "missing_take_profit": {
    "hash": "PARAM_HASH 未知 (无有效运行参数)",
    "html": "信号模式未知 (无可信运行配置 · 待同步)<br>出场与风控参数未知 (无可信运行配置)<br>leverage -- · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">运行配置状态: 未知 / 待同步</span>",
    "version": "运行配置未知 (无可信源)"
  },
  "unknown_version": {
    "hash": "PARAM_HASH 未知 (无有效运行参数)",
    "html": "信号模式未知 (无可信运行配置 · 待同步)<br>出场与风控参数未知 (无可信运行配置)<br>leverage -- · SNDK -- / SPCX -- · US entry 14:00-16:59 UTC · EOD 20:00 hard flat<br><span style=\"opacity:.55\">运行配置状态: 未知 / 待同步</span>",
    "version": "运行配置未知 (无可信源)"
  }
}
```
