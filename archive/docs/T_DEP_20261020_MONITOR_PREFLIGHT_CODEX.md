# 2026-10-20 监控与面板修复发布准备（codex）

## 当前结果与授权状态

任务 `T-DEP-20261020-MONITOR`；用户要求codex直接接手后续工作。本轮已完成本地构建/验证、更新本地Go工具、云端服务/文件只读取证和服务器最小发布包。未上传文件、未在生产放脚本、未读生产数据库或凭据、未重启服务、未部署或回滚。

业务来源固定 `ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632`。构建前worktree正位于该提交，`git status --porcelain`及`git diff ab3693a`均为空，包生成器也强断言；之后才纳入昨日上下文文档50017c4（本分支重放为17ad68f）及本准备记录，业务输入未再改动。当前分支的文档差分不冒称为当时源码脏构建。

剩余步骤：按AGENTS §3分别取得生产账本backup核查及实际发布授权。生产二进制替换报备要求资金/风控前基线，本轮日志不足以填满这些字段，因此不能把本记录称为已获准或全部准入完成。

## 一、云端实际运行位置（07:34:00 UTC，只读核查）

| 目标 | 实测 |
|---|---|
| xnlh-real | active/running，PID2581079，NRestarts0，启动2026-10-18 16:35:21 UTC；运行/proc/exe与磁盘均80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471 |
| xnlh-dashboard | active，PID2358253，NRestarts0；实际程序 `/opt/xnlh/.venv/bin/python /opt/xnlh/quant/dashboard/app.py`，不是Go面板 |
| collector | active，PID1755712，NRestarts0；不属于本次变更 |
| xnlh-ops | `/opt/xnlh/bin/xnlh-ops` SHA03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d，仍是旧版本 |
| Go运行端 | `/opt/xnlh/bin/xnlh-ctl`、`/opt/xnlh/quant-go/bin/xnlh-ctl`均不存在；按服务/进程/监听核查未发现现役Go面板。本批Go产物用于本地外测CLI，不在云端新建Go服务 |
| 日志 | trading.log最新07:33:38 UTC，日志权益785.76/0仓；heartbeat.log最新OK07:30:01；breadth日志仍为ON。这些是日志证据，不是资金主库或交易所对账 |

原始只读记录：主仓 `scratch/release-monitor-20261020/remote-readonly.json`。仅查询systemd元数据、进程路径、文件SHA、监听及日志；不调用会查主库的doctor/check --remote，不使用sudo，不读取.env或/proc/environ。无论命令名是否“只读”，生产库仍按规则先获准再取backup。

## 二、实际变更清单

### 已完成：本地Go工具

以Go1.22.2、`GOTOOLCHAIN=local go build -buildvcs=false -trimpath -ldflags='-s -w'` 构建两次，同SHA `8f8b96f751b2047977b68703a5c39680f0523d6ff56d743e71016f00615f4291`，10,883,332字节。已在本地 `/mnt/d/XNLH/quant-go/bin/xnlh-ctl` 原子替换为该产物；旧版SHA `2ee29a7866ffcdb15f6970a7d2e55898a85bd807c51769cfcd35c8994c1a4056` 已备份到主仓 `scratch/release-monitor-20261020/xnlh-ctl.before-2ee29a7866ff`。这是本地忽略的构建产物，不是main源码开发或生产发布。

该二进制包含GO-CONFIG的Go后端/内嵌资源和GO-HEARTBEAT。没有启动本地Go面板，也未跑它的生产聚合check；后者会直接查生产主库，本轮不用于取基线。两次构建一致仅为同机证据，不宣称L3独立环境已完成。

### 待批准：服务器仅3个载荷

| 目标 | 新SHA256 | 大小 | 保留权限/属主 |
|---|---|---|---|
| /opt/xnlh/bin/xnlh-ops | d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062 | 8,240,696 | 0755 / 0:0 |
| /opt/xnlh/quant/dashboard/static/js/panel.js | 95e7296f8d89d1ce39392480a1d9ec752258867231ba9cece0fc628a9df90e15 | 91,260 | 0644 / 0:0 |
| /opt/xnlh/quant/dashboard/templates/terminal_v6.html | 5bdc9b9ac3da5691e20d165b455ac1332347a17b5c1f98b485562f06894b4a96 | 11,667 | 0775 / 1000:1000 |

