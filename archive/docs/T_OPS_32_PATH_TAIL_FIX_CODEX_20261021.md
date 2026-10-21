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
- 原日志与直接subprocess数字收据保存在scratch/path-tail-fix-20261021；最终source/新release/全量收据已在后文绑定。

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

## 固定源码与最终全量发布验证

固定业务7561796ad7e1ac4b261a83ce9f9a84444f71605d，tracked diff在门禁前后均空；后续提交只更新文档，业务和测试不再改。固定源码后cargo build --release -p xnlh-ops增量验证通过，新ops SHA2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59；初次编译日志与固定提交后的构建收据分别保留。未新建依赖、未声称独立环境可重建。

最终13/13、直接数字退出0，门禁145.49秒，外部单调145.706秒；TESTS450passed/6skipped，PARITY_CONTRACT2passed/20deselected。跳过/未选中的场景未验证，不因门禁整体绿而改成通过。

三个输入均为本地历史镜像mode=ro backup的私有副本；hyperliquid别名仍指私有alpha同实体。原三个数据库主文件前后SHA均不变，不声称cache/sidecar均无副作用。user/mount namespace隐藏宿主.env并移除DAC覆盖能力；全量未切断网络，旧DNS/HTTP检查仍可运行，新子进程测试各自禁网。本轮无生产连接/数据库/实际Telegram送达或策略上线。

原始日志、JSON与本次ops留存scratch/path-tail-fix-20261021；临时脚本/输入副本/私有软链和本任务worktree收尾清理，保留主工作树原有CLAUDE.md及.claude/settings.json删除。

### 源码与产物身份

```json
{
  "source_sha": "7561796ad7e1ac4b261a83ce9f9a84444f71605d",
  "tracked_diff_empty": true,
  "files_sha256": {
    "quant/config/paths.py": "b639f22bc62f03dd0a8f59d5cde2b76f7e0966818e369f2347dafc375c97e44d",
    "quant/trading/db.py": "3372fdf9fd6d40cd2b9012d76ddfdf542daf1f6671d7a3fbb7bd11d7a913ec6b",
    "quant/universe/data_refresh.py": "1d947bca529815e658605acc240979691acad2c90500283dc14ed5b264cd1467",
    "quant/trading/pool_bridge.py": "fc29b588a72159ec07615f3ab984da5048ecba80f558d6eee08cba08b6a31c7d",
    "quant/trading/state.py": "ba32e54eb2ecc2682abf86be19fa030e640854fdabec04874baee736c86add56",
    "quant-rs/bins/xnlh-ops/src/heartbeat.rs": "c6706af2acd6718d4a9b8d1095ff3c579910f73af2d8bc6bea37020badcb9bea",
    "quant-rs/bins/xnlh-ops/src/main.rs": "8e72ae1fd1314fc029eba1d936dab6655217bcedad491268c593586aa3ed13be",
    "quant/tests/test_path_tail_readonly.py": "84677c8040663aed2e6ddc8850f4c5fad62a08056266a3714b5b3f84d1c4eca3",
    "quant-rs/bins/xnlh-ops/tests/pool_boundary.rs": "225c6053c5e56804edf502161d8b0f6dac6799589233e1831708cfb87a87de39"
  },
  "release": {
    "path": "/mnt/d/XNLH/scratch/path-tail-fix-20261021/xnlh-ops",
    "size": 8247032,
    "sha256": "2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59",
    "command": [
      "cargo",
      "build",
      "--release",
      "-p",
      "xnlh-ops"
    ],
    "proc_returncode": 0,
    "seconds": 1.574,
    "build_log_sha256": "fd1b92161a096f36553c7e7b2e9669f195902d69b7c9a4c79a7b8a7771cf12ad",
    "initial_compile_log_sha256": "73642bbc7d42ebac611d652294d7bc989097ae3c729934a0cacf15408264a6c3",
    "installed": false
  }
}
```

### 最终直接收据

