# GO-CONFIG 全量门禁失败裁定与共用页面兼容方案

- codex；受测候选 cba8106ade34d30c321a442125535b35665571b0；原业务分支 agy/T-FIX-20261019-GO-CONFIG-EVIDENCE。
- 结论：不修改/豁免门禁。保留双端共用资产契约，同步两份页面资源并增加Python接口兼容验证，完成后直接运行最终全量门禁；无需再为这次已明确差分先交一次预审。

## 原始失败与归因

独立读取主仓 scratch/code_check_receipt_go_config.json 和 code_check_full_go_config.log：真实退出码1，12/13 PASS，336.32秒monotonic；日志SHA256为9323dc6d12c1c64b98ffd321fc5ba7574529524fa644bb0aba8f1aa9df935af0，实际文件匹配。TESTS 414 passed/5 skipped；GO在静态资源检查处退出，不能声称本次全量里的Go vet/test/build已经执行。此前定向Go结果另存，不混为本次门禁结果。

code_check.py 的 check_go 明确要求 terminal_v6.html、panel.js、panel.css 三对资源同SHA。codex先前R3只依据Go独立嵌入目录提出撤回Python资源，漏查了现役门禁及共用资源维护契约；原工单未覆盖这条依赖，导致本次可避免的失败。R3关于“撤回无关renderTrades修改”继续有效，关于“本单Python资产保持零差分/取消同源要求”由本方案替代。

这属于本单遗漏的共享资产依赖，不是允许为过门禁任意改断言，也不是全系统无缺陷的证明。

## 已完成的独立兼容验证

在一次独立Python进程内禁用dotenv，XNLH_DATA_DIR指向scratch私有临时目录，使用已有test_dashboard_readonly的私有SQLite和认证fixture，调用真实Flask /api/engine_config，再把实际返回JSON交给候选真实panel.js的真实api/fetchConfig/renderParams（受控fetch/DOM，Node）。HTTP200，显示BREAKOUT_V20/momentum_breakout、2x、55%触发阈值与8%止盈；页面标签明确非生产权威PARAM_HASH；额外只读接口调用前后私有数据库文件SHA一致。未使用生产库、真实凭据、联网交易所或改动候选文件。

这是当前Python接口与新共享脚本的限定兼容验证，不是生产已更新、浏览器像素验收或独立配置来源证明。两端资源同步后，Python将同样在配置读取失败时显示未知，这是本次明确接受的页面行为范围；后端接口、策略、风控和数据库路径不变。

## 给 agy 的具体执行范围

1. 在原分支基于cba8106继续，不合codex分支。只将以下两个Go资产复制到对应Python资产：
   - quant-go/pkg/serve/assets/static/js/panel.js → quant/dashboard/static/js/panel.js。
   - quant-go/pkg/serve/assets/templates/terminal_v6.html → quant/dashboard/templates/terminal_v6.html。
   CSS原本一致，不改；不重新带回renderTrades hunk。不修改code_check.py、Python app.py/参数/路径、Go接口、Rust或规则文件。
2. 恢复三对资产的同源断言，并让真实脚本回归覆盖两端脚本（可参数化路径，共用一套case，不重复写两套实现）。补正式私有fixture用例：真实Python接口返回→共享脚本渲染成功；读取失败→未知，旧缓存失效，不改变持仓/资金。避免import测试污染，沿用独立进程与禁dotenv/私有库方案。
3. 定向验证只运行该前端回归及相关Python只读接口测试、三对资产摘要、diff检查；不重复所有Rust/Go定向测试。Python接口后端本身无改动。
4. 定向通过后提交固定新的候选SHA，直接执行一次code_check.py --full，不再等一轮预审。记录真实解释器、数据目录、resolve后的缓存二进制路径/SHA、受测SHA，保留新的go_config_shared_v2日志与数字退出码JSON。旧退出1的日志/收据不覆盖。不单独重跑全套pytest。
5. 若全量失败原样返回；不得改门禁/迁就断言、隐瞒skip或复制另一份参数。若13/13通过，更新看板，追加文档提交推送，交codex最终验收及用户合入审批。
6. 仅追加两份共用资源与必要测试/文档，不新建平台，不搬目录或重写import，不合main，不连接生产/部署/重启。Go/Python资产日后部署单独报批；本次无需重发Rust产物。

## 后端与输入证据边界