不把Go二进制上传云端。Rust真实交易引擎不替换、不停启；xnlh-ops由cron按次调用，不需要重启交易服务。只在静态资源生效时停启dashboard，避免Jinja模板缓存或短时混合版本；不改配置/认证/cron/Gate，不触碰collector。

app.py远端SHA2e4e7d620e985a5587fb44d197982ddd7002a4e00654c098738096e628beb30d与当前源码一致，无需更新。CSS远端e1b44b8b27c7960a74344bde8726a02874673c6609516e0567fc0540bb403e1f与仓内b2260d8f33e110460e455083377e7254f77b05dd01a0896632c272f91219c860仅CRLF/LF差别，保留远端，不顺手规范化。

资产来源已本地全Git历史核对：JS匹配defdcc9原始blob；HTML匹配defdcc9转CRLF；CSS匹配0bd4a5转CRLF。defdcc9到99cd4a6这两份JS/HTML无额外变化，因此当前更新差分正是已验收GO-CONFIG范围，不覆盖未知现场补丁。历史核对JSON在asset-history.json。旧HTML/JS的before SHA与属主权限均进入manifest，激活前必须再次断言现场未漂移。

## 三、构建、离线验证与发布包

- Rust：仅 `cargo build --release -p xnlh-ops --bin xnlh-ops`，使用现有Cargo缓存，从固定源码增量构建后立即复制并固化SHA；没有重建xnlh-real。
- 独立验证：候选源码9项Rust心跳测试通过（0.56s、77 filtered out），显式空Telegram变量、CLI测试指定本次固化ops二进制。Go心跳定向套件通过（0.100s）。双端真实前端/Flask兼容及dashboard只读24项通过（11.60s、0skip）。
- 产物帮助/版本：Go全局help与version、ops heartbeat --help在私有CWD退出0。Go子命令check --help沿用既有flag解析退出1，输出正常帮助；不将其误称测试失败或执行过生产check。
- 源码与昨日受测ab3693a一致，昨日本SHA已有全量13/13/数字退出0与完整日志。本轮只做发布准备和文档，不重复全量；保留原424pass/6skip及20deselected的未执行范围。
- 包含且仅包含3个普通文件；无软硬链、绝对路径或..成员。gzip解压后tar SHA与每一载荷SHA已本地复核。tar元数据保留旧文件owner/mode，不借发布做权限调整。
- 实物目录：主仓 `scratch/release-monitor-20261020/`；保留xnlh-ops、Go双构建、本地旧版备份、tar/gzip、manifest和只读证据。临时脚本归档为复现材料后删除。

## 四、资金/风控前基线缺口与下一授权

| 必要字段 | 当前证据 |
|---|---|
| 运行SHA、服务节拍 | 本轮只读服务/日志已核，执行前需刷新 |
| capital/equity、持仓完整快照批次 | 仅日志785.76/0仓，不替代数据库精确值 |
| peak_equity、kill switch、consecutive_losses、当日基准 | 本轮未知，未读生产库 |
| Gate完整状态/计算时点、未决键 | 仅历史/日志提示ON，完整状态未知 |

下一步申请的独立动作：允许在生产专属 `/tmp/xnlh-monitor-preflight-20261020/` 中以 `mode=ro` 打开 `/opt/xnlh/data/trading_log.db`，通过SQLite backup API创建本次发布前/后副本，gzip压缩、两级SHA核对、SCP下载，本地以mode=ro核查上述字段后精确清理该专属临时目录。不写业务SQL、不改原库、不重启、不下单。原库WAL事务由SQLite backup保持一致，不对活跃主库使用immutable或直接复制文件。

获得该授权后先补齐前基线，再向用户报备实际部署清单；该backup授权自身不包含文件替换/重启/回滚。部署后副本仅在另获实际部署授权并执行后获取。

## 五、拟发布与回滚操作（均未执行）

实际发布另行授权后，执行前重查3目标旧SHA、unchanged real/app/CSS及服务运行SHA；与本记录漂移则暂停更新报备。以gzip+scp传专属目录，验证压缩层、tar层和包内3文件。严格检查普通成员及路径，不向其他目标解包。

在新建 `/opt/xnlh/backup/monitor-20261020-ab3693a/` 留3份原件、mode/uid/gid及SHA清单；备份已存在时不得盲目复用，需核验其身份。将新3文件以manifest中权限/属主安装到各自同目录 `.stage-ab3693a`，核验新SHA。确认没有需要等待的在途xnlh-ops cron实例后，在边界再次核旧SHA；只停dashboard、确认已停；分别原子rename ops/JS/HTML，再启动dashboard。不得执行会一并重启real的通用deploy入口。

