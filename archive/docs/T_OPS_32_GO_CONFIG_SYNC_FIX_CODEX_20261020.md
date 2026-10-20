# T-OPS-32 Go 配置与同步落点修复

- 执行人：codex；基线c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4。
- 用户明确“按这两文件范围修”，授权a817832两业务文件与回归；不含合main、生产同步、部署、读生产数据库或路径角色扩展。
- 拟合入候选包含此前计划a817832的自身cherry-pick文档，不再单独合旧计划分支。

## 改动与生命周期

真实CLI先LoadConfigWithOptions，再传Config给诊断/面板/同步。
paths.go将所选目录解析放在原.env映射加载后，环境变量（存在性）>配置文件>未配置自动发现；显式值拒绝空白、NUL、已有非目录，规范化为当前工作目录下绝对路径，但不创建目录。显式目录交易账本缺失不再回退旧B；未配置兼容与universe项目优先/既有fallback保持。

sync.go仅把trading/alpha本地落点切到Config对应读路径，并在运输前拒绝空白/NUL本地目标。远端来源、SSH逻辑、备份/清理和universe项目canonical路径不改。没有新模块、import路径重写或目录搬迁。

配置/只读取证不造库；只有明确RunSync才创建落点父目录。传输前快照→本地临时下载→远端清理→SQLite完整性校验→按原选项备份→替换选中目标的顺序保留。下载/快照/坏库失败时旧目标保持，正式测试覆盖；不因此声称所有崩溃/备份失败/跨文件系统复制都安全。

## 验证与独立审查

先写正式反向用例，旧实现真实公共LoadConfig与RunSync失败；红日志保留scratch/go-config-batch2-red.log。RunSync测试PATH中仅有私有ssh/scp脚本，脚本不转发原命令，scp仅/bin/cp私有SQLite；无真实SSH/生产/凭据读取。配置测试在独立子进程user/mount namespace，用空文件隐藏绝对宿主.env、私有目录隐藏自动发现数据目录、空HOME。测试自动临时文件按Go t.TempDir清理。

初始红测试与第一轮绿检查含NUL不能设置OS环境变量的夹具失败，并非产品解析失败；保留go-config-batch2-green.log，修正为通过真实ConfigFile加载NUL后green-v2通过，未放松拒绝NUL断言。

- 配置suite覆盖缺失/0字节/损坏/有效路径标记、file/env优先、相对路径、显式空值、NUL、非目录与未配置/universe兼容。此处有效标记不是数据库有效性证明。
- 同步suite驱动真实RunSync→SSHRunner→exec，覆盖trading/alpha/universe/all/默认、旧目标备份、快照/下载/损坏SQLite失败保持、临时及远端fixture清理、默认布局和非法Config落点。
- 独立审查后补TestConfiguredSyncReadback：真实LoadConfigWithOptions→RunDBDiag前态→RunSync假传输→RunDBDiag后态，覆盖missing/zero/corrupt/valid/config_file五场景；B库及下载fixture前后SHA不变，所选目标与fixtureSHA一致。
- 全Go包go test -race -count=1 ./...、go vet ./...通过（新增读回用例晚于首次全包验证，后续定向race/最终门禁覆盖它）；原始直接退出码记录在scratch/go-config-batch2/go-race.json、go-vet.json。
- go-reviewer与code-reviewer独立只读审查；不重复声明未实际执行的staticcheck（未安装）。

## 保留边界

主干既有sync备份失败仅WARN、跨文件系统复制非原子、SSH来源未统一cfg等没有在本批改变；不把本批目标路径修复称为整个同步系统无风险。同步all仍逐目标执行，不是跨库事务。本批不碰Rust入口/Python导入建目录/软链物理布局、Q1/L3或真实通知送达。

未连接生产，未读生产库，未运行真实同步；没有修改策略/风控/选池职责与规则文件。尚未部署。本文件后续追加最终源码SHA及全量原始收据；未通过的阶段不写成已通过。

## 固定源码最终验证与收口

最终业务/测试来源 `33d2dd079473b7949b4e8503a5725fae566caba7`，全量开始时git diff/status为空。补充读回用例也已单独race通过；全量含全部最终测试。

用同一最终正式测试重新搭配旧c2c7fd3业务源码做干净反向对照：直接退出1，明确复现目录回退、文件目录忽略、同步错误目标及读回失败，已排除初始NUL夹具问题；`old-source-final-tests-red.log/json`留存。新版全量只跑一次，13/13、数字退出0，436passed/6skipped，PARITY_CONTRACT 2passed/20deselected，未把skip/deselected当通过。Rust缓存后端记录来源/SHA，不是独立环境重建或L3完成证明。没有放宽门禁/断言。

全量使用本地历史镜像SQLite只读backup的私有副本，行情hyperliquid别名仍是私有alpha同实体；原三主文件前后SHA不变，不声称所有cache/SQLite sidecar均无变化。user/mount namespace只隐藏宿主.env，不添加network namespace；旧DNS/本地HTTP测试仍正常运行，本批新测试的传输为假进程，无真实SSH。认证/数据库/服务的生产现状本轮未知。

Go构建产物仅保留scratch，不替换本地在用工具，不部署服务器。下面最终收据与实际驱动归档，临时脚本删除；私有接线与数据在收工时删除，保留日志/JSON/Go产物。候选推送后注销本次worktree，不动他人历史worktree或远程分支。

### 全量直接收据

