# T-OPS-32 Rust 运维目录与日报失败边界修复

- 执行人codex；业务基线153376513f29847b94e1b49f67aea5afa0235c9c，用户明确“开始修复吧”，批准6b757a4两业务文件及正式测试。
- 仅main.rs、heartbeat.rs及tests/data_boundary.rs；不改公共规则/共享crate/策略风控/轮换算法/选池实体。候选包括前序计划及合入回写的自身cherry-pick，不再分别合旧文档分支。
- 主工作树在开工前已有CLAUDE.md及.claude/settings.json删除，本批保留不恢复、不混入提交。

## 实现与完整生命周期

main.rs 将显式目录选择与自动发现分开：环境变量存在即代表选择，空白/NUL/已有非目录报错；缺目录保留所选路径，解析只返回路径不创建。Result沿get_db_path及所有直接detect消费方传播；独立CLI文件覆盖优先级保留。main原先“包含有效DB”的未配置探测和heartbeat原先“目录存在”的探测分别保留，不统一成新的自动发现规则。

heartbeat.rs复用显式目录校验；--data-dir最高优先，真正执行heartbeat时仍只向选中目录写状态并报缺数据，不改变阈值/冷却/通知策略或pool三级回退。

目录角色在本地/网络/写库副作用前解析，doctor/fills先解析再构造客户端，signals先解析额外pool目录；rotate先解析交易/行情/选池角色，再进入原refresh/evaluate/score/features/registry次序，算法/参数和可选行情时的原行为保持。仅对非法目录做实际短路验证，不声称运行过整套写算法。

日报专用helper把资金、熔断与关键查询改成有上下文的Result；空/坏库、缺表/必需字段、非法或非有限值不再折成0或正常。真实0权益可显示；百分比基准不可用时显示未知。持仓逐行校验，不丢弃坏行；只有新鲜且唯一无冲突的__FLAT__批次才证明空仓，无/旧/未来/不完整时间快照明确未知，混合批次/坏数值失败。所有SQL在同一mode=ro连接的只读事务里取快照，输出和通知前结束事务。

不改全仓共享回退语义：原shadow_val/shadow_f64经rg确认仅run_report消费，改名为日报专用Result读取函数；旧短仓浮盈显示公式等非本批行为未顺手改。日报仍是报告，不是全系统健康/账户实况证明。

## 反向用例与独立审查

正式CLI测试先于业务修改：原实现13项5过8败，真实复现旧库/旧状态、坏库假正常、未知快照假空仓。日志scratch/rust-path-report-red-20261021.log保留。新实现13项通过后独立审查指出日期-only在午夜00:01可能被补成00:00并误Flat；主审添加固定时钟单测先红（scratch/rust-path-snapshot-time-red-20261021.log），再将日报限定完整UTC格式与roundtrip，不改heartbeat的兼容时间解析器。

最终14个真实CLI集成用例（含13命令×2非法输入短路）与93个本包单测均通过。14不是覆盖所有算法的14种实盘情形；26项短路仅证明非法目录在副作用前拒绝。测试env_clear、私有cwd/HOME、空TOKEN阻止dotenv加载、unshare禁网；不运行真实订单/通知。私有数据库/状态/输出前后字节对照，夹具RAII自动清理。

Rust专审与跨入口code-reviewer只读复核通过；二者提出的时间精度缺口已修并回审。cargo check由Rust审阅者执行；主审完成该包cargo test、clippy --all-targets -D warnings、fmt和契约审计。staticcheck不是本批工具且未声称运行。

## 验证环境失败保留

首次整包测试在user/mount namespace内拥有DAC覆盖能力，使已有chmod0555权限测试失真，91过2败。未修改业务和断言，只在挂载.env空视图后通过setpriv从bounding set移除dac_override/dac_read_search，重跑同源码：93单测+14CLI通过。首次ops-tests.log/json及v2记录分别保留，数字退出101与0由subprocess直接捕获，不替换原日志。

这些namespace能力只限本机临时验证进程，未修改宿主权限/原.env内容或生产。新CLI夹具可建立其自身私有namespace，文件全部自有；不把全量测试称全进程离线（既有DNS/本地HTTP检查仍正常联网）。

## 边界与状态

未合main、未操作生产、未读生产库、未真实push/refresh/rotate，不改变交易引擎。原universe绝对/相对候选与pool fallback仍保留，Python import建目录及物理路径/软链评估、Q1/L3/真实通知与自然成交证据不因本批完成。

固定业务提交4533c225d4770e1aaf46727176e511233b186b43已构建必要ops release并绑定摘要，使用新ops完成最终全量13/13。缓存后端或可运行CLI不升格L3独立环境构建证明。

## 最终同源构建与全量验证（2026-10-21 UTC）