部署后核三目标新SHA、real运行/磁盘SHA及PID未变、collector未重启、dashboard新PID/active；未认证首页/API应401，静态资源服务SHA对清单；浏览器必要时强制刷新以避旧JS缓存。认证验收不读凭据，应由已有授权通道或用户提供会话完成。下一次自然heartbeat验证新ops；不为测试手动运行会改心跳state/外发Telegram的heartbeat命令。日志异常与未完成观测如实登记。

回滚亦须单独批准。回滚只从上述已校验备份同目录stage恢复3文件及各自原权限/属主，原子rename，停启dashboard；不恢复任何数据库，不重启real/collector。当前备份目录和rollback.sh尚未在服务器创建，不能把它写成已有可运行脚本。拟执行命令的完整过程为：核backup清单→同目录install old stage→stop dashboard→mv -T三文件→start dashboard→核旧SHA与引擎运行身份；正式执行前生成并审阅实际rollback脚本。

本方案是监控与展示更新，不以账面空仓作为必要条件强行平仓；若现场已有持仓，应记录并保护它，不能为满足基线制造交易。原自然Gate翻转/首笔成交/滑点等观察项不因发布而完成。

## 六、复现与证据附录

下面manifest为本次实物身份。后续应以它而非手写短SHA构造传输/激活校验。完整原始证据留本地目录；本轮没有生产数据库副本。

```json
{
  "source_commit": "ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632",
  "git_diff_source_empty": true,
  "git_status_clean_at_build": true,
  "prepared_at_utc": "2026-10-20T07:41:26.842284+00:00",
  "server_snapshot_utc": "2026-10-20T07:34:00.990901+00:00",
  "server_payload": [
    {
      "member": "bin/xnlh-ops",
      "target": "/opt/xnlh/bin/xnlh-ops",
      "sha256": "d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062",
      "size": 8240696,
      "mode": "0o755",
      "uid": 0,
      "gid": 0,
      "prior": {
        "sha256": "03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d",
        "size": 8211032,
        "mode": "0o755",
        "uid": 0,
        "gid": 0
      }
    },
    {
      "member": "quant/dashboard/static/js/panel.js",
      "target": "/opt/xnlh/quant/dashboard/static/js/panel.js",
      "sha256": "95e7296f8d89d1ce39392480a1d9ec752258867231ba9cece0fc628a9df90e15",
      "size": 91260,
      "mode": "0o644",
      "uid": 0,
      "gid": 0,
      "prior": {
        "sha256": "1b7ac5772d198cbc029f459ef9fbd447325500da7fa2927c9243a92c78ebad55",
        "size": 87755,
        "mode": "0o644",
        "uid": 0,
        "gid": 0
      }
    },
    {
      "member": "quant/dashboard/templates/terminal_v6.html",
      "target": "/opt/xnlh/quant/dashboard/templates/terminal_v6.html",
      "sha256": "5bdc9b9ac3da5691e20d165b455ac1332347a17b5c1f98b485562f06894b4a96",
      "size": 11667,
      "mode": "0o775",
      "uid": 1000,
      "gid": 1000,
      "prior": {
        "sha256": "9b2ba5de2f8e7c734b5994654b751ce01fc02caf85b4a5ef42d45838ace8fff8",
        "size": 11998,
        "mode": "0o775",
        "uid": 1000,
        "gid": 1000
      }
    }
  ],
  "go_local": {
    "path": "/mnt/d/XNLH/quant-go/bin/xnlh-ctl",
    "sha256": "8f8b96f751b2047977b68703a5c39680f0523d6ff56d743e71016f00615f4291",
    "size": 10883332,
    "prior_sha256": "2ee29a7866ffcdb15f6970a7d2e55898a85bd807c51769cfcd35c8994c1a4056",
    "prior_backup": "/mnt/d/XNLH/scratch/release-monitor-20261020/xnlh-ctl.before-2ee29a7866ff",
    "repeat_build_sha256": "8f8b96f751b2047977b68703a5c39680f0523d6ff56d743e71016f00615f4291",
    "server_install": false,
    "toolchain": "go version go1.22.2 linux/amd64"
  },
  "unchanged_server": {
    "/opt/xnlh/bin/xnlh-real": {
      "sha256": "80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471",
      "size": 8140760,
      "mode": "0o755",
      "uid": 0,
      "gid": 0
    },
    "/opt/xnlh/quant/dashboard/app.py": {
      "sha256": "2e4e7d620e985a5587fb44d197982ddd7002a4e00654c098738096e628beb30d",
      "size": 76516,
      "mode": "0o644",
      "uid": 0,
      "gid": 0
    },
    "/opt/xnlh/quant/dashboard/static/css/panel.css": {
      "sha256": "e1b44b8b27c7960a74344bde8726a02874673c6609516e0567fc0540bb403e1f",
      "size": 25779,
      "mode": "0o775",
      "uid": 1000,
      "gid": 1000
    }
  },
  "tar": {
    "name": "server-monitor-ab3693a.tar",
    "sha256": "1bff7b668f40aaa69020fce97d113481056ea029790da9afadf23bd9842794bc",
    "size": 8355840
  },
  "gzip": {
    "name": "server-monitor-ab3693a.tar.gz",
    "sha256": "6bdc8eded47eddc7282d2ca74aa10071c1d51339d0e096d9ca8b5591c353ca94",
    "size": 3971831
  },
  "smoke": {
    "go_version": {
      "returncode": 0
    },
    "go_help": {
      "returncode": 0
    },
    "ops_help": {
      "returncode": 0
    }
  },
  "deployment_status": "local_go_binary_installed; server_bundle_prepared_not_uploaded; database_baseline_not_authorized"
}
```

