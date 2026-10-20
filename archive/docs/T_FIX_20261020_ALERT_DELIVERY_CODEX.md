# 2026-10-20 告警发送与状态重载核查（codex）

任务 T-FIX-20261020-ALERT-DELIVERY，分支 `codex/T-FIX-20261020-alert-delivery`，基于远程主干0193871309a16e2acaf5fdcc872513355dfc6bda。用户明确要求本批由codex直接推进。仅离线私有数据/回环HTTP测试；未连接生产、未读.env/真实凭据、未发送真实消息，不改变任何实盘交易/风控/策略参数。

## 已证实的两项问题及最小修复

| 问题 | 原实现触发与证据 | 本批修复 |
|---|---|---|
| P1：网络失败日志可包含机器人令牌 | `send_telegram`将reqwest错误直接格式化；Bot API令牌位于请求URL。以纯假令牌和127.0.0.1:0连接失败复现，错误字符串含完整`/bot123456:LOCAL_ONLY_SENTINEL/sendMessage`。不表示核查到生产日志实际暴露或真实令牌泄漏 | 保留固定生产API地址及公开bool接口，私有共享HTTP实现返回Result；诊断格式化前`without_url()`，不输出请求URL或响应正文 |
| P1：异常文本可能破坏HTML告警 | 故障标的`<BAD&symbol>`经真实heartbeat状态机进入通知正文，原输出未转义；反例断言失败。Telegram HTML模式要求动态文本中的`< > &`转成实体，不能作为标签解释 | 只转义heartbeat异常条目与每日报平安中的动态标的串，保留原`<b>`等受控模板标记，不更改原始诊断/日志 |