业务提交固定4533c225d4770e1aaf46727176e511233b186b43；之后只追加本节与看板/决策文本，Rust源/测试不再变化。release仅构建本包，源码目录有两项外部规则文件删除，但git diff该提交 -- quant-rs为空；构建日志绑定在source.json。全量另建该提交的detached干净worktree，开始/结束全树diff均空，避免删除影响文档门禁。没有恢复或提交主工作树的规则文件。

最终13/13、数字退出0，门禁内209.86秒，外部单调210.150秒；Python436passed/6skipped，PARITY_CONTRACT2passed/20deselected。6项skip仍未验证，不把通过升格为实盘或独立环境验证。新ops SHA256为82b92561b4a2fb83de65399d5e5be6870a3ec9e72308393bd1e4da6d2a60e791；旧backtest-cli未改源，本轮只记录缓存身份，不重新证明L3。

输入是本地历史镜像的三个mode=ro SQLite backup私有副本，私有hyperliquid_1h别名指向私有alpha同一实体；原三主文件前后SHA均不变。不声称所有缓存或SQLite sidecar无变动。全量在user/mount namespace隐藏宿主.env，挂载后移除DAC覆盖能力；未禁全局网络，旧DNS/HTTP测试正常运行，新CLI用例各自禁网。无生产连接、库读取、通知、部署或main合入。

原工作树与任务工作树两项外部删除逐字节相同，已留scratch/rust-path-fix-20261021/preserved-external-deletions.patch；清理只移除本任务工作树，不恢复主工作树的删除。临时输入副本/软链与执行脚本收尾清理；原始日志/数字收据、新ops留在scratch/rust-path-fix-20261021，正文保留驱动全文。

### 源码与产物绑定

```json
{
  "source_sha": "4533c225d4770e1aaf46727176e511233b186b43",
  "validation_worktree": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021",
  "tracked_diff_empty": true,
  "files": {
    "quant-rs/bins/xnlh-ops/src/main.rs": "e558308cc266a7d058087b6eb7d9aaa036062bbbcffc07c2b560d8536d2f5613",
    "quant-rs/bins/xnlh-ops/src/heartbeat.rs": "ff643302fbea7007c973f5eda2fd092cf8833f0312b23b0b44fc5893ce5acca8",
    "quant-rs/bins/xnlh-ops/tests/data_boundary.rs": "3cc7b079bc845e6759c6b121f4c984299695b00e70313ba87d6145de56fdc798"
  },
  "release": {
    "path": "/mnt/d/XNLH/scratch/rust-path-fix-20261021/xnlh-ops",
    "size": 8249528,
    "sha256": "82b92561b4a2fb83de65399d5e5be6870a3ec9e72308393bd1e4da6d2a60e791",
    "build_log_sha256": "823e21389ea7d04fc23c54061bec9faf023f57f544b399a66721332f17eb875c",
    "build_command": [
      "cargo",
      "build",
      "--release",
      "-p",
      "xnlh-ops"
    ],
    "cargo_target_dir": "/home/man_shan_ji/.cargo_target_cache/xnlh",
    "build_worktree": "/mnt/d/XNLH-wt/codex-T-FIX-20261021-rust-path-report",
    "rust_tracked_diff_empty": true,
    "unrelated_unstaged_deletions": [
      ".claude/settings.json",
      "CLAUDE.md"
    ],
    "installed": false
  }
}
```

### 全量原始收据

```json
{
  "source_sha": "4533c225d4770e1aaf46727176e511233b186b43",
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
  "started_utc": "2026-10-21T04:59:13.221728+00:00",
  "finished_utc": "2026-10-21T05:02:43.371317+00:00",
  "seconds": 210.15,
  "proc_returncode": 0,
  "log_sha256": "a61cb3ccb605e393edf99cd2e44429c4dde394e618ae063ab72f1676c2599edb",
  "credential_paths_hidden": [
    "/mnt/d/XNLH/.env"
  ],
  "network_namespace": false,
  "private_inputs": {
    "inputs": [
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
        "source_sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
        "private_copy": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021/scratch/gate-data/alpha_os.db",
        "private_sha256": "b0a08258cc85df1a334c0f5c65a773d6680a632875261f255aed39f7b5ab5700"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
        "source_sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
        "private_copy": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021/scratch/gate-data/trading_log.db",
        "private_sha256": "b52e85538f696f1a7b86be68df92ac9a4438b1298a7fe43146ceae49391c8c21"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
        "source_sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
        "private_copy": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021/scratch/gate-data/universe.db",
        "private_sha256": "ca9f3688bb373751b7fb475284559497b6fb98e48906ca0ed5ecb309136d0c0b"
      }
    ],
    "backends": [
      {
        "source": "/mnt/d/XNLH/scratch/rust-path-fix-20261021/xnlh-ops",
        "backend": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021/scratch/gate-target/release/xnlh-ops",
        "sha256": "82b92561b4a2fb83de65399d5e5be6870a3ec9e72308393bd1e4da6d2a60e791"
      },
      {
        "source": "/home/man_shan_ji/.cargo_target_cache/xnlh/release/backtest-cli",
        "backend": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021/scratch/gate-target/release/backtest-cli",
        "sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f"
      }
    ],
    "private_data_dir": "/home/man_shan_ji/wt/codex-rust-path-gate-20261021/scratch/gate-data"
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
  [PASS] BLIND            (11.36s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 0.57s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 5.7 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.36s) — 145 files
  [PASS] F821             ( 0.11s) — all clean
  [PASS] PARAM_AUDIT      ( 1.80s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (156.63s) — 436 passed, 6 skipped in 155.55s (0:02:35)
  [PASS] PARITY_CONTRACT  ( 1.39s) — 2 passed, 20 deselected in 0.95s
  [PASS] INTEGRATION      ( 2.25s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 2.58s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.44s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 101 处（豁免）
  [PASS] OPS_PARITY       ( 2.03s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               (30.34s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.00s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 209.86s]
===========================================================================
```