### 本轮临时驱动：monitor_release_readonly.py

```python
"""Read-only service/file inspection: no production DB, dotenv, sudo or uploads."""
import json
from pathlib import Path
import subprocess

root=Path('/mnt/d/XNLH')
dest=root/'scratch/release-monitor-20261020'
dest.mkdir(parents=True,exist_ok=True)
remote=r'''
import datetime, hashlib, json, os, pathlib, subprocess
def command(args):
    p=subprocess.run(args,text=True,capture_output=True,timeout=15)
    return {'returncode':p.returncode,'stdout':p.stdout.strip(),'stderr':p.stderr.strip()}
def digest(path):
    try:
        h=hashlib.sha256()
        with open(path,'rb') as f:
            for block in iter(lambda:f.read(1048576),b''):h.update(block)
        s=os.stat(path)
        return {'sha256':h.hexdigest(),'size':s.st_size,'mode':oct(s.st_mode&0o777),'uid':s.st_uid,'gid':s.st_gid}
    except (OSError,ValueError) as e:return {'error':str(e)}
out={'asof_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'services':{},'files':{},'logs':{},'listeners':command(['ss','-ltnp'])}
for service in ('xnlh-real','xnlh-dashboard','xnlh-market-collector'):
    data=command(['systemctl','show',service,'--no-pager','-p','Id','-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestamp','-p','FragmentPath'])
    vals=dict(line.split('=',1) for line in data['stdout'].splitlines() if '=' in line)
    pid=vals.get('MainPID','0')
    if pid.isdigit() and pid!='0':
        vals['running_exe']=digest('/proc/'+pid+'/exe')
        try:vals['exe_path']=os.readlink('/proc/'+pid+'/exe')
        except OSError as e:vals['exe_error']=str(e)
        try:
            args=pathlib.Path('/proc/'+pid+'/cmdline').read_bytes().split(b'\0')
            vals['program_paths']=[x.decode(errors='replace') for x in args if x.startswith((b'/opt/xnlh/',b'/usr/bin/python',b'/usr/local/bin/python'))]
            vals['cwd']=os.readlink('/proc/'+pid+'/cwd')
        except OSError as e:vals['process_path_error']=str(e)
    data['properties']=vals;data.pop('stdout',None);out['services'][service]=data
for rel in ('bin/xnlh-real','bin/xnlh-ops','bin/xnlh-ctl','quant-go/bin/xnlh-ctl','quant/dashboard/app.py','quant/dashboard/static/js/panel.js','quant/dashboard/static/css/panel.css','quant/dashboard/templates/terminal_v6.html'):
    out['files']['/opt/xnlh/'+rel]=digest('/opt/xnlh/'+rel)
for rel in ('trading.log','heartbeat.log','breadth_gate.log'):
    path=pathlib.Path('/opt/xnlh/data/logs')/rel
    out['logs'][rel]=command(['tail','-n','12',str(path)])
    try:out['logs'][rel]['mtime_utc']=datetime.datetime.fromtimestamp(path.stat().st_mtime,datetime.timezone.utc).isoformat()
    except OSError as e:out['logs'][rel]['error']=str(e)
# Only report heartbeat scheduling; never emit unrelated cron/environment assignments.
cron=command(['crontab','-l'])
out['heartbeat_cron']=[line for line in cron.get('stdout','').splitlines() if 'bin/xnlh-ops heartbeat' in line and not line.lstrip().startswith('#')]
out['process_names']=command(['ps','-eo','pid,comm,etime'])
print(json.dumps(out,ensure_ascii=False,indent=2))
'''
options=['ssh','-i',str(Path.home()/'.ssh/xnlh-new'),'-p','2222','-o','BatchMode=yes','-o','ConnectTimeout=8','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=2']
failures=[]
for port in (7897,10808):
    try:
        p=subprocess.run(options+['-o',f'ProxyCommand=nc -X 5 -x 127.0.0.1:{port} %h %p','admin@8.219.7.110','python3 -'],input=remote,text=True,capture_output=True,timeout=55)
        if p.returncode:
            failures.append({'proxy_port':port,'returncode':p.returncode,'error':p.stderr[-500:]})
            continue
        data=json.loads(p.stdout)
        data['proxy_port']=port
        data['connection_failures']=failures
        (dest/'remote-readonly.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
        print(json.dumps({'asof':data['asof_utc'],'services':{k:v['properties'] for k,v in data['services'].items()},'files':data['files'],'heartbeat_cron':data['heartbeat_cron'],'latest_logs':{k:v['stdout'] for k,v in data['logs'].items()}},ensure_ascii=False,indent=2))
        break
    except (subprocess.TimeoutExpired,json.JSONDecodeError) as e:
        failures.append({'proxy_port':port,'error':str(e)})
else:
    (dest/'remote-readonly-errors.json').write_text(json.dumps(failures,ensure_ascii=False,indent=2))
    raise SystemExit('Read-only SSH inspection failed: '+json.dumps(failures,ensure_ascii=False))
```

