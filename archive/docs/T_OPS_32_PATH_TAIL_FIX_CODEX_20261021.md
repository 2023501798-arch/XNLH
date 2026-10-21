# T-OPS-32 路径尾项修复与验证

- codex；基线main1635bf98e626a7fcc704685bd7bc326e5b5e3c1f。
- 用户明确“开始修复吧”批准08161ea六文件及正式回归；独立复核发现state直连依赖导入mkdir，随后用户明确“允许追加 state.py 的目录准备”，现为七业务文件。两位只读子Agent亦获用户当次明确许可。
- 不变更Universe实体、软链/目录、交易模型、引擎/下单/风控参数、公共规则与共享crate；不连接生产/读取生产数据库/真实通知/同步/换池/部署。主工作树两项既存删除保留。
- 前序合入状态和核查计划以自身cherry-pick纳入本候选，旧文档分支不再分别合。

## 业务修改

1. Rust heartbeat只读读取所选账本pool_symbols，返回Result并完整校验所有行。无/坏/空/全停用池不借cwd Universe或代码默认池报健康；坏JSON、非对象、已有active非bool、坏symbol/列类型与互相矛盾的重复行均为未知。SQL NULL和合法对象缺active保留旧兼容，同值重复去重，active=false保留过滤。
2. 未知池进入原失败列表、计数、状态落盘、重试/冷却及恢复流程，不能提前返回漏告警；阈值与通知策略不改。preflight传播解析失败；signals用其实际查询的同一账本解析池，包含--db-trading覆盖，避免源账本与监控池分离。
3. config.paths只声明/返回路径，导入不mkdir；trading.db真正进入可写连接时准备父目录。data_refresh默认alpha与历史刷新写入端保留首建目录，显式路径旧语义不变。
4. pool_bridge精度查询以编码正确的mode=ro URI打开，缺库返回原None而不造空库；精度和桥接回退/写池事务不改。
5. state.py仅将7处直接连接统一到内部_connect_state，补父目录准备并保留原timeout10/30、SQL/commit/close及with语义；没有改键/值/资本风控计算或迁移表。

## 先反例、后修复与独立复核

- 原Python正式新例3失败/8通过，退出1：导入/路径查询建目录、桥接造空库。原Rust新CLI正式例3失败/1通过、退出101：缺池仍OK、恢复前未记失败、preflight继续其他检查。原审计的多类真实探针另见既有计划/JSON，不称每个table子项在旧实现都独立运行到末尾。
- Rust初次红测试因生成字符串转义错误编译失败，不作为业务缺陷复现；修正测试后另留red-v2正式业务失败记录，原编译错误日志保留。
- 增补signals覆盖账本测试时，初版expected误写成tuple数组；真实既有API是对象数组。v2该单例失败，改正测试expected而非改API后v3通过，失败日志/数字退出码保留。
- Python独立复核曾Block：根先前冷启动清单漏了state直接连接与无env历史首建。私有新旧对照见[独立原始证据](T_OPS_32_PATH_TAIL_REVIEW_EVIDENCE_CODEX_20261021.json)。原计划的遗漏由主审承担，不当成引擎新发现的生产故障。state正式冷启动回归先红，再依用户新增授权修；历史刷新在原授权data_refresh内补齐。
- 两位独立只读审阅者最终Approve；Rust reviewer独立cargo check通过，核对原失败传播和三消费者；Python reviewer核对完整写入闭包与源码SHA、F821和真实收据。不重复跑共享全套。没有把静态review说成独立重跑全部测试。

## 最终定向验证

- Python相关6个套件：60 passed、0 skipped（13.35秒；外部13.928秒）；新增14例均是真实隔离子进程的导入/查询/写入，不以mock掉被审函数求通过。
- Rust本包94单测 + 14原CLI + 5新CLI通过；新CLI内部覆盖缺表/坏表/空/停用/坏JSON/非bool/坏列/矛盾重复/legacy/de-dup/recovery、preflight/signals、指定账本。Rust94包含池未知后的真实注入发送器失败重试/冷却与恢复，不外发消息。
- 本包clippy --all-targets -D warnings、fmt和契约审计通过（ERROR0/WARN16、回测101处记录）；未新增豁免或修改门禁。
- 原日志与直接subprocess数字收据保存在scratch/path-tail-fix-20261021；最终source/新release/全量收据在完成后追加。

## 验证隔离与边界

Python复制Git跟踪源码到私有夹具，env/HOME重建、dotenv禁用、sqlite连接只准夹具内；CLI用实际Cargo构建入口、私有cwd/env、禁网namespace。原有Rust权限测试运行于user/mount namespace，挂载.env空视图后移除DAC覆盖能力，宿主文件不替换或读凭据。原私有数据库主文件和目录前后对照；允许已指定写入端创建自己的库/状态，非宣称整套无副作用。
引擎既有PoolSymbolRecord只读symbol、ops既有active过滤存在历史差异；本批沿用ops合法过滤契约，不扩改引擎，不能升格为交易所/引擎当前内存池一致性证明。显式启用默认池的引擎模式亦不等于本工具已取得可靠池证据。
本批不完成Q1/L3、实际通知送达或自然Gate/成交观察，不改变原冻结/悬置项。

## 最终Rust定向驱动