本次OPS_PARITY使用缓存ops SHA5974d055cb4a77e8c454d09d0d960169792c0aebea3152581d42fba69cb21934，backtest-cli SHA1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f；它们不是当前部署产物身份或独立干净构建证明。Rust源码本单未变，不因此开新重建任务，下一轮如实记录实际后端。fresh_data通过DATA检查只代表该项输入通过；不把共享软链或整个测试套件称为已证明全程无写。保留原库、输入与跳过项边界。

## 可复现兼容驱动与结果

驱动仅在scratch执行，得出结果后删除，全文保留供复现；不合入业务目录。正式回归由agy按上述范围实现。

```python
import os,sys,runpy,json,subprocess,tempfile,hashlib
from pathlib import Path
import pytest

root=Path('/mnt/d/XNLH')
candidate=Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-GO-CONFIG-EVIDENCE')
with tempfile.TemporaryDirectory(dir=root/'scratch',prefix='go-config-python-compat-') as temp:
    os.environ['PYTHON_DOTENV_DISABLED']='1'
    os.environ['XNLH_DATA_DIR']=temp
    os.environ['HL_MASTER_ADDRESS']='0x1111111111111111111111111111111111111111'
    os.environ['HL_ACCOUNT_ADDRESS']=''
    os.environ['EXCHANGE_TYPE']='hyperliquid'
    sys.path.insert(0,str(candidate))
    sys.path.insert(0,str(candidate/'quant'))
    t=runpy.run_path(str(candidate/'quant/tests/test_dashboard_readonly.py'))
    with pytest.MonkeyPatch.context() as monkey:
        t['test_api_risk_status_and_engine_config_readonly'](Path(temp),monkey)
        app=t['dash_app']
        db=Path(temp)/'trading_log.db'
        before=hashlib.sha256(db.read_bytes()).hexdigest()
        res=app.app.test_client().get('/api/engine_config',headers={'Authorization':'Basic dGVzdF91c2VyOnRlc3RfcGFzcw=='})
        assert res.status_code==200
        payload=res.get_json()
        assert hashlib.sha256(db.read_bytes()).hexdigest()==before
    m=runpy.run_path(str(candidate/'quant/tests/test_go_config_evidence_regressions.py'))
    scenario='''
  if(scenario==='python_actual_response') {
    const payload=PAYLOAD;
    const ctx=await createDOMContext(async()=>({ok:true,json:async()=>payload}));
    console.log(JSON.stringify({
      hash:ctx.getEl('param-hash-line').textContent,
      version:ctx.getEl('params-ver-sub').textContent,
      leverage:ctx.getEl('pos-lev-sub').textContent,
      trigger:ctx.getEl('spec-trigger-rules').textContent,
      exit:ctx.getEl('spec-exit-rules').textContent
    }));return;
  }
'''.replace('PAYLOAD',json.dumps(payload))
    harness=m['NODE_HARNESS_JS'].replace('async function runScenario() {','async function runScenario() {'+scenario,1)
    node=m['_get_node_runtime']()
    target=str(candidate/'quant-go/pkg/serve/assets/static/js/panel.js')
    if node.endswith('.exe'):
        target=subprocess.check_output(['wslpath','-w',target],text=True).strip()
    proc=subprocess.run([node,'-',target,'python_actual_response'],input=harness,text=True,capture_output=True,timeout=30)
    assert proc.returncode==0,proc.stderr
    result=json.loads(proc.stdout)
    assert result['version']=='BREAKOUT_V20 · momentum_breakout',result
    assert result['leverage']=='2x leverage',result
    assert '55%' in result['trigger'] and '8%' in result['exit'],result
    output={'python_route_http':res.status_code,'private_db_unchanged':True,'shared_script_result':result}
    (root/'scratch/go-config-python-compat-codex.json').write_text(json.dumps(output,ensure_ascii=False,indent=2))
    print(json.dumps(output,ensure_ascii=False,indent=2))
```

```json
{
  "python_route_http": 200,
  "private_db_unchanged": true,
  "shared_script_result": {
    "hash": "参数展示标签 (非生产权威PARAM_HASH) · mb1h_h3_w38_b55_sl3_ts15_2x_rb1",
    "version": "BREAKOUT_V20 · momentum_breakout",
    "leverage": "2x leverage",
    "trigger": "顺势放量真突破 (实体 Body≥55% · 停用插针扫荡)",
    "exit": "持仓 3H · 动态SL 前2根极值±0.3% · 硬止损 3% · 止盈 8%"
  }
}
```