### 本轮临时驱动：check_release_asset_history.py

```python
import hashlib
import json
from pathlib import Path
import subprocess

root=Path('/mnt/d/XNLH')
report=json.loads((root/'scratch/release-monitor-20261020/remote-readonly.json').read_text())
paths=['quant/dashboard/app.py','quant/dashboard/static/js/panel.js','quant/dashboard/static/css/panel.css','quant/dashboard/templates/terminal_v6.html']
out={}
for path in paths:
    wanted=report['files']['/opt/xnlh/'+path]['sha256']
    commits=subprocess.check_output(['git','log','--all','--format=%H','--',path],cwd=root,text=True).splitlines()
    seen=set();matches=[]
    for commit in commits:
        p=subprocess.run(['git','show',commit+':'+path],cwd=root,capture_output=True)
        if p.returncode:continue
        raw=p.stdout
        digest=hashlib.sha256(raw).hexdigest()
        if digest in seen:continue
        seen.add(digest)
        variants={'raw':raw,'lf':raw.replace(b'\r\n',b'\n'),'crlf':raw.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')}
        for variant,data in variants.items():
            if hashlib.sha256(data).hexdigest()==wanted:
                matches.append({'commit':commit,'variant':variant,'bytes':len(data)})
                break
    current=(root/path).read_bytes()
    out[path]={'remote_sha256':wanted,'current_sha256':hashlib.sha256(current).hexdigest(),'matches':matches}
(root/'scratch/release-monitor-20261020/asset-history.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
```

### 本轮临时驱动：package_monitor_release.py