```python
from pathlib import Path
import subprocess,os,json,time,hashlib,tempfile
ROOT=Path('/mnt/d/XNLH');WT=Path('/home/man_shan_ji/wt/codex-path-tail-fix-20261021');OUT=ROOT/'scratch/path-tail-fix-20261021'
INNER="""import sys,subprocess,os
from pathlib import Path
for p in ('/mnt/d/XNLH/.env','/opt/xnlh/.env'):
 if Path(p).is_file():subprocess.run(['mount','--bind',sys.argv[1],p],check=True)
os.execvpe('setpriv',['setpriv','--bounding-set=-dac_override,-dac_read_search','--',*sys.argv[2:]],os.environ)
"""
commands=[
('python-targeted',['/home/man_shan_ji/xnlh-venv/bin/python','-m','pytest','-q','-p','no:cacheprovider','quant/tests/test_path_tail_readonly.py','quant/tests/test_pool_bridge.py','quant/tests/test_alpha_refresh.py','quant/tests/test_data_refresh.py','quant/tests/test_nonbacktest_data_boundary.py','quant/tests/test_backtest_source_boundary.py'],WT),
('ops-tests',['cargo','test','-p','xnlh-ops'],WT/'quant-rs'),
('ops-clippy',['cargo','clippy','-p','xnlh-ops','--all-targets','--','-D','warnings'],WT/'quant-rs'),
('ops-fmt',['cargo','fmt','-p','xnlh-ops','--','--check'],WT/'quant-rs'),
('rust-contract',['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/rust_contract_audit.py'],WT)]
with tempfile.TemporaryDirectory(dir=OUT,prefix='private-env-') as temp:
 empty=Path(temp)/'empty';empty.touch()
 env={k:v for k,v in os.environ.items() if k in ['PATH','HOME','CARGO_HOME','RUSTUP_HOME','LD_LIBRARY_PATH']}
 env.update(CARGO_TARGET_DIR='/home/man_shan_ji/.cargo_target_cache/xnlh',PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1')
 for label,cmd,cwd in commands:
  if label=='python-targeted':continue
  label+='-v3'
  log=OUT/(label+'.log');assert not log.exists();tick=time.monotonic()
  with log.open('w') as f:p=subprocess.run(['unshare','-Urm','--','/home/man_shan_ji/xnlh-venv/bin/python','-c',INNER,str(empty),*cmd],cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
  r={'command':cmd,'seconds':round(time.monotonic()-tick,3),'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest()}
  (OUT/(label+'.json')).write_text(json.dumps(r,indent=2)+chr(10));print(label,json.dumps(r),flush=True)
  print(log.read_text()[-1600:],flush=True)
  if p.returncode:raise SystemExit(p.returncode)
```

## 最终Python定向驱动

```python
from pathlib import Path
import subprocess,os,json,time,hashlib,tempfile
ROOT=Path('/mnt/d/XNLH');WT=Path('/home/man_shan_ji/wt/codex-path-tail-fix-20261021');OUT=ROOT/'scratch/path-tail-fix-20261021'
INNER="""import sys,subprocess,os
from pathlib import Path
for p in ('/mnt/d/XNLH/.env','/opt/xnlh/.env'):
 if Path(p).is_file():subprocess.run(['mount','--bind',sys.argv[1],p],check=True)
os.execvpe('setpriv',['setpriv','--bounding-set=-dac_override,-dac_read_search','--',*sys.argv[2:]],os.environ)
"""
commands=[
('python-targeted',['/home/man_shan_ji/xnlh-venv/bin/python','-m','pytest','-q','-p','no:cacheprovider','quant/tests/test_path_tail_readonly.py','quant/tests/test_pool_bridge.py','quant/tests/test_alpha_refresh.py','quant/tests/test_data_refresh.py','quant/tests/test_nonbacktest_data_boundary.py','quant/tests/test_backtest_source_boundary.py'],WT),
('ops-tests',['cargo','test','-p','xnlh-ops'],WT/'quant-rs'),
('ops-clippy',['cargo','clippy','-p','xnlh-ops','--all-targets','--','-D','warnings'],WT/'quant-rs'),
('ops-fmt',['cargo','fmt','-p','xnlh-ops','--','--check'],WT/'quant-rs'),
('rust-contract',['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/rust_contract_audit.py'],WT)]
with tempfile.TemporaryDirectory(dir=OUT,prefix='private-env-') as temp:
 empty=Path(temp)/'empty';empty.touch()
 env={k:v for k,v in os.environ.items() if k in ['PATH','HOME','CARGO_HOME','RUSTUP_HOME','LD_LIBRARY_PATH']}
 env.update(CARGO_TARGET_DIR='/home/man_shan_ji/.cargo_target_cache/xnlh',PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1')
 for label,cmd,cwd in commands:
  if label!='python-targeted':continue
  label+='-v2'
  log=OUT/(label+'.log');assert not log.exists();tick=time.monotonic()
  with log.open('w') as f:p=subprocess.run(['unshare','-Urm','--','/home/man_shan_ji/xnlh-venv/bin/python','-c',INNER,str(empty),*cmd],cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
  r={'command':cmd,'seconds':round(time.monotonic()-tick,3),'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest()}
  (OUT/(label+'.json')).write_text(json.dumps(r,indent=2)+chr(10));print(label,json.dumps(r),flush=True)
  print(log.read_text()[-1600:],flush=True)
  if p.returncode:raise SystemExit(p.returncode)
```