```json
{
  "source_sha": "33d2dd079473b7949b4e8503a5725fae566caba7",
  "tracked_diff_empty_before": true,
  "command": [
    "/home/man_shan_ji/xnlh-venv/bin/python",
    "quant/scripts/code_check.py",
    "--full"
  ],
  "started_utc": "2026-10-20T14:40:02.029687+00:00",
  "finished_utc": "2026-10-20T14:45:43.904754+00:00",
  "seconds": 341.875,
  "proc_returncode": 0,
  "log_sha256": "9768a5f529a06b2f90def6adfae2de0255f8f6da64e2860a8217fa42e83fd992",
  "credential_paths_hidden": [
    "/mnt/d/XNLH/.env"
  ],
  "network_namespace": false,
  "private_inputs": {
    "inputs": [
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
        "source_sha256": "401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync/scratch/gate-data/alpha_os.db",
        "private_sha256": "b0a08258cc85df1a334c0f5c65a773d6680a632875261f255aed39f7b5ab5700"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/trading_log.db",
        "source_sha256": "f1b41c216ff692a7230b1834ebe87fa54c4a2d977c36abada43d1db1089558c7",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync/scratch/gate-data/trading_log.db",
        "private_sha256": "b52e85538f696f1a7b86be68df92ac9a4438b1298a7fe43146ceae49391c8c21"
      },
      {
        "source": "/mnt/d/XNLH/scratch/fresh_data/universe.db",
        "source_sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
        "private_copy": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync/scratch/gate-data/universe.db",
        "private_sha256": "ca9f3688bb373751b7fb475284559497b6fb98e48906ca0ed5ecb309136d0c0b"
      }
    ],
    "backends": [
      {
        "source": "/mnt/d/XNLH/scratch/alert-delivery-20261020/xnlh-ops",
        "backend": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync/scratch/gate-target/release/xnlh-ops",
        "sha256": "38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33"
      },
      {
        "source": "/home/man_shan_ji/.cargo_target_cache/xnlh/release/backtest-cli",
        "backend": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync/scratch/gate-target/release/backtest-cli",
        "sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f"
      }
    ],
    "private_data_dir": "/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync/scratch/gate-data"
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

### Go产物

```json
{
  "source_sha": "33d2dd079473b7949b4e8503a5725fae566caba7",
  "path": "/mnt/d/XNLH/scratch/go-config-batch2/xnlh-ctl",
  "size": 10891524,
  "sha256": "1c9b4e331a1d3e077ea669d2523d15451545822cdd5b34d8ebe362f5611e3c8c",
  "installed": false
}
```

### 旧源码配最终测试的反向收据

```json
{
  "business_source": "c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4",
  "tests_source": "33d2dd079473b7949b4e8503a5725fae566caba7",
  "proc_returncode": 1,
  "seconds": 2.228,
  "log_sha256": "04315f6110dee5e04ea25389f5ef074c21961a6dcdf0ac534b5235993d2e4226",
  "purpose": "same final regression tests against original business source; expected real failures"
}

```

### 实际全量驱动

```python
from pathlib import Path
import subprocess,os,json,time,datetime,hashlib,re,sys
ROOT=Path('/mnt/d/XNLH');WT=Path('/mnt/d/XNLH-wt/codex-T-FIX-20261020-go-config-sync');OUT=ROOT/'scratch/go-config-batch2'
subprocess.run(['mount','--make-rprivate','/'],check=True)
empty=OUT/'empty-env';empty.write_bytes(b'');hidden=[]
for p in [ROOT/'.env',ROOT/'quant/.env',ROOT/'quant/.env.dashboard',Path('/opt/xnlh/.env'),Path('/opt/xnlh/.env.dashboard'),WT/'.env',WT/'quant/.env',WT/'quant/.env.dashboard',WT.parent/'.env']:
 if p.is_file():
  subprocess.run(['mount','--bind',str(empty),str(p)],check=True);hidden.append(str(p))
sha=subprocess.check_output(['git','-C',str(WT),'rev-parse','HEAD'],text=True).strip()
assert subprocess.check_output(['git','-C',str(WT),'status','--porcelain'],text=True).strip()==''
manifest=json.loads((OUT/'gate-inputs.json').read_text());env=os.environ.copy()
for k in list(env):
 if re.search(r'PRIVATE_KEY|API_KEY|API_SECRET|TOKEN|PASSWORD|DASHBOARD_PASS|MASTER_ADDRESS|ACCOUNT_ADDRESS',k,re.I):env.pop(k,None)
env.update(XNLH_DATA_DIR=manifest['private_data_dir'],PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1',GOPROXY='off',GOSUMDB='off')
cmd=['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/code_check.py','--full'];log=OUT/'full-gate.log';assert not log.exists()
tick=time.monotonic();start=datetime.datetime.now(datetime.timezone.utc).isoformat()
with log.open('w') as f:p=subprocess.run(cmd,cwd=WT,env=env,stdout=f,stderr=subprocess.STDOUT)
r={'source_sha':sha,'tracked_diff_empty_before':True,'command':cmd,'started_utc':start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'seconds':round(time.monotonic()-tick,3),'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'credential_paths_hidden':hidden,'network_namespace':False,'private_inputs':manifest,'original_mainfile_hashes_after':[]}
for item in manifest['inputs']:
 actual=hashlib.sha256(Path(item['source']).read_bytes()).hexdigest();r['original_mainfile_hashes_after'].append({'source':item['source'],'sha256':actual,'unchanged':actual==item['source_sha256']})
(OUT/'full-gate.json').write_text(json.dumps(r,indent=2)+'\n')
print(log.read_text());print(json.dumps(r,indent=2));sys.exit(p.returncode)

```