```python
import datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

root=Path('/mnt/d/XNLH')
source=Path('/mnt/d/XNLH-wt/codex-T-DEP-20261020-monitor-preflight')
out=root/'scratch/release-monitor-20261020'
commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()
assert commit=='ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632'
assert subprocess.check_output(['git','status','--porcelain'],cwd=source,text=True)==''
assert subprocess.check_output(['git','diff',commit],cwd=source,text=True)==''
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
remote=json.loads((out/'remote-readonly.json').read_text())
history=json.loads((out/'asset-history.json').read_text())
manifest={'source_commit':commit,'git_diff_source_empty':True,'git_status_clean_at_build':True,'prepared_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'server_snapshot_utc':remote['asof_utc'],'server_payload':[],'go_local':{},'unchanged_server':{}}
entries=[('bin/xnlh-ops',out/'xnlh-ops',0o755),('quant/dashboard/static/js/panel.js',source/'quant/dashboard/static/js/panel.js',0o644),('quant/dashboard/templates/terminal_v6.html',source/'quant/dashboard/templates/terminal_v6.html',0o775)]
tarpath=out/'server-monitor-ab3693a.tar'
with tarfile.open(tarpath,'w') as tar:
    for member,path,mode in entries:
        prior=remote['files']['/opt/xnlh/'+member]
        data=path.read_bytes();info=tarfile.TarInfo(member);info.size=len(data);info.mode=mode;info.uid=prior['uid'];info.gid=prior['gid'];info.mtime=0
        tar.addfile(info,io.BytesIO(data))
        manifest['server_payload'].append({'member':member,'target':'/opt/xnlh/'+member,'sha256':sha(path),'size':len(data),'mode':oct(mode),'uid':prior['uid'],'gid':prior['gid'],'prior':prior})
gzpath=Path(str(tarpath)+'.gz')
with gzpath.open('wb') as dest:
    with gzip.GzipFile(filename='',mode='wb',fileobj=dest,mtime=0) as gz:gz.write(tarpath.read_bytes())
assert gzip.decompress(gzpath.read_bytes())==tarpath.read_bytes()
with tarfile.open(fileobj=io.BytesIO(gzip.decompress(gzpath.read_bytes())),mode='r:') as tar:
    assert tar.getnames()==[x[0] for x in entries]
    assert all(m.isfile() for m in tar.getmembers())
    for item in manifest['server_payload']:
        assert hashlib.sha256(tar.extractfile(item['member']).read()).hexdigest()==item['sha256']
manifest['tar']={'name':tarpath.name,'sha256':sha(tarpath),'size':tarpath.stat().st_size}
manifest['gzip']={'name':gzpath.name,'sha256':sha(gzpath),'size':gzpath.stat().st_size}
for path in ('/opt/xnlh/bin/xnlh-real','/opt/xnlh/quant/dashboard/app.py','/opt/xnlh/quant/dashboard/static/css/panel.css'):
    manifest['unchanged_server'][path]=remote['files'][path]
local_bin=root/'quant-go/bin/xnlh-ctl'
assert not local_bin.is_symlink()
assert local_bin.resolve().is_relative_to(root.resolve())
assert subprocess.run(['git','check-ignore',str(local_bin.relative_to(root))],cwd=root,capture_output=True).returncode==0
previous=json.loads((out/'manifest.json').read_text()) if (out/'manifest.json').exists() else None
if previous and sha(local_bin)==sha(out/'xnlh-ctl') and previous['source_commit']==commit:
    prior_hash=previous['go_local']['prior_sha256'];backup=Path(previous['go_local']['prior_backup'])
    assert sha(backup)==prior_hash
else:
    prior_hash=sha(local_bin)
    backup=out/('xnlh-ctl.before-'+prior_hash[:12])
    shutil.copy2(local_bin,backup)
    stage=local_bin.with_name('.xnlh-ctl.codex-stage')
    shutil.copyfile(out/'xnlh-ctl',stage);stage.chmod(0o755)
    assert sha(stage)==sha(out/'xnlh-ctl')
    os.replace(stage,local_bin)
assert sha(local_bin)==sha(out/'xnlh-ctl')
manifest['go_local']={'path':str(local_bin),'sha256':sha(local_bin),'size':local_bin.stat().st_size,'prior_sha256':prior_hash,'prior_backup':str(backup),'repeat_build_sha256':sha(out/'xnlh-ctl-repeat'),'server_install':False,'toolchain':subprocess.check_output(['go','version'],text=True).strip()}
assert manifest['go_local']['sha256']==manifest['go_local']['repeat_build_sha256']
with tempfile.TemporaryDirectory(dir=out,prefix='help-') as private:
    checks={}
    for name,args in {'go_version':[str(local_bin),'version'],'go_help':[str(local_bin),'--help'],'ops_help':[str(out/'xnlh-ops'),'heartbeat','--help']}.items():
        env=os.environ.copy();env.update(TELEGRAM_BOT_TOKEN='',TELEGRAM_CHAT_ID='')
        p=subprocess.run(args,cwd=private,env=env,text=True,capture_output=True,timeout=15)
        assert p.returncode==0,(name,p.stderr)
        checks[name]={'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
manifest['smoke']=checks
manifest['deployment_status']='local_go_binary_installed; server_bundle_prepared_not_uploaded; database_baseline_not_authorized'
(out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
print(json.dumps(manifest,ensure_ascii=False,indent=2))
```
