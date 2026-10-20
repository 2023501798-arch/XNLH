# 2026-10-20 监控与面板修复发布及收据（codex）

## 当前结果与授权状态

任务 `T-DEP-20261020-MONITOR`；用户要求codex直接接手后续工作。本轮已完成本地构建/验证、本地Go更新、云端只读取证、获准账本backup与三文件发布。用户在单独批准账本取证后，再针对具体三文件上传/备份/原子替换、仅停启dashboard及部署前后backup回复“允许”；实际发布08:08:37–08:10:40 UTC完成并核验。未替换/停启real或collector、未读取凭据、未试单或回滚。细节与限制见第八节。

业务来源固定 `ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632`。构建前worktree正位于该提交，`git status --porcelain`及`git diff ab3693a`均为空，包生成器也强断言；之后才纳入昨日上下文文档50017c4（本分支重放为17ad68f）及本准备记录，业务输入未再改动。当前分支的文档差分不冒称为当时源码脏构建。

当前状态：`deployed_verified_pending_document_merge`。三文件已上线，交易引擎运行身份不变；最终08:10快照与两份发布前后副本有完整收据。文档候选尚未合main，回滚未授权/未执行；不把本次快照或离线测试推论为真实开仓/止损事件已验收。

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

### 已于08:08:37 UTC发布：服务器仅3个载荷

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

## 四、07:44阶段的前基线缺口（历史；现已由第七节补齐）

| 必要字段 | 当前证据 |
|---|---|
| 运行SHA、服务节拍 | 本轮只读服务/日志已核，执行前需刷新 |
| capital/equity、持仓完整快照批次 | 仅日志785.76/0仓，不替代数据库精确值 |
| peak_equity、kill switch、consecutive_losses、当日基准 | 本轮未知，未读生产库 |
| Gate完整状态/计算时点、未决键 | 仅历史/日志提示ON，完整状态未知 |

下一步申请的独立动作：允许在生产专属 `/tmp/xnlh-monitor-preflight-20261020/` 中以 `mode=ro` 打开 `/opt/xnlh/data/trading_log.db`，通过SQLite backup API创建本次发布前/后副本，gzip压缩、两级SHA核对、SCP下载，本地以mode=ro核查上述字段后精确清理该专属临时目录。不写业务SQL、不改原库、不重启、不下单。原库WAL事务由SQLite backup保持一致，不对活跃主库使用immutable或直接复制文件。

获得该授权后先补齐前基线，再向用户报备实际部署清单；该backup授权自身不包含文件替换/重启/回滚。部署后副本仅在另获实际部署授权并执行后获取。

## 五、发布前拟定操作（历史；正式执行及未执行回滚边界见第八节）

实际发布另行授权后，执行前重查3目标旧SHA、unchanged real/app/CSS及服务运行SHA；与本记录漂移则暂停更新报备。以gzip+scp传专属目录，验证压缩层、tar层和包内3文件。严格检查普通成员及路径，不向其他目标解包。

在新建 `/opt/xnlh/backup/monitor-20261020-ab3693a/` 留3份原件、mode/uid/gid及SHA清单；备份已存在时不得盲目复用，需核验其身份。将新3文件以manifest中权限/属主安装到各自同目录 `.stage-ab3693a`，核验新SHA。确认没有需要等待的在途xnlh-ops cron实例后，在边界再次核旧SHA；只停dashboard、确认已停；分别原子rename ops/JS/HTML，再启动dashboard。不得执行会一并重启real的通用deploy入口。

部署后核三目标新SHA、real运行/磁盘SHA及PID未变、collector未重启、dashboard新PID/active；未认证首页/API应401，静态资源服务SHA对清单；浏览器必要时强制刷新以避旧JS缓存。认证验收不读凭据，应由已有授权通道或用户提供会话完成。下一次自然heartbeat验证新ops；不为测试手动运行会改心跳state/外发Telegram的heartbeat命令。日志异常与未完成观测如实登记。

回滚亦须单独批准。回滚只从上述已校验备份同目录stage恢复3文件及各自原权限/属主，原子rename，停启dashboard；不恢复任何数据库，不重启real/collector。此处为发布前计划：当时尚未在服务器创建备份；正式发布后备份目录已落地并核验（第八节），回滚载荷仍仅在本地，未在云端放回滚脚本或执行回滚。拟执行命令的完整过程为：核backup清单→同目录install old stage→stop dashboard→mv -T三文件→start dashboard→核旧SHA与引擎运行身份；正式执行前生成并审阅实际rollback脚本。

本方案是监控与展示更新，不以账面空仓作为必要条件强行平仓；若现场已有持仓，应记录并保护它，不能为满足基线制造交易。原自然Gate翻转/首笔成交/滑点等观察项不因发布而完成。

## 六、复现与证据附录

下面manifest为本次实物身份。后续应以它而非手写短SHA构造传输/激活校验。完整原始证据留本地目录；第六节为07:44阶段归档，后续已授权账本副本证据见第七节。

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


## 七、已授权的账本副本核查（2026-10-20 07:57:44 UTC登记）

用户在本会话针对“只取交易库只读副本、核查并精确清理临时目录；不包含部署或重启”的具体请求回复“允许”。批准消息精确时间未由宿主提供；不以操作时间代替批准时间，不把本条扩成部署/回滚授权。

1. 服务器 `/tmp/xnlh-monitor-preflight-20261020/` 以0700首次创建；源库只用 `file:/opt/xnlh/data/trading_log.db?mode=ro` 连接并调用SQLite backup API，不执行业务查询或写入，完整快照时间 `2026-10-20T07:52:27.823955+00:00` → `2026-10-20T07:52:27.875671+00:00`。
2. 原库在线写入无需停服。所有业务SQL只在本地下载的独立副本上以 `mode=ro&immutable=1` 执行（immutable只用于已闭合副本），完整性检查返回ok；查询后本地副本SHA不变。
3. 初次SCP连接banner超时；一次显式重试误用SOCKS5后再次超时。读取现有代理选择脚本确认7897为HTTP CONNECT，纠正为 `nc -X connect` 后下载同一份固定副本成功。未重新生成备份，也未将失败解释为生产故障。
4. 仅下载gzip并核验压缩层SHA/大小，再解压核验数据库SHA/大小；本地验完后精确删除远端这两个已知普通文件并rmdir，清理收据removed=true；未递归删除其他路径。