```json
{
  "source_sha": "7561796ad7e1ac4b261a83ce9f9a84444f71605d",
  "tracked_diff_empty_before": true,
  "tracked_diff_empty_after": true,
  "command": [
    "/home/man_shan_ji/xnlh-venv/bin/python",
    "quant/scripts/code_check.py",
    "--full"
  ],
  "wrapper": [
    "setpriv",
    "--bounding-set=-dac_override,-dac_read_search",
    "--"
  ],
  "started_utc": "2026-10-21T09:35:22.428377+00:00",
  "finished_utc": "2026-10-21T09:37:48.133863+00:00",
  "seconds": 145.706,
  "proc_returncode": 0,
  "log_sha256": "6f1fa308ee53330f71fc75eee2d8976a397ffdccc8d863eb2c6a75c1cc342627",
  "credential_paths_hidden": [
    "/mnt/d/XNLH/.env"
  ],
  "network_namespace": false,
  "private_inputs": {
    "inputs": [
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
        "source_sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
        "private_copy": "/home/man_shan_ji/wt/codex-path-tail-fix-20261021/scratch/gate-data/alpha_os.db",
        "private_sha256": "b0a08258cc85df1a334c0f5c65a773d6680a632875261f255aed39f7b5ab5700"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
        "source_sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
        "private_copy": "/home/man_shan_ji/wt/codex-path-tail-fix-20261021/scratch/gate-data/trading_log.db",
        "private_sha256": "b52e85538f696f1a7b86be68df92ac9a4438b1298a7fe43146ceae49391c8c21"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
        "source_sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
        "private_copy": "/home/man_shan_ji/wt/codex-path-tail-fix-20261021/scratch/gate-data/universe.db",
        "private_sha256": "ca9f3688bb373751b7fb475284559497b6fb98e48906ca0ed5ecb309136d0c0b"
      }
    ],
    "backends": [
      {
        "source": "/mnt/d/XNLH/scratch/path-tail-fix-20261021/xnlh-ops",
        "backend": "/home/man_shan_ji/wt/codex-path-tail-fix-20261021/scratch/gate-target/release/xnlh-ops",
        "sha256": "2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59"
      },
      {
        "source": "/home/man_shan_ji/.cargo_target_cache/xnlh/release/backtest-cli",
        "backend": "/home/man_shan_ji/wt/codex-path-tail-fix-20261021/scratch/gate-target/release/backtest-cli",
        "sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f"
      }
    ],
    "private_data_dir": "/home/man_shan_ji/wt/codex-path-tail-fix-20261021/scratch/gate-data"
  },
  "original_mainfile_hashes_after": [
    {
      "source": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
      "sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
      "unchanged": true
    },
    {
      "source": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
      "sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
      "unchanged": true
    },
    {
      "source": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
      "sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
      "unchanged": true
    }
  ]
}
```

### 全量原始输出

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            ( 4.73s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 0.15s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 5.9 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.22s) — 146 files
  [PASS] F821             ( 0.08s) — all clean
  [PASS] PARAM_AUDIT      ( 1.02s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (114.82s) — 450 passed, 6 skipped in 114.03s (0:01:54)
  [PASS] PARITY_CONTRACT  ( 1.20s) — 2 passed, 20 deselected in 0.87s
  [PASS] INTEGRATION      ( 1.82s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 1.96s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.38s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 101 处（豁免）
  [PASS] OPS_PARITY       ( 1.51s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               (17.59s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.00s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 145.49s]
===========================================================================
```

### 实际全量驱动

```python
from pathlib import Path
import subprocess,os,json,time,datetime,hashlib,re,sys
ROOT=Path('/mnt/d/XNLH');WT=Path('/home/man_shan_ji/wt/codex-path-tail-fix-20261021');OUT=ROOT/'scratch/path-tail-fix-20261021'
if '--inside' not in sys.argv:
 p=subprocess.run(['unshare','-Urm','--',sys.executable,__file__,'--inside']);sys.exit(p.returncode)
subprocess.run(['mount','--make-rprivate','/'],check=True)
empty=OUT/'empty-env';empty.write_bytes(b'');hidden=[]
for p in [ROOT/'.env',ROOT/'quant/.env',ROOT/'quant/.env.dashboard',Path('/opt/xnlh/.env'),Path('/opt/xnlh/.env.dashboard'),WT/'.env',WT/'quant/.env',WT/'quant/.env.dashboard',WT.parent/'.env',Path('/home/man_shan_ji/.env')]:
 if p.is_file():
  subprocess.run(['mount','--bind',str(empty),str(p)],check=True);hidden.append(str(p))
sha=subprocess.check_output(['git','-C',str(WT),'rev-parse','HEAD'],text=True).strip()
assert subprocess.check_output(['git','-C',str(WT),'status','--porcelain'],text=True).strip()==''
manifest=json.loads((OUT/'gate-inputs.json').read_text())
env={k:v for k,v in os.environ.items() if not re.search(r'PRIVATE_KEY|API_KEY|API_SECRET|TOKEN|PASSWORD|DASHBOARD_PASS|MASTER_ADDRESS|ACCOUNT_ADDRESS',k,re.I)}
env.update(XNLH_DATA_DIR=manifest['private_data_dir'],PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1',GOPROXY='off',GOSUMDB='off')
cmd=['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/code_check.py','--full']
wrapper=['setpriv','--bounding-set=-dac_override,-dac_read_search','--',*cmd]
log=OUT/'full-gate.log';assert not log.exists()
tick=time.monotonic();stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
with log.open('w') as f:p=subprocess.run(wrapper,cwd=WT,env=env,stdout=f,stderr=subprocess.STDOUT)
r={'source_sha':sha,'tracked_diff_empty_before':True,'tracked_diff_empty_after':not subprocess.check_output(['git','-C',str(WT),'status','--porcelain'],text=True).strip(),'command':cmd,'wrapper':wrapper[:3],'started_utc':stamp,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'seconds':round(time.monotonic()-tick,3),'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'credential_paths_hidden':hidden,'network_namespace':False,'private_inputs':manifest,'original_mainfile_hashes_after':[]}
for item in manifest['inputs']:
 actual=hashlib.sha256(Path(item['source']).read_bytes()).hexdigest();r['original_mainfile_hashes_after'].append({'source':item['source'],'sha256':actual,'unchanged':actual==item['source_sha256']})
(OUT/'full-gate.json').write_text(json.dumps(r,indent=2)+chr(10))
print(log.read_text());print(json.dumps(r,indent=2));sys.exit(p.returncode)
```