协议依据：[Telegram Bot API HTML style](https://core.telegram.org/bots/api#html-style)；成功判断依据[Bot API请求/回执](https://core.telegram.org/bots/api#making-requests)。HTML拒绝风险由真实生成正文和官方契约共同确认，未冒称向真实Telegram发送过坏消息。

`send_telegram`的调用者包含breadth翻转、report/signals/preflight及rotation通知等；私有HTTP实现共用且URL仍由原函数固定构造，没有新增环境变量或外部可配置发送目标。返回约定继续是HTTP成功且JSON `ok`严格为true；不改这些调用者的失败处置策略。HTML转义只限本批heartbeat模板，没有改写其他模块消息。

## 核查后保留的既有行为

- 连续3次失败及900秒冷却不变，发送失败不推进`last_alert`，后续符合条件的cron调用可重试；不在一个调用内新增自动POST重试，避免不确定确认时立即重复发送。
- 200/`ok:false`、非布尔`ok`、缺字段、坏JSON、429、500、连接错误、10秒超时均不能算API确认成功；只有确认成功后才更新冷却时间。
- 私有数据经真实`run_heartbeat_internal`和共享HTTP实现：429→200/false→坏JSON→200/true，逐次从磁盘重载，失败保留旧`last_alert`、计数持续增长；成功后的下一轮被既有冷却拦截。不是手写一套状态机代替真实入口。
- 健康后计数清零、`last_ok`前进；日报发送失败不写`last_daily_ping`，随后可补发。当天日报已确认后再恢复，当前没有独立恢复消息，本批用反例固定这个既有行为，没有擅自增加恢复通知策略。
- 发送成功仅表示API回执确认，不代表人已阅读；超时仍可能存在对端收到但本地未取得回执的情况。本批不声称exactly-once投递、真实网络送达或手机提醒已验收。

## 验证记录与边界

新增6项正式单测，其中HTTP回执表覆盖8组返回；全部端点绑定127.0.0.1随机端口，测试客户端禁用代理，纯假chat/token，不执行load_dotenv，不设置全局测试环境变量。状态夹具在本worktree的scratch下独立创建，Drop清理。

首次反例两项均失败：令牌诊断未脱敏、动态HTML未转义。完整日志留主仓`scratch/alert-delivery-20261020/red.log`。当次shell包装器误将PowerShell的`$?`展开为True，包装命令额外报整数错误，因此**不把该包装器退出码当成cargo直接收据**；两项失败事实由未修改的cargo日志及基线源码核对。后续正式验证使用Python直接捕获子进程数字退出码。

定向新增用例6通过。首轮整包因未提供CLI可执行文件而失败，随后构建并显式指定本次固定release产物，旧CLI测试通过。并发整包中新状态测试曾出现读回计数/日报状态不一致；夹具改为进程内原子序号加时间戳、独占create_dir，不放宽状态断言，并补保存/重载相等断言。调整后heartbeat15项及ops整包92项通过；历史失败原因不能单凭后续通过归为已证实目录碰撞，生产状态文件故障亦未据此证实。最终重复验证、clippy/fmt及全量收据在后续补记。

本批只有heartbeat.rs的消息格式/诊断和正式测试有业务差分；不改HeartbeatState结构、JSON格式、阈值、重试节拍、告警恢复策略、生产调度或其他执行链路。部署和主干合入均需后续用户批准。

## 自审范围

按Rust评审技能核对C-10告警失败可见性与敏感信息边界；生产URL构造/超时/HTML模式/bool兼容不变。未修改资金/数量/订单幂等/信号/出场/参数常量，因此不新增交易域类型或策略改造。旧调用者无需接口迁移。共用HTTP实现提取只为真实回环测试注入，不对生产公开该注入点。

尚未完成：实际生产Telegram发送、故障到手机的端到端验收、真实进程崩溃点的投递一致性、独立环境构建。后续已补20次真实CLI进程重新启动核验（见末节），不冒称做过OS杀进程或生产断网。Q1/L3等旧证据缺口、恢复通知/独立看门狗方向不因本单勾完成。


## 最终候选验证（2026-10-20 09:04:04 UTC）

- 业务与正式测试固定在`69b66a195305d7c4dcf71ae95b11d99dd4b3cab0`；门禁开始前HEAD一致、git diff/status均空。之后只追加本报告和看板文字，不改已测Rust源码。
- Rust ops整包92 passed（含本次6项新增），真实CLI子进程用本次固定产物；新增用例除10秒超时项外再独立重复两轮，各5通过。clippy `-p xnlh-ops -- -D warnings`与`cargo fmt -p xnlh-ops --check`通过。
- 最终全量仅一次：`/home/man_shan_ji/xnlh-venv/bin/python quant/scripts/code_check.py --full`，13/13 PASS，直接数字`proc_returncode=0`，单调耗时345.847秒。TESTS 424 passed/6 skipped；PARITY_CONTRACT 2 passed/20 deselected；INTEGRATION 6 PASS/0FAIL；RUST_PARITY 0discrepancies；RUST_CONTRACT 实盘ERROR0/WARN16；OPS_PARITY/Go及文档审计通过。不把这些摘要当成策略盈利或实盘自然事件验收。
- 原始日志`scratch/alert-delivery-20261020/full-gate.log` SHA256 `0f5712caa0c906c52ba0bd2fe26efe02ae68ea6e47f284968ee3c4249cd0dea5`；独立JSON收据`full-gate.json`含命令/cwd/输入/时间/真实返回码，未编辑日志、未通过shell变量拼接退出码。
- 6项跳过使用原节点单独复核（未重跑整套pytest）：3个test_engine_fixes_20260816旧环境依赖、2个双端renderRisk因Node缺失、1个xnlh-real release缺失的dry-run。保留对应未验证范围；skip原始输出如下，不以其退出0冒称6项测试通过。

```text
ssssss                                                                   [100%]
=========================== short test summary info ============================
SKIPPED [1] quant/tests/test_engine_fixes_20260816.py:187: 环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x
SKIPPED [1] quant/tests/test_engine_fixes_20260816.py:322: 环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x
SKIPPED [1] quant/tests/test_engine_fixes_20260816.py:431: 环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x
SKIPPED [2] quant/tests/test_system_audit_remaining.py:255: Node unavailable: frontend behaviour not verified in this environment
SKIPPED [1] quant/tests/test_system_audit_remaining.py:338: fresh release binary unavailable; smoke not verified
6 skipped in 2.45s
```

### 输入和后端绑定

全量使用本worktree scratch内的私有SQLite backup，不链接共享行情原件供测试写入；hyperliquid_1h逻辑名仅指向该私有alpha。测试前后源数据库3份主文件摘要均未变（不将此表述成所有缓存/旁文件无副作用）。两份实际Rust后端亦复制到本工作树私有target并逐字节固定，避免共享缓存被其他构建覆盖。

```json
{
  "inputs": {
    "sources": [
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
        "sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/full-gate-data/alpha_os.db",
        "private_sha256": "b0a08258cc85df1a334c0f5c65a773d6680a632875261f255aed39f7b5ab5700"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
        "sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/full-gate-data/universe.db",
        "private_sha256": "ca9f3688bb373751b7fb475284559497b6fb98e48906ca0ed5ecb309136d0c0b"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
        "sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/full-gate-data/trading_log.db",
        "private_sha256": "b52e85538f696f1a7b86be68df92ac9a4438b1298a7fe43146ceae49391c8c21"
      }
    ],
    "private_data_dir": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/full-gate-data",
    "backends": [
      {
        "name": "xnlh-ops",
        "source": "/mnt/d/XNLH/scratch/alert-delivery-20261020/xnlh-ops",
        "resolved": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/gate-target/release/xnlh-ops",
        "sha256": "38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33"
      },
      {
        "name": "backtest-cli",
        "source": "/home/man_shan_ji/.cargo_target_cache/xnlh/release/backtest-cli",
        "resolved": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/gate-target/release/backtest-cli",
        "sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f"
      }
    ],
    "wiring": [
      "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/data",
      "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/quant/universe/universe.db",
      "/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/quant-rs/target"
    ]
  },
  "environment": {
    "python": {
      "path": "/home/man_shan_ji/xnlh-venv/bin/python",
      "sha256": "e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f"
    },
    "installed_quant_rs": {
      "path": "/home/man_shan_ji/xnlh-venv/lib/python3.12/site-packages/quant_rs/__init__.py",
      "sha256": "36ba6e16646d8762c8c8a21de7bda76eea660575ff2158a6500fd6357bc16e52"
    },
    "source_inputs_unchanged": {
      "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db": true,
      "/mnt/d/XNLH/scratch/fresh_data/universe.db": true,
      "/mnt/d/XNLH/scratch/fresh_data/trading_log.db": true
    },
    "backends_unchanged": {
      "xnlh-ops": true,
      "backtest-cli": true
    }
  }
}
```

新ops release来自本业务源码，`38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33`；backtest-cli/PyO3沿用已装后端并记录实物指纹，不冒称本批独立干净重建或L3完成。测试及全量未连接生产；共用源码正常调用仍使用固定Telegram地址，但所有本批HTTP测试只连回环fake服务。

### 真实进程重载补证

私有NVDA空数据夹具中连续启动20个真实CLI进程，每次执行`xnlh-ops heartbeat --data-dir <private>`，业务数据故障按原契约返回1；逐次读取真实`real_heartbeat_state.json`确认fail_count严格1→20，last_alert始终0。通知变量显式空，故没有外发，也未读取.env。这是正常退出后的进程重启证据，不是发送后崩溃窗口、手机送达或生产断网演练。

原并发夹具不一致保留为未完成根因归因的历史记录；新增独占目录/保存重载断言、最终整包/两次重复和20个独立进程均未再现，不据此立生产缺陷结论或放宽断言。恢复通知仍是既有能力缺口，未在本批实现。

### 收尾与自审结论

两项已证实问题的代码路径已修，旧冷却/成功确认/下一轮重试/日报规则保持；同一文件中测试注入的URL函数是私有实现，未新增生产可配置endpoint。错误输出只携带状态或去除URL的reqwest错误，不回显响应正文。原HTTP回执判断及调用者bool兼容保留。

仓内只改heartbeat.rs、任务看板和本归档报告；临时脚本全文归档后删除、私有接线及测试数据清理，固定ops与验证收据留主仓scratch供后续审阅。当前候选待用户后续批准合入，未改main、未部署；本日已问过文档合入，不再次主动催批。没有为新增恢复通知/监控平台立额外工程单。

## 临时执行脚本归档

### prepare_alert_gate.py

```python
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

repo=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery')
out=Path('/mnt/d/XNLH/scratch/alert-delivery-20261020')
data=repo/'scratch/full-gate-data'
target=repo/'scratch/gate-target/release'
data.mkdir(parents=True,exist_ok=False)
target.mkdir(parents=True,exist_ok=False)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
records=[]
sources=Path('/mnt/d/XNLH/scratch/fresh_data')
for name in ('alpha_os.db','universe.db','trading_log.db'):
    src=sources/name
    before=sha(src)
    source=sqlite3.connect(src.as_uri()+'?mode=ro',uri=True)
    dest=sqlite3.connect(str(data/name))
    try:source.backup(dest)
    finally:dest.close();source.close()
    assert sha(src)==before
    records.append({'source':str(src),'sha256':before,'private_copy':str(data/name),'private_sha256':sha(data/name)})
(data/'hyperliquid_1h.db').symlink_to('alpha_os.db')
for path,destination in ((repo/'data',data),(repo/'quant/universe/universe.db',data/'universe.db'),(repo/'quant-rs/target',target.parent)):
    assert not path.exists() and not path.is_symlink(),str(path)
    path.symlink_to(destination)
bins=[]
for name,src in [('xnlh-ops',out/'xnlh-ops'),('backtest-cli',Path('/home/man_shan_ji/.cargo_target_cache/xnlh/release/backtest-cli'))]:
    assert src.is_file(),str(src)
    dst=target/name
    shutil.copy2(src,dst)
    assert sha(src)==sha(dst)
    bins.append({'name':name,'source':str(src),'resolved':str(dst),'sha256':sha(dst)})
record={'sources':records,'private_data_dir':str(data),'backends':bins,'wiring':[str(repo/'data'),str(repo/'quant/universe/universe.db'),str(repo/'quant-rs/target')]}
(out/'gate-inputs.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
```

### run_alert_validation.py

```python
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery')
OUT=Path('/mnt/d/XNLH/scratch/alert-delivery-20261020')
INPUTS=json.loads((OUT/'gate-inputs.json').read_text())
SOURCE='69b66a195305d7c4dcf71ae95b11d99dd4b3cab0'
def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()
assert git('rev-parse','HEAD')==SOURCE
assert git('diff',SOURCE)=='', 'Tracked files changed after candidate commit'
assert git('status','--porcelain')=='', 'Worktree must be clean before validation'
env=os.environ.copy()
for name in list(env):
    if any(mark in name.upper() for mark in ('TOKEN','SECRET','API_KEY','PRIVATE_KEY','PASSWORD')) or name.startswith(('HL_','BINANCE_')):
        env.pop(name,None)
env.update({'TELEGRAM_BOT_TOKEN':'','TELEGRAM_CHAT_ID':'','XNLH_DATA_DIR':INPUTS['private_data_dir'],
    'PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1',
    'XNLH_OPS_BIN':str(OUT/'xnlh-ops'),'CARGO_TARGET_DIR':'/home/man_shan_ji/.cargo_target_cache/xnlh'})
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def execute(label,args,timeout):
    log=OUT/(label+'.log')
    receipt=OUT/(label+'.json')
    assert not log.exists() and not receipt.exists(),label
    start=datetime.now(timezone.utc).isoformat(); clock=time.monotonic()
    with log.open('xb') as stream:
        proc=subprocess.Popen(args,cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT)
        try: code=proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.terminate();proc.wait(timeout=15)
            raise
    data={'label':label,'source_sha':SOURCE,'tracked_diff_empty':git('diff',SOURCE)=='','command':args,'cwd':str(ROOT),
        'started_utc':start,'finished_utc':datetime.now(timezone.utc).isoformat(),'monotonic_seconds':round(time.monotonic()-clock,3),
        'proc_returncode':code,'log':str(log),'log_sha256':sha(log),'inputs':INPUTS}
    receipt.write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({'label':label,'proc_returncode':code,'seconds':data['monotonic_seconds'],'sha':data['log_sha256']}),flush=True)
    if code:
        print(log.read_text(errors='replace')[-10000:]);sys.exit(code)

if sys.argv[1]=='rust':
    cargo=['cargo','test','--manifest-path','quant-rs/Cargo.toml','-p','xnlh-ops','--bin','xnlh-ops']
    execute('ops-tests-final',cargo,180)
    for repeat in (1,2):
        execute(f'delivery-repeat-{repeat}',cargo+['test_delivery_','--','--skip','test_delivery_http_timeout_is_failure'],90)
    execute('clippy-final',['cargo','clippy','--manifest-path','quant-rs/Cargo.toml','-p','xnlh-ops','--','-D','warnings'],180)
    execute('fmt-final',['cargo','fmt','--manifest-path','quant-rs/Cargo.toml','-p','xnlh-ops','--check'],60)
elif sys.argv[1]=='gate':
    execute('full-gate',['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/code_check.py','--full'],1800)
    spec=importlib.util.find_spec('quant_rs')
    fingerprint={'python':{'path':sys.executable,'sha256':sha(Path(sys.executable).resolve())},
        'installed_quant_rs':None if spec is None else {'path':spec.origin,'sha256':sha(spec.origin)},
        'source_inputs_unchanged':{i['source']:sha(i['source'])==i['sha256'] for i in INPUTS['sources']},
        'backends_unchanged':{i['name']:sha(i['resolved'])==i['sha256'] for i in INPUTS['backends']}}
    assert all(fingerprint['source_inputs_unchanged'].values())
    assert all(fingerprint['backends_unchanged'].values())
    (OUT/'validation-environment.json').write_text(json.dumps(fingerprint,indent=2)+'\n')
elif sys.argv[1]=='skips':
    execute('retained-skips',['/home/man_shan_ji/xnlh-venv/bin/python','-m','pytest','-q','-rs',
        'quant/tests/test_engine_fixes_20260816.py::test_r6_equity_cleanup_preserves_daily_baseline',
        'quant/tests/test_engine_fixes_20260816.py::test_r8_full_cycle_entry_and_sl_exit_integration',
        'quant/tests/test_engine_fixes_20260816.py::test_r9_eod_force_close',
        'quant/tests/test_system_audit_remaining.py::test_panel_risk_render_clears_old_normal_state_when_data_unavailable',
        'quant/tests/test_system_audit_remaining.py::test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths'],90)
else:raise RuntimeError('Invalid phase')
```

### probe_alert_restart.py

```python
import hashlib
import json
import os
import sqlite3
import subprocess
from pathlib import Path

root=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261020-alert-delivery/scratch/process-reload-probe')
root.mkdir(exist_ok=False)
out=Path('/mnt/d/XNLH/scratch/alert-delivery-20261020')
binary=out/'xnlh-ops'
with sqlite3.connect(root/'alpha_os.db') as conn:
    conn.execute('CREATE TABLE ohlcv_1h(ts TEXT,symbol TEXT)')
with sqlite3.connect(root/'trading_log.db') as conn:
    conn.executescript("CREATE TABLE equity(ts TEXT);CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE pool_symbols(symbol TEXT,config TEXT);INSERT INTO pool_symbols VALUES('NVDA','{}');")
env=os.environ.copy()
for key in list(env):
    if any(s in key.upper() for s in ('TOKEN','SECRET','API_KEY','PRIVATE_KEY','PASSWORD')) or key.startswith(('HL_','BINANCE_')):
        env.pop(key,None)
env.update({'TELEGRAM_BOT_TOKEN':'','TELEGRAM_CHAT_ID':'','XNLH_DATA_DIR':str(root)})
steps=[]
for attempt in range(1,21):
    p=subprocess.run([str(binary),'heartbeat','--data-dir',str(root)],cwd=root,env=env,capture_output=True,text=True,timeout=20)
    path=root/'real_heartbeat_state.json'
    raw=path.read_text()
    state=json.loads(raw)
    steps.append({'attempt':attempt,'returncode':p.returncode,'state':state,'stdout':p.stdout,'stderr':p.stderr})
    (out/'process-reload-probe.json').write_text(json.dumps({'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'steps':steps},indent=2)+'\n')
    assert p.returncode==1,(attempt,p.returncode,p.stdout,p.stderr)
    assert state['fail_count']==attempt,(attempt,state)
    assert state['last_alert']==0.0,(attempt,state)
print('20 real CLI process starts: failure counter persisted monotonically; unsuccessful notifications never advanced cooldown.')
```


## 十、ops 单文件发布准备（codex；2026-10-20 09:15 UTC）

本节是未执行的发布计划和已完成的只读取证；不构成合入、读生产库、写生产或回滚授权。

### 来源、产物与复用验证

- 远程 main 固定为 `0193871309a16e2acaf5fdcc872513355dfc6bda`；此前 MONITOR 三文件已部署并且文档已合入。
- 本批原候选 `675994115eea094667252cf4b1b1faf3df1177f7`，业务来源 `69b66a195305d7c4dcf71ae95b11d99dd4b3cab0`；发布准备只追加本报告/看板，无业务改动。
- `git diff 69b66a195305d7c4dcf71ae95b11d99dd4b3cab0 -- quant-rs` 为空；全树因本节文档改动不为空，不谎称全树构建自最新文档提交。已保存的构建/全量收据记录构建时源码干净，复用此前13/13及实际后端身份，不重新跑全量门禁。
- 唯一新发布物 `xnlh-ops`：8,241,624 字节，SHA256 `38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33`。
- 确定性 gzip（mtime=0）：3,939,870 字节，SHA256 `5f823e080a092f382c5e7931ed791e04887c23eaf105181d26477463e2548df2`；本地解压逐字节等于固定二进制。
- 原始全量日志 SHA256 `0f5712caa0c906c52ba0bd2fe26efe02ae68ea6e47f284968ee3c4249cd0dea5` 与直接数字退出码0收据重新核对一致。6 skip及20 deselected未变成已验证。
- 产物、压缩包及 `release-manifest.json` 在主仓 `scratch/alert-delivery-20261020/`；只读现场原文/命令/退出码在 `release-readonly-remote.log/json`，文件哈希在JSON。正式执行前重新校验这些输入。

### 当前只读现场（09:15:19 UTC；不是账本/交易所证明）

| 对象 | 实测 |
|---|---|
| real | active/running，PID2581079，NRestarts0，启动2026-10-18 16:35:21 UTC |
| real运行/磁盘SHA | `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`，两者一致 |
| dashboard | active/running，PID2613783，NRestarts0，启动2026-10-20 08:08:37 UTC |
| collector | active/running，PID1755712，NRestarts0，启动2026-09-22 06:13:47 UTC |
| 当前ops | `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`，8,240,696字节，0755/root:root |
| 引擎日志 | 最新09:14:52 UTC，显示785.76权益/0仓；仅日志陈述，不替代资金和仓位副本核查 |
| 自然cron | 08:55、09:00、09:05、09:10、09:15成功，未手动运行heartbeat |

本轮未读取生产库、凭据或进程环境，未上传文件、sudo、重启、改cron、发送消息。生产权益完整精度、峰值、熔断、连亏、当日基准、Gate完整状态及未决键**本批均未核查**；不沿用08:09副本为新部署准入。交易所实时账户/挂单未知。

### 批准后的执行范围与停止条件（计划，未执行）

1. 用户明确批准主干合入后，fetch并确认最新main为本候选祖先、独有提交均属本批、差分/门禁身份无漂移，再显式快进推送main及本地ff-only同步。此步不自动包含生产权限。
2. 单独获准生产账本取证后，在 `/tmp/xnlh-alert-delivery-20261020-69b66a1/` 用源库 `mode=ro` 创建SQLite backup，gzip+scp下载并核对两层SHA，在本地immutable只读核查完整性、最新完整持仓批次、equity/capital节拍、peak/kill switch/连亏/日基准/Gate/未决键及池。精确清理远端专属临时目录；不执行主库业务查询。若发现新仓/未决订单/风控异常或状态无法解释，停止并重新报备，不以旧空仓继续。
3. 提交当批来源/新SHA/前基线/旧运行身份/回滚命令，取得上传、必要sudo备份安装、同目录stage与原子替换、部署后副本核查及清理的具体授权后才执行。
4. 只替换 `/opt/xnlh/bin/xnlh-ops`，不使用会同时替换/重启real的通用部署脚本。真实引擎、采集器、面板均不重启；配置/cron/策略/Gate不改，不手动试单或触发告警。
5. 新建独立备份 `/opt/xnlh/backup/alert-delivery-20261020-69b66a1/`，保存当前ops及manifest（源SHA/属主/模式/时间/新旧摘要）；若目录已存在只核对，不覆盖不明备份。不把更早MONITOR备份的03370ad0当本批回滚版本。上传gzip与解压层核验后，同目录暂存为 `/opt/xnlh/bin/.xnlh-ops.stage-alert-69b66a1`，0755/root:root，再核验新SHA。
6. 原子替换前再次硬断言磁盘旧ops为d6141b1f及交易引擎运行/磁盘身份未漂移，确认备份可读且SHA匹配；任一失败停止。用同目录 `mv -T` 替换后重验新SHA/模式。原子替换只保证单文件切换，不承诺在途旧进程已结束；不杀死在途cron，不并发手动启动运维命令。
7. 观察下一次自然cron输出及文件新身份，核对三服务PID/启动时间和引擎心跳；另取部署后backup核对业务字段而非要求动态库物理SHA相等。告警共享发送器也被其他ops调用：正常heartbeat成功仅验证正常路径，不能宣称所有告警分支/真实收件送达已经验收。出现异常保留现场并报告，不自行回滚。
8. 精确清理当批上传/stage临时文件，保留原件备份、manifest、原始日志和本地副本。DECISIONS记录批准人与时刻、来源、影响、验证、部署；看板更新并按文档级验证交付分支，合入仍需批准。

### 回滚命令（未获授权，不执行）

本批仅恢复ops文件，不恢复数据库/状态文件，不重启服务；旧SHA必须为d6141b1f。以下命令仅在本批备份已按计划创建、另获回滚批准且核对当前现场后使用；前次MONITOR批次的三文件回滚脚本不适用于本批。

```bash
set -euo pipefail
old=d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062
new=38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33
backup=/opt/xnlh/backup/alert-delivery-20261020-69b66a1/xnlh-ops
live=/opt/xnlh/bin/xnlh-ops
stage=/opt/xnlh/bin/.xnlh-ops.rollback-alert-69b66a1
printf '%s  %s\n' "$old" "$backup" | sha256sum -c -
printf '%s  %s\n' "$new" "$live" | sha256sum -c -
test ! -e "$stage"
sudo -n install -o root -g root -m 0755 "$backup" "$stage"
printf '%s  %s\n' "$old" "$stage" | sha256sum -c -
printf '%s  %s\n' "$new" "$live" | sha256sum -c -
sudo -n mv -T "$stage" "$live"
printf '%s  %s\n' "$old" "$live" | sha256sum -c -
```

停止点：本轮准备完成；尚缺合入批准、新一批生产账本backup许可与随后部署批准。未以“继续下一项”解释为这些具体权限。