### 实际定向验证驱动

```python
from pathlib import Path
import subprocess,os,json,hashlib,time,datetime,tempfile
ROOT=Path('/mnt/d/XNLH');WT=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261021-rust-path-report');OUT=ROOT/'scratch/rust-path-fix-20261021';OUT.mkdir(exist_ok=True)
INNER=r"""import sys,subprocess,os
from pathlib import Path
for p in ('/mnt/d/XNLH/.env','/opt/xnlh/.env'):
 if Path(p).is_file():subprocess.run(['mount','--bind',sys.argv[1],p],check=True)
os.execvpe('setpriv',['setpriv','--bounding-set=-dac_override,-dac_read_search','--',*sys.argv[2:]],os.environ)
"""
with tempfile.TemporaryDirectory(dir=OUT,prefix='private-') as temp:
 empty=Path(temp)/'empty';empty.touch()
 env={k:v for k,v in os.environ.items() if k in ['PATH','HOME','RUSTUP_HOME','CARGO_HOME','LD_LIBRARY_PATH']}
 env['CARGO_TARGET_DIR']='/home/man_shan_ji/.cargo_target_cache/xnlh'
 env['PYTHON_DOTENV_DISABLED']='1'
 commands=[('ops-tests',['cargo','test','-p','xnlh-ops'],WT/'quant-rs'),('ops-clippy',['cargo','clippy','-p','xnlh-ops','--all-targets','--','-D','warnings'],WT/'quant-rs'),('ops-fmt',['cargo','fmt','-p','xnlh-ops','--','--check'],WT/'quant-rs'),('rust-contract',['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/rust_contract_audit.py'],WT)]
 for name,cmd,cwd in commands:
  log=OUT/(name+'-v2.log');start=time.monotonic();stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
  with log.open('w') as f:p=subprocess.run(['unshare','-Urm','--','/home/man_shan_ji/xnlh-venv/bin/python','-c',INNER,str(empty),*cmd],cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
  r={'command':cmd,'started_utc':stamp,'seconds':round(time.monotonic()-start,3),'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest()}
  (OUT/(name+'-v2.json')).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
  if p.returncode:print(log.read_text()[-5000:]);raise SystemExit(p.returncode)
```

### 实际全量验证驱动

```python
from pathlib import Path
import subprocess,os,json,time,datetime,hashlib,re,sys
ROOT=Path('/mnt/d/XNLH');WT=Path('/home/man_shan_ji/wt/codex-rust-path-gate-20261021');OUT=ROOT/'scratch/rust-path-fix-20261021'
if '--inside' not in sys.argv:
 p=subprocess.run(['unshare','-Urm','--',sys.executable,__file__,'--inside'])
 sys.exit(p.returncode)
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
wrapped=['setpriv','--bounding-set=-dac_override,-dac_read_search','--',*cmd]
log=OUT/'full-gate.log';assert not log.exists()
tick=time.monotonic();start=datetime.datetime.now(datetime.timezone.utc).isoformat()
with log.open('w') as f:p=subprocess.run(wrapped,cwd=WT,env=env,stdout=f,stderr=subprocess.STDOUT)
r={'source_sha':sha,'tracked_diff_empty_before':True,'tracked_diff_empty_after':not subprocess.check_output(['git','-C',str(WT),'status','--porcelain'],text=True).strip(),'command':cmd,'wrapper':wrapped[:3],'started_utc':start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'seconds':round(time.monotonic()-tick,3),'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'credential_paths_hidden':hidden,'network_namespace':False,'private_inputs':manifest,'original_mainfile_hashes_after':[]}
for item in manifest['inputs']:
 actual=hashlib.sha256(Path(item['source']).read_bytes()).hexdigest();r['original_mainfile_hashes_after'].append({'source':item['source'],'sha256':actual,'unchanged':actual==item['source_sha256']})
(OUT/'full-gate.json').write_text(json.dumps(r,indent=2)+'\n')
print(log.read_text());print(json.dumps(r,indent=2));sys.exit(p.returncode)
```