| 证据 | 字节数 | SHA256 |
|---|---:|---|
| trading_log_preflight.db | 16625664 | 6a2cfa08daad285c38d0fb5c8e087377b104cbd2585849e7847802b0a691241d |
| trading_log_preflight.db.gz | 2547567 | 70c7dd61f10cf0cb2857ee19aaa4147b8811491635b98bfbf967e48491eae161 |

| 基线字段 | 本地只读副本实测 |
|---|---|
| 最新equity/capital | 2026-10-20 07:52:20 UTC，均785.76031，positions=0 |
| equity节拍 | 07:46:26–07:52:20 UTC，12行/11间隔，30–34秒，资金/权益逐行相同 |
| 持仓完整批次 | 2026-10-20 07:52:20 UTC，仅id86188 / __FLAT__ / size0 / notional0 |
| peak_equity | 805.651642 |
| 熔断 | stopped=0，reason空 |
| 连亏 | 0 |
| 当日基准/anchor | 785.76031 / 2026-10-20 |
| shadow_state exposure_pct / capital | 0 / 785.76031 |
| Gate | ON，asof=2026-10-20 06:00:00 UTC，b_now=0.1286，drop_pp=-4.3，needs_human=True，resume=null |
| 在途/待撤/SL身份键 | entry_inflight_ / sl_inflight_ / pending_sl_cancel_ / sl_cloid_ 共0项 |
| 成交 | 总20笔，最新2026-09-28 06:00:00 KORU SHORT/eod；本快照未见新成交 |
| 池 | CRWV/GME/HIMS/SAMSUNG/SOXL，各weight0.2，updated_at=2026-10-13 12:17:40 UTC |

不将缺失shadow_state.equity误报为0：权益权威来源是equity表；param_hash也没有同名shadow键，本轮不以缺键推断参数变动。上述无未决键仅为账面状态，未核交易所实时账户/挂单。

取副本相邻的只读服务快照：real/dashboard/collector均active/running、NRestarts0；PID分别2581079/2358253/1755712。real运行/proc/exe与磁盘均 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`，旧ops仍 `03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d`。heartbeat最新OK 07:50:01 UTC；交易日志最新07:52:20 UTC，日志资金与副本一致。没有部署导致的版本/PID变化。

原始本地证据：主仓 `scratch/release-monitor-20261020/baseline/` 下 `remote-backup-receipt.json`、`baseline-verification.json`、`cleanup-receipt.json`及db/gzip。副本属于本批发布证据，不因临时脚本清理而删除。

### 正式发布待批准范围（未执行）

- 来源/构建/3载荷SHA继续采用第二、三节与manifest；生产真实交易引擎/collector不替换、不停启，配置/cron/策略/Gate不改。
- 拟申请：经gzip+SCP上传3文件包，复核两层及逐文件SHA；创建全新原件备份目录 `/opt/xnlh/backup/monitor-20261020-ab3693a/` 并保存三文件及元数据；同目录stage、硬断言旧文件与服务身份；只停启dashboard使共享资源一致生效；逐文件原子替换，核对新SHA、引擎原PID/运行摘要不变和新dashboard状态；等待自然heartbeat，不手动触发告警。
- 为避免沿用过期快照，正式发布授权应明确包含执行前刷新及执行后交易库backup下载比对/精确清理，仍不写业务SQL。若未经新授权，不额外取新生产库副本。
- 需要root权限的文件安装/属主和dashboard控制仅通过当批获准sudo执行；不安装组件、不读取.env或凭据、不试单。认证后的面板浏览尚未有会话，不以401冒称认证接口验收已通过。
- 回滚单独批准。本地精确回滚载荷 `scratch/release-monitor-20261020/rollback_monitor.py`，SHA256 `ad9550260ad9fb18c9f60401561f8adc80503cf4e9aca6dae01c796e42ba7662`；语法解析通过且3组文件路径、旧/新SHA与mode/uid/gid已与manifest逐项校验，未在生产执行，未冒称做过生产回滚演练。未来激活时须按该脚本要求将原件保存为备份目录下同名相对路径。

经单独授权后的回滚命令（当前不要执行）：

```bash
ssh -p 2222 -o BatchMode=yes xnlh-aliyun sudo -n python3 - < scratch/release-monitor-20261020/rollback_monitor.py
```

该回滚先校验3原件及当前文件身份、stage全部旧件，再停dashboard/原子恢复/启动dashboard；不恢复库，不停启real，要求real PID与运行摘要前后一致。若中途错误退出，保留现场并报告，不自动扩大动作。

### 本次取证脚本归档（本地临时文件随用随清）

```python
import gzip
import hashlib
import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/mnt/d/XNLH/scratch/release-monitor-20261020/baseline')
ROOT.mkdir(exist_ok=True)
REMOTE = '/tmp/xnlh-monitor-preflight-20261020'
REMOTE_PROGRAM = r'''
import gzip, hashlib, json, os, sqlite3, subprocess
from datetime import datetime, timezone
from pathlib import Path
d = Path('/tmp/xnlh-monitor-preflight-20261020')
assert str(d) == '/tmp/xnlh-monitor-preflight-20261020'
d.mkdir(mode=0o700, exist_ok=False)
start = datetime.now(timezone.utc).isoformat()
dest = d / 'trading_log_preflight.db'
src = sqlite3.connect('file:/opt/xnlh/data/trading_log.db?mode=ro', uri=True, timeout=30)
out = sqlite3.connect(str(dest))
try:
    src.backup(out, pages=256, sleep=0.05)
finally:
    out.close()
    src.close()
end = datetime.now(timezone.utc).isoformat()
packed = d / 'trading_log_preflight.db.gz'
with dest.open('rb') as inp, packed.open('xb') as raw:
    with gzip.GzipFile(filename='', fileobj=raw, mode='wb', mtime=0, compresslevel=9) as z:
        for chunk in iter(lambda: inp.read(1024*1024), b''):
            z.write(chunk)
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return {'name':p.name, 'size':p.stat().st_size, 'sha256':h.hexdigest()}
def cmd(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=15)
    if p.returncode != 0: raise RuntimeError('read-only command failed: '+repr(args)+': '+p.stderr)
    return p.stdout.strip()
services={}
for service in ['xnlh-real','xnlh-dashboard','xnlh-market-collector']:
    fields=cmd(['systemctl','show',service,'-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestamp'])
    services[service]=dict(line.split('=',1) for line in fields.splitlines())
pid=services['xnlh-real']['MainPID']
assert int(pid)>0
real_exe=Path('/proc')/pid/'exe'
print(json.dumps({'backup_started_utc':start,'backup_finished_utc':end,
    'raw':digest(dest),'gzip':digest(packed),'services':services,
    'running_real':digest(real_exe),
    'disk_real':digest(Path('/opt/xnlh/bin/xnlh-real')),
    'disk_ops':digest(Path('/opt/xnlh/bin/xnlh-ops')),
    'trading_log_tail':cmd(['tail','-n','14','/opt/xnlh/data/logs/trading.log']),
    'heartbeat_tail':cmd(['tail','-n','10','/opt/xnlh/data/logs/heartbeat.log'])},ensure_ascii=False))
'''

def execute(args, **kwargs):
    p = subprocess.run(args, capture_output=True, text=True, timeout=180, **kwargs)
    if p.returncode:
        raise RuntimeError(f'Command failed ({p.returncode}): {args!r}\n{p.stderr}')
    return p.stdout

receipt_path = ROOT / 'remote-backup-receipt.json'
if receipt_path.exists():
    receipt = json.loads(receipt_path.read_text())
else:
    receipt = json.loads(execute(['ssh', '-p', '2222', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=20', 'xnlh-aliyun', 'python3', '-'], input=REMOTE_PROGRAM))
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n')
packed = ROOT / receipt['gzip']['name']
execute(['scp','-O','-C','-P','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p',f'xnlh-aliyun:{REMOTE}/{packed.name}',str(packed)])
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
assert packed.stat().st_size == receipt['gzip']['size']
assert digest(packed) == receipt['gzip']['sha256']
dest = ROOT / receipt['raw']['name']
with gzip.open(packed, 'rb') as z, dest.open('xb') as out:
    while chunk := z.read(1024*1024): out.write(chunk)
assert dest.stat().st_size == receipt['raw']['size']
assert digest(dest) == receipt['raw']['sha256']
con = sqlite3.connect(dest.as_uri()+'?mode=ro&immutable=1', uri=True)
con.row_factory = sqlite3.Row
def rows(sql, params=()):
    return [dict(r) for r in con.execute(sql, params)]
integrity = [r[0] for r in con.execute('PRAGMA integrity_check')]
assert integrity == ['ok'], integrity
tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
keys = ['peak_equity','kill_switch_stopped','kill_switch_reason','consecutive_losses','day_start_equity','daily_anchor_day','exposure_pct','capital','equity','breadth_gate_state','param_hash']
state = {}
for key in keys:
    result=con.execute('SELECT value FROM shadow_state WHERE key=?',(key,)).fetchone()
    state[key]={'present':result is not None,'value':None if result is None else result[0]}
latest=rows('SELECT * FROM equity ORDER BY ts DESC LIMIT 12')
snap_ts=con.execute('SELECT MAX(ts) FROM position_snapshots').fetchone()[0]
snap=rows('SELECT * FROM position_snapshots WHERE ts=? ORDER BY symbol,id',(snap_ts,))
pending_keys = [r[0] for r in con.execute('SELECT key FROM shadow_state') if r[0].startswith(('entry_inflight_','sl_inflight_','pending_sl_cancel_','sl_cloid_'))]
trade_columns = [r[1] for r in con.execute('PRAGMA table_info(trades)')]
trade_fields = [name for name in ['ts','symbol','direction','entry_time','exit_time','exit_type','pnl'] if name in trade_columns]
trades=rows('SELECT '+','.join(trade_fields)+' FROM trades ORDER BY ts DESC LIMIT 1')
cadence=[]
for a,b in zip(latest,latest[1:]):
    cadence.append((datetime.strptime(a['ts'],'%Y-%m-%d %H:%M:%S')-datetime.strptime(b['ts'],'%Y-%m-%d %H:%M:%S')).total_seconds())
result={'verified_at_utc':datetime.now(timezone.utc).isoformat(),'backup_started_utc':receipt['backup_started_utc'],'backup_finished_utc':receipt['backup_finished_utc'],
    'raw':receipt['raw'],'gzip':receipt['gzip'],'integrity_check':integrity,'tables':tables,
    'state':state,'equity_latest_12':latest,'equity_intervals_seconds':cadence,
    'positions_latest_batch_ts':snap_ts,'positions_latest_batch':snap,
    'pending_key_count':len(pending_keys),'pending_key_names':pending_keys,
    'trade_count':con.execute('SELECT COUNT(*) FROM trades').fetchone()[0],'latest_trade':trades,
    'pool':rows('SELECT symbol,config,updated_at FROM pool_symbols ORDER BY symbol'),
    'boundary':'账面副本，不证明交易所实时持仓/挂单；部署/重启/回滚未授权'}
con.close()
assert digest(dest)==receipt['raw']['sha256'], 'Local read-only inspection changed backup'
(ROOT/'baseline-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
# Precise cleanup only after both transfer hashes and local integrity have passed.
cleanup = r'''
from pathlib import Path
import json
d=Path('/tmp/xnlh-monitor-preflight-20261020')
assert str(d.resolve())=='/tmp/xnlh-monitor-preflight-20261020' and not d.is_symlink()
expected={'trading_log_preflight.db','trading_log_preflight.db.gz'}
assert {p.name for p in d.iterdir()}==expected
for name in sorted(expected):
    p=d/name
    assert p.is_file() and not p.is_symlink()
    p.unlink()
d.rmdir()
assert not d.exists()
print(json.dumps({'remote_temp_directory':str(d),'removed':True}))
'''
clean=json.loads(execute(['ssh','-p','2222','-o','BatchMode=yes','-o','ConnectTimeout=10','xnlh-aliyun','python3','-'],input=cleanup))
(ROOT/'cleanup-receipt.json').write_text(json.dumps(clean,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(clean))
```

### 固化的回滚载荷（本地待批准发布物，非已执行记录）

```python
"""Production rollback payload: run only after explicit per-batch user approval.

Transport via SSH stdin to sudo -n python3 -, never run locally.
"""
import hashlib
import os
import subprocess
from pathlib import Path

BASE = Path('/opt/xnlh')
BACKUP = BASE / 'backup/monitor-20261020-ab3693a'
REAL_SHA = '80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471'
FILES = [
    ('bin/xnlh-ops', '03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d', 'd6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062', 0o755, 0, 0),
    ('quant/dashboard/static/js/panel.js', '1b7ac5772d198cbc029f459ef9fbd447325500da7fa2927c9243a92c78ebad55', '95e7296f8d89d1ce39392480a1d9ec752258867231ba9cece0fc628a9df90e15', 0o644, 0, 0),
    ('quant/dashboard/templates/terminal_v6.html', '9b2ba5de2f8e7c734b5994654b751ce01fc02caf85b4a5ef42d45838ace8fff8', '5bdc9b9ac3da5691e20d165b455ac1332347a17b5c1f98b485562f06894b4a96', 0o775, 1000, 1000),
]

def check(condition, message):
    if not condition:
        raise RuntimeError(message)

def sha(path):
    check(path.is_file(), f'Not a regular file: {path}')
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()

def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=30).stdout.strip()

def engine_identity():
    check(command('systemctl', 'is-active', 'xnlh-real') == 'active', 'Engine is not active')
    pid = int(command('systemctl', 'show', 'xnlh-real', '-p', 'MainPID', '--value'))
    check(pid > 0, 'Invalid engine PID')
    check(sha(BASE/'bin/xnlh-real') == REAL_SHA, 'Engine disk identity drift')
    check(sha(Path('/proc')/str(pid)/'exe') == REAL_SHA, 'Engine running identity drift')
    return pid

check(os.geteuid() == 0, 'Requires explicitly authorized sudo execution on production')
check(BASE.resolve() == BASE and BACKUP.resolve() == BACKUP, 'Unexpected or symlinked base/backup')
pid_before = engine_identity()
stages = []
for rel, old, new, mode, uid, gid in FILES:
    target, backup = BASE/rel, BACKUP/rel
    check(target.resolve() == target and backup.resolve() == backup, 'Symlinked rollback path')
    check(sha(backup) == old, f'Invalid original backup: {rel}')
    check(sha(target) in (old, new), f'Unexpected deployed target: {rel}')
    stage = target.with_name(target.name+'.rollback-stage-ab3693a')
    with stage.open('xb') as out, backup.open('rb') as inp:
        for chunk in iter(lambda: inp.read(1024*1024), b''):
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(stage, mode)
    os.chown(stage, uid, gid)
    check(sha(stage) == old, f'Rollback stage mismatch: {rel}')
    stages.append((stage, target, old, mode, uid, gid))
check(engine_identity() == pid_before, 'Engine changed during rollback preparation')
# All three old payloads are staged and verified before dashboard is stopped.
command('systemctl', 'stop', 'xnlh-dashboard')
check(command('systemctl', 'show', 'xnlh-dashboard', '-p', 'MainPID', '--value') == '0', 'Dashboard did not stop')
check(command('systemctl', 'show', 'xnlh-dashboard', '-p', 'ActiveState', '--value') == 'inactive', 'Dashboard still active')
for stage, target, old, mode, uid, gid in stages:
    os.replace(stage, target)
    check(sha(target) == old, f'Restored hash mismatch: {target}')
    info = target.stat()
    check((info.st_mode & 0o777, info.st_uid, info.st_gid) == (mode, uid, gid), 'Restored metadata mismatch')
command('systemctl', 'start', 'xnlh-dashboard')
check(command('systemctl', 'is-active', 'xnlh-dashboard') == 'active', 'Restored dashboard is not active')
check(engine_identity() == pid_before, 'Engine identity changed')
print('Rollback restored three original files; dashboard active; trading engine unchanged.')
```


## 八、已授权生产部署与限定核验（2026-10-20 08:12:47 UTC登记）

### 执行范围和时序

用户在本会话对前述具体上传/备份/原子替换三文件、仅重启面板并取部署前后副本核对的请求再次回复“允许”。此为第二次明确授权，涵盖必要sudo安装/属主与dashboard控制；没有授权main合入或回滚。批准消息精确时刻宿主未提供，以下为实际操作时间。

| 阶段 | 实测收据 |
|---|---|
| 部署前刷新 | 08:06:12 UTC源库mode=ro backup，08:05:46最新权益/持仓批次；逐项旧目标、real运行SHA/PID、三服务与无run_daily/在途ops核查通过 |
| 上传与stage | 08:08:09 UTC，gzip/tar/三成员SHA、类型、size/mode/uid/gid全通过；原件已留备份，同目录3个stage身份全通过；dashboard仍为旧PID2358253 |
| 停面板前复核 | 08:08:37.891 UTC再次旧SHA/服务/backup/stage全部硬断言通过，并写activation.jsonl |
| 停启及替换 | 08:08:37.943确认dashboard inactive/MainPID0；08:08:37.970–.974分别原子替换ops/JS/HTML；08:08:40.056核对dashboard active，新PID2613783（systemd启动08:08:37） |
| 部署后副本 | 08:09:13 UTC backup，最新权益/快照08:08:57；两级摘要、integrity ok、只读不变性及前后业务字段比较全通过 |
| 自然心跳 | 08:10:01 UTC按既有cron自然运行新ops，日志[OK]；未手动调用heartbeat、未人为触发故障/通知 |
| 最终只读复核 | 08:10:21 UTC三目标新身份、backup manifest、零stage残留、三服务active均通过；real PID2581079与collector PID1755712及NRestarts0/启动时间均与部署前相同 |
| 清理 | 08:10:40 UTC精确删除临时目录中2份db/2份gzip/1个发布gzip并rmdir；原件backup与本地证据保留 |

不把stop确认到start确认约2.1秒称作精确用户可感知中断；未采集完整连续HTTP探测窗口。交易日志08:01:59–08:10:04窗口心跳连续，展示资金785.76/0仓；没有因此宣称长期无故障。

### 发布物和不变量

三文件新SHA/大小/权限/属主与第二节manifest完全相同；后核 `xnlh-ops=d6141b1f...`，JS `95e7296f...`，HTML `5bdc9b9a...`。real运行/proc/exe和磁盘均仍为 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`；app.py/CSS SHA及元数据未变。仅dashboard由2358253变为2613783；没有创建Go服务或更改cron/参数/认证/Gate。

备份目录实际存在：`/opt/xnlh/backup/monitor-20261020-ab3693a`，内含同名相对路径下的3原件及manifest.json；原件3/3与旧manifest逐项一致。backup manifest SHA256 `9df121fc0e72e1c594c89c7338e8f80afd063c6d2e5998e9aead5923b7172d89`。activation.jsonl逐步落盘并在本地observe收据留存。第七节本地回滚载荷与实际备份布局一致；回滚未执行、未做生产回滚演练，仍需单独授权。

### 部署前后数据库核验

| 项目 | 部署前before | 部署后after |
|---|---|---|
| backup起/止UTC | 2026-10-20T08:06:12.884388+00:00 / 2026-10-20T08:06:12.922102+00:00 | 2026-10-20T08:09:13.113559+00:00 / 2026-10-20T08:09:13.152342+00:00 |
| 最新权益/持仓批次UTC | 2026-10-20 08:05:46 | 2026-10-20 08:08:57 |
| 数据库字节数 | 16629760 | 16629760 |
| 数据库SHA256 | 302564d5ab46a6fe2032d2ae626e94561cf2e560382da26e3cdc67860e404866 | 89b0dee5592626a6cd121b52850fcec186aa40fd791b3fe601f764399e4c2386 |
| gzip字节数 | 2548336 | 2548475 |
| gzip SHA256 | 4dcae054496127687ed8dd88d196a9e9cb75272aa66567de46238fe6b0462765 | 97205dfe9f0d00497c074c255bb324e2cb67d5b435efcf4e09d221695852176e |
| integrity/本地读后SHA | ok /不变 | ok /不变 |

业务比较字典逐字段一致：capital/equity=785.76031、positions0；peak805.651642、熔断0/reason空、连亏0、日基准785.76031/anchor2026-10-20、exposure0；Gate完整JSON一致（ON、asof06:00、b_now0.1286、drop_pp-4.3、needs_human true）；四类未决/SL身份键均0。20笔成交、最新09-28KORU、5标的池config/updated_at亦一致。并非库文件字节一致：真实引擎持续写入心跳/快照，所以SHA不同属预期，未恢复或覆盖任何生产库。交易所实时账户/挂单仍未核查。

### 面板与验收范围

本机通过SSH到生产回环请求 `/`、`/api/equity`、`/api/engine_config` 均返回401，确认未认证拒绝；没有读取.env/进程环境或绕过认证。认证后页面/接口尚未用真实会话验证，不把401等同于功能全验。上线源码与本轮已验的共享资源及Flask兼容测试一致；用户浏览器如缓存旧页面需强制刷新。

本次未改业务源码、未重跑全量门禁，复用固定ab3693a已有13/13及前述定向测试。未关闭Q1/L3证据缺口；自然开仓、保护与成交观察仍按真实事件取证。此次只完成监控/展示相关发布。

### 原始证据与可复现操作

主仓 `scratch/release-monitor-20261020/deployment/` 留pre/stage/activate/post/observe/cleanup JSON、每一步subprocess直捕的数字退出码与stdout/stderr、before/after db/gzip、两份verified JSON、comparison与最终deployment-receipt.json。传输和操作原始记录未手工替换，所有本次步骤实际退出0。发布包manifest中先前状态字段是构建时快照，当前部署状态以本节及最终收据为准。

以下为本次实际执行驱动；调用顺序 `pre → stage → activate → post → observe → cleanup`，每阶段独立命令返回后检查再进入下一阶段。没有SSH失败自动重放激活或自动回滚逻辑，错误保留现场。已归档后删除scratch中的一次性驱动。

```python
"""Authorized monitor-only rollout; each mutation phase is invoked separately."""
import gzip
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path('/mnt/d/XNLH/scratch/release-monitor-20261020')
OUT=ROOT/'deployment'
OUT.mkdir(exist_ok=True)
M=json.loads((ROOT/'manifest.json').read_text())
TEMP='/tmp/xnlh-monitor-deploy-20261020-ab3693a'
SSH=['ssh','-p','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p','xnlh-aliyun']
SCP=['scp','-O','-C','-P','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p']

def check(ok,message):
    if not ok: raise RuntimeError(message)

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def record(name,value):
    p=OUT/(name+'.json')
    with p.open('x') as f: json.dump(value,f,ensure_ascii=False,indent=2); f.write('\n')

def run(args,script=None,name=None):
    p=subprocess.run(args,input=script,capture_output=True,text=True,timeout=150)
    if name:
        record(name+'-transport',{'at_utc':datetime.now(timezone.utc).isoformat(),'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
    check(p.returncode==0,f'Failed {name or args[0]}: {p.stderr}\n{p.stdout}')
    return p.stdout

COMMON='''
import gzip, hashlib, io, json, os, shutil, sqlite3, subprocess, tarfile, time, urllib.request, urllib.error
from datetime import datetime, timezone
from pathlib import Path
M = json.loads(MANIFEST_JSON)
BASE = Path('/opt/xnlh')
TEMP = Path('/tmp/xnlh-monitor-deploy-20261020-ab3693a')
BACKUP = BASE/'backup/monitor-20261020-ab3693a'
REAL_PID='2581079'
COLLECTOR_PID='1755712'
OLD_DASH_PID='2358253'
def check(ok,message):
    if not ok: raise RuntimeError(message)
def now(): return datetime.now(timezone.utc).isoformat()
def safe(path):
    check(path.resolve()==path and not path.is_symlink(),f'Unexpected/symlink path: {path}')
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def info(path):
    s=path.stat()
    return {'sha256':sha(path),'size':s.st_size,'mode':oct(s.st_mode & 0o777),'uid':s.st_uid,'gid':s.st_gid}
def command(*args):
    return subprocess.run(args,check=True,capture_output=True,text=True,timeout=30).stdout.strip()
def services():
    result={}
    for unit in ('xnlh-real','xnlh-dashboard','xnlh-market-collector'):
        text=command('systemctl','show',unit,'-p','MainPID','-p','ActiveState','-p','SubState','-p','NRestarts','-p','ExecMainStartTimestamp')
        result[unit]=dict(line.split('=',1) for line in text.splitlines())
    return result
def running_ops():
    found=[]
    for p in Path('/proc').iterdir():
        if p.name.isdecimal():
            try:
                if (p/'comm').read_text().strip()=='xnlh-ops':found.append(p.name)
            except (FileNotFoundError,PermissionError,ProcessLookupError):pass
    return found
def unchanged():
    states=services()
    for unit in ('xnlh-real','xnlh-market-collector'):
        check(states[unit]['ActiveState']=='active' and states[unit]['SubState']=='running',f'{unit} not active/running')
        check(states[unit]['NRestarts']=='0',f'{unit} restart count drift')
    check(states['xnlh-real']['MainPID']==REAL_PID,'Engine PID drift')
    check(states['xnlh-market-collector']['MainPID']==COLLECTOR_PID,'Collector PID drift')
    expected=M['unchanged_server']['/opt/xnlh/bin/xnlh-real']['sha256']
    check(sha(Path('/proc')/REAL_PID/'exe')==expected,'Engine running SHA drift')
    for name,expected_info in M['unchanged_server'].items():
        p=Path(name);safe(p);check(info(p)==expected_info,f'Unchanged file drift: {name}')
    return states
def old_targets():
    state=unchanged()
    check(state['xnlh-dashboard']['ActiveState']=='active' and state['xnlh-dashboard']['MainPID']==OLD_DASH_PID,'Dashboard identity drift before activation')
    check(not running_ops(),'An ops cron instance is still running; wait before retrying')
    check(not any('run_daily' in (p/'cmdline').read_bytes().decode(errors='replace') for p in Path('/proc').iterdir() if p.name.isdecimal() and p.name!=str(os.getpid()) and (p/'cmdline').exists()),'run_daily is active')
    for item in M['server_payload']:
        p=Path(item['target']);safe(p);check(info(p)==item['prior'],f'Old target drift: {p}')
    return state
def backup_db(label):
    path=TEMP/(label+'.db')
    check(not path.exists(),'Backup already exists; refuse to overwrite evidence')
    start=now()
    src=sqlite3.connect('file:/opt/xnlh/data/trading_log.db?mode=ro',uri=True,timeout=30)
    dst=sqlite3.connect(str(path))
    try:src.backup(dst,pages=256,sleep=0.05)
    finally:dst.close();src.close()
    end=now()
    packed=TEMP/(label+'.db.gz')
    with path.open('rb') as inp,packed.open('xb') as out:
        with gzip.GzipFile(filename='',fileobj=out,mode='wb',mtime=0,compresslevel=9) as z:
            for b in iter(lambda:inp.read(1024*1024),b''):z.write(b)
    return {'started_utc':start,'finished_utc':end,'raw':{'name':path.name,'size':path.stat().st_size,'sha256':sha(path)},'gzip':{'name':packed.name,'size':packed.stat().st_size,'sha256':sha(packed)}}
def target_state():return {i['target']:info(Path(i['target'])) for i in M['server_payload']}
'''

PRE='''
safe(BASE);safe(TEMP)
state=old_targets()
TEMP.mkdir(mode=0o700,exist_ok=False)
check(not BACKUP.exists(),'A previous rollout backup already exists; inspect rather than overwrite')
snapshot=backup_db('before')
print(json.dumps({'at_utc':now(),'services':state,'targets':target_state(),'database':snapshot,'running_real_sha256':sha(Path('/proc')/REAL_PID/'exe'),'trading_log_tail':command('tail','-n','12','/opt/xnlh/data/logs/trading.log')},ensure_ascii=False))
'''

STAGE='''
check(os.geteuid()==0,'Stage requires authorized sudo')
old_targets();safe(TEMP);safe(BACKUP)
packed=TEMP/M['gzip']['name']
check(packed.stat().st_size==M['gzip']['size'] and sha(packed)==M['gzip']['sha256'],'Uploaded gzip mismatch')
with gzip.open(packed,'rb') as f: raw=f.read(M['tar']['size']+1)
check(len(raw)==M['tar']['size'] and hashlib.sha256(raw).hexdigest()==M['tar']['sha256'],'Tar layer mismatch')
payload={}
with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as tar:
    members=tar.getmembers()
    check(len(members)==3 and {m.name for m in members}=={i['member'] for i in M['server_payload']},'Unexpected tar members')
    for member in members:
        item=next(i for i in M['server_payload'] if i['member']==member.name)
        check(member.isfile() and not member.issym() and not member.islnk(),'Non-regular tar payload')
        check(not Path(member.name).is_absolute() and '..' not in Path(member.name).parts,'Unsafe tar path')
        data=tar.extractfile(member).read(item['size']+1)
        check(len(data)==item['size'] and hashlib.sha256(data).hexdigest()==item['sha256'],'Payload hash mismatch')
        check((member.mode,member.uid,member.gid)==(int(item['mode'],8),item['uid'],item['gid']),'Tar metadata mismatch')
        payload[member.name]=data
BACKUP.mkdir(mode=0o755,exist_ok=False)
for item in M['server_payload']:
    source=Path(item['target']);safe(source)
    dest=BACKUP/item['member'];dest.parent.mkdir(mode=0o755,parents=True,exist_ok=True);safe(dest)
    with source.open('rb') as inp,dest.open('xb') as out:
        shutil.copyfileobj(inp,out);out.flush();os.fsync(out.fileno())
    prior=item['prior'];os.chmod(dest,int(prior['mode'],8));os.chown(dest,prior['uid'],prior['gid'])
    check(info(dest)==prior,'Original backup mismatch')
with (BACKUP/'manifest.json').open('x') as f:json.dump(M,f,indent=2);f.write('\\n')
for item in M['server_payload']:
    target=Path(item['target']);stage=target.with_name(target.name+'.stage-ab3693a');safe(stage)
    with stage.open('xb') as out:out.write(payload[item['member']]);out.flush();os.fsync(out.fileno())
    os.chmod(stage,int(item['mode'],8));os.chown(stage,item['uid'],item['gid'])
    expected={k:item[k] for k in ('sha256','size','mode','uid','gid')}
    check(info(stage)==expected,'Stage metadata/hash mismatch')
old_targets()
print(json.dumps({'at_utc':now(),'backup_dir':str(BACKUP),'backup_files':{i['member']:info(BACKUP/i['member']) for i in M['server_payload']},'stages':{i['member']:info(Path(i['target']+'.stage-ab3693a')) for i in M['server_payload']},'services':services(),'activated':False}))
'''

ACTIVATE='''
check(os.geteuid()==0,'Activation requires authorized sudo')
safe(BACKUP);safe(TEMP)
old_targets()
for item in M['server_payload']:
    stage=Path(item['target']+'.stage-ab3693a');safe(stage)
    expected={k:item[k] for k in ('sha256','size','mode','uid','gid')}
    check(info(stage)==expected,'Stage drift before activation')
    check(info(BACKUP/item['member'])==item['prior'],'Backup drift before activation')
journal=BACKUP/'activation.jsonl'
def log(event,**fields):
    with journal.open('a') as f:
        f.write(json.dumps({'at_utc':now(),'event':event,**fields})+'\\n');f.flush();os.fsync(f.fileno())
check(not journal.exists(),'Activation already attempted; inspect journal before any retry')
log('preflight_verified',real_pid=REAL_PID,dashboard_pid=OLD_DASH_PID)
command('systemctl','stop','xnlh-dashboard')
check(command('systemctl','show','xnlh-dashboard','-p','MainPID','--value')=='0','Dashboard did not stop')
check(command('systemctl','show','xnlh-dashboard','-p','ActiveState','--value')=='inactive','Dashboard is still active')
log('dashboard_stopped')
for item in M['server_payload']:
    target=Path(item['target']);stage=Path(str(target)+'.stage-ab3693a')
    os.replace(stage,target)
    fd=os.open(target.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    check(info(target)=={k:item[k] for k in ('sha256','size','mode','uid','gid')},'Activated payload mismatch')
    log('file_activated',target=str(target),sha256=item['sha256'])
command('systemctl','start','xnlh-dashboard')
time.sleep(2)
states=unchanged()
check(states['xnlh-dashboard']['ActiveState']=='active' and states['xnlh-dashboard']['SubState']=='running','Dashboard failed to start')
check(int(states['xnlh-dashboard']['MainPID'])>0 and states['xnlh-dashboard']['MainPID']!=OLD_DASH_PID,'Dashboard PID did not change')
log('dashboard_started',pid=states['xnlh-dashboard']['MainPID'])
print(json.dumps({'at_utc':now(),'services':states,'targets':target_state(),'journal':journal.read_text(),'real_sha256':sha(Path('/proc')/REAL_PID/'exe'),'stage_residuals':[i['target']+'.stage-ab3693a' for i in M['server_payload'] if Path(i['target']+'.stage-ab3693a').exists()]}))
'''

POST='''
states=unchanged()
check(states['xnlh-dashboard']['ActiveState']=='active' and states['xnlh-dashboard']['SubState']=='running','Dashboard not active')
for item in M['server_payload']:
    check(info(Path(item['target']))=={k:item[k] for k in ('sha256','size','mode','uid','gid')},'Post-deployment target drift')
http={}
for path in ('/','/api/equity','/api/engine_config'):
    try:
        with urllib.request.urlopen('http://127.0.0.1:5002'+path,timeout=10) as response: code=response.status
    except urllib.error.HTTPError as error: code=error.code
    http[path]=code
    check(code==401,'Unexpected unauthenticated HTTP result')
snapshot=backup_db('after')
print(json.dumps({'at_utc':now(),'services':states,'targets':target_state(),'database':snapshot,'http_unauthenticated':http,'trading_log_tail':command('tail','-n','18','/opt/xnlh/data/logs/trading.log'),'heartbeat_tail':command('tail','-n','20','/opt/xnlh/data/logs/heartbeat.log')},ensure_ascii=False))
'''

OBSERVE='''
states=unchanged()
print(json.dumps({'at_utc':now(),'services':states,'targets':target_state(),'heartbeat_tail':command('tail','-n','20','/opt/xnlh/data/logs/heartbeat.log'),'trading_log_tail':command('tail','-n','16','/opt/xnlh/data/logs/trading.log'),'backup_manifest_sha256':sha(BACKUP/'manifest.json'),'activation_journal':(BACKUP/'activation.jsonl').read_text(),'stage_residuals':[i['target']+'.stage-ab3693a' for i in M['server_payload'] if Path(i['target']+'.stage-ab3693a').exists()]},ensure_ascii=False))
'''

CLEAN='''
safe(TEMP)
expected={'before.db','before.db.gz','after.db','after.db.gz',M['gzip']['name']}
check({p.name for p in TEMP.iterdir()}==expected,'Unexpected temporary contents; no cleanup performed')
for name in sorted(expected):
    p=TEMP/name;safe(p);check(p.is_file(),'Not a regular temporary file');p.unlink()
TEMP.rmdir()
check(not TEMP.exists(),'Temporary directory remains')
print(json.dumps({'at_utc':now(),'removed':str(TEMP)}))
'''

def remote(name,body,sudo=False):
    script='MANIFEST_JSON = '+repr(json.dumps(M))+'\n'+COMMON+body
    compile(script,'<remote-'+name+'>','exec')
    args=SSH+(['sudo','-n'] if sudo else [])+['python3','-']
    value=json.loads(run(args,script,name=name))
    record(name,value)
    return value

def download_verify(label,value):
    meta=value['database'];packed=OUT/meta['gzip']['name']
    run(SCP+[f'xnlh-aliyun:{TEMP}/{packed.name}',str(packed)],name=label+'-download')
    check(packed.stat().st_size==meta['gzip']['size'] and sha(packed)==meta['gzip']['sha256'],'Downloaded gzip mismatch')
    path=OUT/meta['raw']['name']
    with gzip.open(packed,'rb') as z,path.open('xb') as out:
        for b in iter(lambda:z.read(1024*1024),b''):out.write(b)
    check(path.stat().st_size==meta['raw']['size'] and sha(path)==meta['raw']['sha256'],'Downloaded raw mismatch')
    conn=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
    conn.row_factory=sqlite3.Row
    def rows(sql,params=()):return [dict(row) for row in conn.execute(sql,params)]
    check([r[0] for r in conn.execute('PRAGMA integrity_check')]==['ok'],'Integrity check failed')
    required=('peak_equity','kill_switch_stopped','kill_switch_reason','consecutive_losses','day_start_equity','daily_anchor_day','exposure_pct','capital','breadth_gate_state')
    state={key:conn.execute('SELECT value FROM shadow_state WHERE key=?',(key,)).fetchone()[0] for key in required}
    eq=rows('SELECT * FROM equity ORDER BY ts DESC LIMIT 12')
    ts=conn.execute('SELECT MAX(ts) FROM position_snapshots').fetchone()[0]
    pos=rows('SELECT * FROM position_snapshots WHERE ts=? ORDER BY symbol,id',(ts,))
    pending=sorted(r[0] for r in conn.execute('SELECT key FROM shadow_state') if r[0].startswith(('entry_inflight_','sl_inflight_','pending_sl_cancel_','sl_cloid_')))
    fact={'equity':eq[0]['equity'],'capital':eq[0]['capital'],'positions':eq[0]['positions'],'shadow':state,'pending_keys':pending,'trade_count':conn.execute('SELECT COUNT(*) FROM trades').fetchone()[0],'latest_trade':rows('SELECT ts,symbol,direction,exit_type,pnl FROM trades ORDER BY ts DESC LIMIT 1'),'pool':rows('SELECT symbol,config,updated_at FROM pool_symbols ORDER BY symbol')}
    latest_dt=datetime.strptime(eq[0]['ts'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    age=(datetime.fromisoformat(meta['finished_utc'])-latest_dt).total_seconds()
    check(0<=age<=120,'Equity timestamp stale or in future at backup')
    check(ts==eq[0]['ts'],'Latest positions/equity batch differs')
    check(fact['positions']==0 and len(pos)==1 and pos[0]['symbol']=='__FLAT__' and pos[0]['size']==0,'Baseline changed from previously approved flat snapshot; inspect before proceeding')
    conn.close();check(sha(path)==meta['raw']['sha256'],'Read-only query modified backup')
    result={'verified_at_utc':datetime.now(timezone.utc).isoformat(),'snapshot':meta,'integrity':'ok','equity_latest_12':eq,'position_batch':pos,'equity_age_at_backup_seconds':age,'business_baseline':fact}
    record(label+'-verified',result)
    return result

def validate_bundle():
    packed=ROOT/M['gzip']['name']
    check(packed.stat().st_size==M['gzip']['size'] and sha(packed)==M['gzip']['sha256'],'Local package drift')
    raw=gzip.decompress(packed.read_bytes())
    check(len(raw)==M['tar']['size'] and hashlib.sha256(raw).hexdigest()==M['tar']['sha256'],'Local tar mismatch')
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as tar:
        members=tar.getmembers()
        check(len(members)==3 and {m.name for m in members}=={i['member'] for i in M['server_payload']},'Local member drift')
        for item in M['server_payload']:
            member=tar.getmember(item['member']);check(member.isfile(),'Local non-regular member')
            check(hashlib.sha256(tar.extractfile(member).read()).hexdigest()==item['sha256'],'Local payload mismatch')

phase=sys.argv[1]
validate_bundle()
if phase=='pre':
    run(['git','-C','/mnt/d/XNLH','diff','--exit-code',M['source_commit'],'--','quant-rs','quant-go','quant/dashboard'],name='source-diff')
    value=remote('pre',PRE)
    result=download_verify('before',value)
    check(result['business_baseline']['equity']==785.76031,'Equity drift from approved snapshot')
    print(json.dumps(result,ensure_ascii=False))
elif phase=='stage':
    check((OUT/'before-verified.json').is_file(),'Missing locally verified pre-baseline')
    run(SCP+[str(ROOT/M['gzip']['name']),f'xnlh-aliyun:{TEMP}/{M["gzip"]["name"]}'],name='upload')
    print(json.dumps(remote('stage',STAGE,sudo=True),ensure_ascii=False))
elif phase=='activate':
    check((OUT/'stage.json').is_file(),'Missing verified stage receipt')
    print(json.dumps(remote('activate',ACTIVATE,sudo=True),ensure_ascii=False))
elif phase=='post':
    check((OUT/'activate.json').is_file(),'Activation receipt missing; inspect remote state, do not retry activation blindly')
    value=remote('post',POST)
    after=download_verify('after',value)
    before=json.loads((OUT/'before-verified.json').read_text())
    check(before['business_baseline']==after['business_baseline'],'Business baseline changed; retain evidence and inspect')
    record('comparison',{'equal':True,'fields':list(after['business_baseline']),'before_utc':before['equity_latest_12'][0]['ts'],'after_utc':after['equity_latest_12'][0]['ts'],'no_exchange_account_verification':True})
    print(json.dumps({'comparison':'equal','after':after},ensure_ascii=False))
elif phase=='observe':print(json.dumps(remote('observe',OBSERVE),ensure_ascii=False))
elif phase=='cleanup':
    check((OUT/'comparison.json').is_file(),'Baseline comparison not complete; preserve remote evidence')
    print(json.dumps(remote('cleanup',CLEAN),ensure_ascii=False))
else:raise RuntimeError('Unknown phase')
```
