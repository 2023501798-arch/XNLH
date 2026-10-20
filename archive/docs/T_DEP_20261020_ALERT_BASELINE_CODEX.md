# 告警工具发布：已授权前基线核查（codex；2026-10-20）

本报告前半部分为部署前取证的历史记录；后续用户另行明确“执行部署”，单文件发布与验收已完成，见“实际部署与限定验收”。未执行回滚。

## 合入与范围

用户当次会话明确回复“合入加允许”，对应此前报备的候选合入和本批生产账本mode=ro backup取证。消息精确时刻未由宿主提供，不以取证时间代替批准时间。

- 告警候选已快进推送至main，main=origin/main=`2a0ac36aaa06c11776ee5f52747fa6ef0422d9ac`，主工作树干净。
- 独有三条提交均为codex本批；合入差分3文件751+/11−；本轮不改业务或重跑全量。
- 既有全量受测业务SHA `69b66a195305d7c4dcf71ae95b11d99dd4b3cab0`，13/13、直接数字退出0。合入版本Rust源码与其逐字节一致；6skip/20deselected边界保留。
- 当前主树`git diff 2a0ac36`为空；现有发布物沿用此前干净业务SHA的构建，不冒称文档追加后重新构建。完整收据见[实施与发布准备](T_FIX_20261020_ALERT_DELIVERY_CODEX.md)。

## 副本身份与核查

源库仅以SQLite `mode=ro`执行backup API，未在生产主库上查询业务SQL；在专属目录创建副本/gzip，经scp下载到本地后，`mode=ro&immutable=1`运行全部SQL。

- 副本结束：2026-10-20T09:20:34.614940+00:00。
- 原件：16,646,144字节，SHA256 `ea7c72103d53ba1f7e65d41ab1956637419908d2505fc47cbf986e78b34f6661`。
- gzip：2,551,570字节，SHA256 `2ab2e4c6f2763519fd4c658e61e30aeca0a6d2a96c1175a9daf2152ab0ca485b`。
- 本地两层字节数/摘要与远端一致，integrity_check=ok；SQL前后副本摘要未变。

| 基线 | 副本实测 |
|---|---|
| 最新equity/capital | 2026-10-20 09:20:13 UTC；785.76031 / 785.76031 |
| 账面持仓批次 | 同时点一行`__FLAT__`，size=0，equity.positions=0 |
| 最近12条权益节拍 | 11个间隔30–34秒，副本完成时最新记录约21.6秒前 |
| peak_equity | 805.651642 |
| kill_switch_stopped/reason | 0 / 空 |
| consecutive_losses | 0 |
| day_start_equity/anchor | 785.76031 / 2026-10-20 |
| exposure_pct | shadow_state=0，非equity表原生字段 |
| Gate | ON，asof2026-10-20 06:00:00 UTC，b_now0.1286，drop_pp-4.3，needs_human=true，resume=null |
| 未决键 | entry_inflight_/sl_inflight_/pending_sl_cancel_/sl_cloid_匹配0项 |
| 成交 | 20条；最新仍2026-09-28，未见本批新成交 |

上述是有时点的账本证据，不证明交易所实时无持仓或挂单；交易所事实未查询。完整Gate/最近12条权益/池/成交记录/各项检查结果留`/mnt/d/XNLH/scratch/alert-delivery-20261020/baseline/verified-baseline.json`。无开门、试单或真实通知发送。

## 同时取得的服务与文件身份

```text
MainPID=2581079
NRestarts=0
ExecMainStartTimestamp=Sun 2026-10-18 16:35:21 UTC
Id=xnlh-real.service
ActiveState=active
SubState=running

MainPID=2613783
NRestarts=0
ExecMainStartTimestamp=Tue 2026-10-20 08:08:37 UTC
Id=xnlh-dashboard.service
ActiveState=active
SubState=running

MainPID=1755712
NRestarts=0
ExecMainStartTimestamp=Tue 2026-09-22 06:13:47 UTC
Id=xnlh-market-collector.service
ActiveState=active
SubState=running
d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062  /opt/xnlh/bin/xnlh-ops
80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471  /opt/xnlh/bin/xnlh-real
2026-10-20 09:14:22 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:14:52 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:15:25 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:15:58 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:16:31 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:17:01 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:17:35 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:18:06 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:18:39 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:19:10 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:19:43 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
2026-10-20 09:20:13 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%
[heartbeat] 监控池 (pool_symbols): ["CRWV", "GME", "HIMS", "SAMSUNG", "SOXL"]
[OK] 2026-10-20 09:10:01
[heartbeat] 监控池 (pool_symbols): ["CRWV", "GME", "HIMS", "SAMSUNG", "SOXL"]
[OK] 2026-10-20 09:15:01
[heartbeat] 监控池 (pool_symbols): ["CRWV", "GME", "HIMS", "SAMSUNG", "SOXL"]
[OK] 2026-10-20 09:20:01
80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471  /proc/2581079/exe
```

三服务active/running，real2581079、dashboard2613783、collector1755712，NRestarts均0；real运行与磁盘80fb4cf1一致，ops磁盘仍d6141b1f。完整原始命令/输出/退出码保存在baseline目录，不运行会直接读生产主库的Go远程check或运维doctor。

## 前置取证清理与当时待批准的动作（历史阶段）

本地核验成功后只删除远端专属目录内已知的两份副本文件，逐项核对无软链和额外文件，再rmdir；远端返回CLEAN。临时目录`/tmp/xnlh-alert-delivery-20261020-69b66a1`已删除，备份下载证据保留。没有上传发布物、同目录stage、sudo、替换文件或重启任何服务。

拟发布仅 `/opt/xnlh/bin/xnlh-ops`：

- 干净业务来源69b66a1（完整SHA见上文），已合版本2a0ac36；新二进制SHA256 `38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33`，8,241,624字节。
- gzip SHA256 `5f823e080a092f382c5e7931ed791e04887c23eaf105181d26477463e2548df2`，3,939,870字节。
- 旧ops SHA256 `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`；备份新建`/opt/xnlh/backup/alert-delivery-20261020-69b66a1/xnlh-ops`，不覆盖前次MONITOR备份。
- 请求的下一批动作：上传gzip、核两层摘要、必要sudo备份与0755/root:root安装、同目录stage及原子替换ops，保持三服务不重启；取发布前即时和发布后账本backup本地核查、观察自然cron与心跳并精确清理临时目录。新的即时副本用于防止授权等待期间状态变化，遇新仓/未决键/身份漂移/未知异常立即停止。
- 不读凭据、不改配置/cron/Gate/策略，不手工触发真实Telegram告警，不试单，不自行回滚。
- 具体回滚命令已在[实施报告第十节](T_FIX_20261020_ALERT_DELIVERY_CODEX.md#十ops-单文件发布准备codex2026-10-20-0915-utc)完整列出；仅另获回滚授权后执行。恢复旧ops，不恢复/覆盖生产库，也不重启服务。
- 若获部署授权，执行前在DECISIONS登记范围及批准人/时点，之后补实测结果。当前不伪造部署决策已批准。

## 本轮实际取证驱动（归档，已执行）

以下为产生本报告数字的完整一次性驱动；已从scratch删除。不是业务模块或日常入口。

```python
from pathlib import Path
import subprocess, json, hashlib, gzip, sqlite3, datetime, math
ROOT=Path('/mnt/d/XNLH')
OUT=ROOT/'scratch/alert-delivery-20261020/baseline'
OUT.mkdir(exist_ok=False)
REMOTE='/tmp/xnlh-alert-delivery-20261020-69b66a1'
SSH=['ssh','-p','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p','xnlh-aliyun']
SCP=['scp','-O','-C','-P','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p']
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def invoke(args,label,input=None):
    started=datetime.datetime.now(datetime.timezone.utc).isoformat()
    p=subprocess.run(args,input=input,text=True,capture_output=True,timeout=120)
    (OUT/(label+'.stdout')).write_text(p.stdout); (OUT/(label+'.stderr')).write_text(p.stderr)
    (OUT/(label+'.json')).write_text(json.dumps({'command':args,'started_utc':started,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proc_returncode':p.returncode,'stdout_sha256':hashlib.sha256(p.stdout.encode()).hexdigest(),'stderr_sha256':hashlib.sha256(p.stderr.encode()).hexdigest()},indent=2)+'\n')
    if p.returncode!=0: raise RuntimeError(label+': exit '+str(p.returncode)+'; inspect retained output')
    return p.stdout
remote=r"""from pathlib import Path
import sqlite3,hashlib,gzip,json,datetime,subprocess
p=Path('/tmp/xnlh-alert-delivery-20261020-69b66a1')
p.mkdir(mode=0o700,exist_ok=False)
raw=p/'trading_log_preflight.db'; packed=p/'trading_log_preflight.db.gz'
start=datetime.datetime.now(datetime.timezone.utc).isoformat()
with sqlite3.connect('file:/opt/xnlh/data/trading_log.db?mode=ro',uri=True,timeout=30) as source:
    with sqlite3.connect(raw) as dest: source.backup(dest)
finished=datetime.datetime.now(datetime.timezone.utc).isoformat()
with raw.open('rb') as source,gzip.open(packed,'wb',compresslevel=9) as dest:
    for b in iter(lambda:source.read(1048576),b''): dest.write(b)
def info(f):return {'name':f.name,'size':f.stat().st_size,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()}
commands=[['systemctl','show','xnlh-real','xnlh-dashboard','xnlh-market-collector','-p','Id','-p','MainPID','-p','ActiveState','-p','SubState','-p','NRestarts','-p','ExecMainStartTimestamp'],['sha256sum','/opt/xnlh/bin/xnlh-ops','/opt/xnlh/bin/xnlh-real'],['tail','-n','12','/opt/xnlh/data/logs/trading.log'],['tail','-n','6','/opt/xnlh/data/logs/heartbeat.log']]
pid=subprocess.check_output(['systemctl','show','xnlh-real','-p','MainPID','--value'],text=True).strip()
assert pid.isdigit() and int(pid)>0
commands.append(['sha256sum','/proc/'+pid+'/exe'])
results=[]
for cmd in commands:
    r=subprocess.run(cmd,text=True,capture_output=True); assert r.returncode==0,cmd
    results.append({'command':cmd,'stdout':r.stdout,'returncode':r.returncode})
print(json.dumps({'started_utc':start,'finished_utc':finished,'raw':info(raw),'gzip':info(packed),'readonly_runtime':results},ensure_ascii=False,indent=2))
"""
metadata=json.loads(invoke(SSH+['python3','-'],'remote-backup',remote))
(OUT/'backup-metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
packed=OUT/metadata['gzip']['name']
invoke(SCP+['xnlh-aliyun:'+REMOTE+'/'+packed.name,str(packed)],'download')
assert packed.stat().st_size==metadata['gzip']['size'] and sha(packed)==metadata['gzip']['sha256']
raw=OUT/metadata['raw']['name']; raw.write_bytes(gzip.decompress(packed.read_bytes()))
assert raw.stat().st_size==metadata['raw']['size'] and sha(raw)==metadata['raw']['sha256']
pre=sha(raw)
conn=sqlite3.connect(raw.as_uri()+'?mode=ro&immutable=1',uri=True); conn.row_factory=sqlite3.Row
integrity=[r[0] for r in conn.execute('PRAGMA integrity_check')]; assert integrity==['ok']
def rows(sql,args=()): return [dict(r) for r in conn.execute(sql,args)]
required=('peak_equity','kill_switch_stopped','kill_switch_reason','consecutive_losses','day_start_equity','daily_anchor_day','exposure_pct','capital','breadth_gate_state')
state={}
for key in required:
    row=conn.execute('SELECT value FROM shadow_state WHERE key=?',(key,)).fetchone()
    if row is None: raise RuntimeError('Missing baseline key '+key)
    state[key]=row[0]
eq=rows('SELECT * FROM equity ORDER BY ts DESC LIMIT 12'); assert eq
latest=conn.execute('SELECT MAX(ts) FROM position_snapshots').fetchone()[0]
pos=rows('SELECT * FROM position_snapshots WHERE ts=? ORDER BY symbol,id',(latest,))
pending=sorted(r[0] for r in conn.execute('SELECT key FROM shadow_state') if r[0].startswith(('entry_inflight_','sl_inflight_','pending_sl_cancel_','sl_cloid_')))
trade_count=conn.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
trades=rows('SELECT ts,symbol,direction,exit_type,pnl FROM trades ORDER BY ts DESC LIMIT 1')
pool=rows('SELECT symbol,config,updated_at FROM pool_symbols ORDER BY symbol')
conn.close(); assert sha(raw)==pre
end=datetime.datetime.fromisoformat(metadata['finished_utc'])
last_dt=datetime.datetime.strptime(eq[0]['ts'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=datetime.timezone.utc)
age=(end-last_dt).total_seconds()
intervals=[]
for newer,older in zip(eq,eq[1:]):
    intervals.append((datetime.datetime.strptime(newer['ts'],'%Y-%m-%d %H:%M:%S')-datetime.datetime.strptime(older['ts'],'%Y-%m-%d %H:%M:%S')).total_seconds())
checks={'latest_equity_fresh':0<=age<=120,'snapshot_batch_matches_equity':latest==eq[0]['ts'],'book_flat':eq[0]['positions']==0 and len(pos)==1 and pos[0]['symbol']=='__FLAT__' and pos[0]['size']==0,'no_pending_keys':not pending,'kill_switch_off':state['kill_switch_stopped']=='0','no_losses':float(state['consecutive_losses'])==0,'finite_equity_capital':all(math.isfinite(float(eq[0][k])) and float(eq[0][k])>0 for k in ('capital','equity'))}
result={'verified_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'integrity':integrity,'raw_sha256_before':pre,'raw_sha256_after':sha(raw),'equity_age_at_backup_seconds':age,'equity_intervals_seconds':intervals,'equity_latest_12':eq,'position_batch':pos,'shadow_state':state,'pending_keys':pending,'trade_count':trade_count,'latest_trade':trades,'pool':pool,'checks':checks,'exchange_live_positions_and_orders':'not_verified','deployment':'not_authorized_not_executed'}
(OUT/'verified-baseline.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
cleanup=r"""from pathlib import Path
p=Path('/tmp/xnlh-alert-delivery-20261020-69b66a1')
assert p.is_dir() and not p.is_symlink()
assert sorted(f.name for f in p.iterdir())==['trading_log_preflight.db','trading_log_preflight.db.gz']
for name in ('trading_log_preflight.db','trading_log_preflight.db.gz'):
    f=p/name; assert f.is_file() and not f.is_symlink(); f.unlink()
p.rmdir(); assert not p.exists(); print('CLEAN')
"""
assert invoke(SSH+['python3','-'],'cleanup',cleanup).strip()=='CLEAN'
print(json.dumps({'backup_finished_utc':metadata['finished_utc'],'raw':metadata['raw'],'gzip':metadata['gzip'],'checks':checks,'equity':eq[0],'shadow':state,'pending_keys':pending,'position_batch':pos,'intervals':intervals,'trade_count':trade_count,'cleanup':'CLEAN'},ensure_ascii=False,indent=2))

```


## 实际部署与限定验收（codex；2026-10-20 09:30 UTC）

### 授权与来源

用户在完成上述合入、前基线取证和发布报备后，当次会话明确回复“执行部署”。本批授权包含ops上传、必要sudo备份与安装、同目录原子替换、发布前即时/发布后backup本地核查和精确临时清理；不包含服务重启、配置变更、人工通知、试单或回滚。消息精确时刻未由宿主提供，DECISIONS于09:25:05 UTC先登记授权范围，不把登记时间作为批准消息时间。

主干仍为2a0ac36；真实业务SHA69b66a1的构建物及既有全量13/13不变。本次只有文档更新，按文档级检查，不重复全量门禁。

### 实测时序

| UTC | 已执行事实 |
|---|---|
| 09:26:56 | 发布前即时mode=ro backup完成，下载两层校验/完整性/本地只读不变性通过；最新09:26:39账面资金/持仓新鲜 |
| 09:27:51 | gzip上传后远端两层摘要核对；旧ops d6141b1f已备份并复核，manifest落盘；同目录新stage为38756e4a，0755/root:root，服务及旧SHA未漂移 |
| 09:28:26 | 再次硬断言旧文件/运行real/三服务身份/备份/stage；os.replace同目录原子替换并fsync父目录，新ops摘要与权限核验通过，stage已消失；三服务均未重启 |
| 09:28:51 | 发布后mode=ro backup完成，下载双层校验/完整性/本地只读不变性通过，最新09:28:46权益/持仓批次一致 |
| 09:30:01 | 自然cron输出新[OK]，未手工运行heartbeat；同时核对线上ops文件为新SHA |
| 09:30:25 | 再次只读确认三服务PID/启动时间/NRestarts不变，交易日志最新09:30:24正常心跳 |
| 09:30:40 | 精确删除专属目录5个已知普通文件后rmdir，远端temp及stage均不存在；旧二进制/manifest/activation收据保留 |

### 前后副本与业务字段

- pre：原件16,654,336字节/SHA256 `0b812d3d4429ab47d1a30f1fe5569330191bd95f86634ac19c12ccda5b54899b`；gzip 2,551,901字节/SHA256 `f4ca896a999c324be2b80336fa4bca1e42f04e7cfd9384287fa0c087d7a8744d`。
- post：原件16,654,336字节/SHA256 `b41c4c3167731cf2d2efce8ee82bf9fa47d087e5a785db94db24bb69a42564dc`；gzip 2,551,982字节/SHA256 `a1126d158b674895e1156e76e67a04d5898b87eb113666f983c981ea747a6882`。

下载两层与远端逐项一致；每份副本SQL前后SHA不变。前后业务字典逐字段一致：equity/capital785.76031、0仓/完整__FLAT__批次、peak805.651642、熔断0/reason空、连亏0、当日基准785.76031/2026-10-20、exposure0、Gate完整JSON不变（ON/asof06:00/b_now0.1286/drop_pp-4.3/needs_humantrue/resumenull）、未决键0、20条成交及最新9月28日KORU、5标的配置与更新时间不变。动态库文件SHA不同是预期，不用物理文件相等代替业务比较。

### 产物、服务和回滚锚点

- 新ops SHA256 `38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33`，8,241,624字节，0755/root:root；是唯一替换的现役文件。
- real PID2581079，运行及磁盘SHA256 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`；dashboard PID2613783；collector PID1755712。三服务active/running、NRestarts0及原启动时点均不变。
- 旧ops备份 `/opt/xnlh/backup/alert-delivery-20261020-69b66a1/xnlh-ops`，SHA256 `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`；manifest SHA256 `5ca757cf54b21ddf3ed611608c67f8e0d90d07cffa738c79484d723dcd74259e`，另存activation.json。备份保留，未回滚。
- 恢复旧ops的完整命令沿用[实施报告第十节](T_FIX_20261020_ALERT_DELIVERY_CODEX.md)，仅另获授权后使用；不恢复生产数据库/heartbeat状态，不重启服务。
- 原始分段命令/数字退出码/输出哈希与pre/post副本留主仓`scratch/alert-delivery-20261020/deployment/`，不在临时worktree。进程内部状态/原始交易所账户与挂单未查询。

### 未验证范围与停止结论

本次限定发布与正常cron验收完成；实际Telegram故障告警、收件设备通知/阅读、异常期间真实限流、发出成功到状态落盘之间强杀，均未在生产制造或验证。09:30正常[OK]不提升为所有共享告警调用方、恢复通知或真人收件链路已验收。没有服务重启、策略/Gate/配置/凭据/cron修改、手工试单或自动回滚。没有复活Python实盘引擎。

本批实施结束，不再追加其他代码核查。文档在独立分支提交推送，待用户批准后合main；不把此次部署授权解释为追加文档合入授权。

### 本次分段部署驱动（实际执行后归档）

下列一次性驱动每个阶段单独执行：pre→stage→activate→post→observe→clean。每阶段保存原始收据，存在收据时拒绝无判断重跑；没有自动回滚。驱动从scratch删除后通过本节追溯。

```python
from pathlib import Path
import subprocess,json,hashlib,gzip,sqlite3,datetime,sys
ROOT=Path('/mnt/d/XNLH'); PACKAGE=ROOT/'scratch/alert-delivery-20261020'; OUT=PACKAGE/'deployment'
OUT.mkdir(exist_ok=True)
TEMP='/tmp/xnlh-alert-delivery-20261020-69b66a1'
OLD='d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062'
NEW='38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33'
REAL='80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471'
SSH=['ssh','-p','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p','xnlh-aliyun']
SCP=['scp','-O','-C','-P','2222','-o','BatchMode=yes','-o','ConnectTimeout=25','-o','ProxyCommand=nc -X connect -x 127.0.0.1:7897 %h %p']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def record(name,value):
    path=OUT/(name+'.json'); assert not path.exists(),name+' receipt already exists; inspect rather than repeat'
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def invoke(args,label,script=None):
    assert not (OUT/(label+'.json')).exists(),label+' already attempted; inspect before retry'
    start=datetime.datetime.now(datetime.timezone.utc).isoformat()
    result=subprocess.run(args,input=script,text=True,capture_output=True,timeout=150)
    (OUT/(label+'.stdout')).write_text(result.stdout);(OUT/(label+'.stderr')).write_text(result.stderr)
    record(label,{'command':args,'started_utc':start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proc_returncode':result.returncode,'stdout_sha256':hashlib.sha256(result.stdout.encode()).hexdigest(),'stderr_sha256':hashlib.sha256(result.stderr.encode()).hexdigest()})
    if result.returncode:raise RuntimeError(label+' failed; retain receipts, no automatic retry/rollback')
    return result.stdout
COMMON=r"""from pathlib import Path
import subprocess,hashlib,json,datetime,sqlite3,gzip,os,stat
TEMP=Path('/tmp/xnlh-alert-delivery-20261020-69b66a1')
OLD='d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062'
NEW='38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33'
REAL='80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471'
LIVE=Path('/opt/xnlh/bin/xnlh-ops')
BACKUP=Path('/opt/xnlh/backup/alert-delivery-20261020-69b66a1')
STAGE=Path('/opt/xnlh/bin/.xnlh-ops.stage-alert-69b66a1')
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cmd(args):return subprocess.check_output(args,text=True).strip()
def runtime():
    result={}
    for name in ('xnlh-real','xnlh-dashboard','xnlh-market-collector'):
        text=cmd(['systemctl','show',name,'-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestamp'])
        data=dict(line.split('=',1) for line in text.splitlines())
        assert data['ActiveState']=='active' and data['SubState']=='running' and int(data['MainPID'])>0,(name,data)
        result[name]=data
    result['real_disk_sha256']=sha(Path('/opt/xnlh/bin/xnlh-real'))
    result['real_running_sha256']=sha(Path('/proc')/result['xnlh-real']['MainPID']/'exe')
    assert result['real_disk_sha256']==result['real_running_sha256']==REAL
    result['ops_disk_sha256']=sha(LIVE)
    return result
def backup(label):
    raw=TEMP/(label+'.db'); packed=TEMP/(label+'.db.gz')
    assert not raw.exists() and not packed.exists()
    start=now()
    with sqlite3.connect('file:/opt/xnlh/data/trading_log.db?mode=ro',uri=True,timeout=30) as source:
        with sqlite3.connect(raw) as dest: source.backup(dest)
    finish=now()
    with raw.open('rb') as source,gzip.open(packed,'wb',compresslevel=9) as dest:
        for data in iter(lambda:source.read(1048576),b''): dest.write(data)
    def info(path):return {'name':path.name,'size':path.stat().st_size,'sha256':sha(path)}
    return {'started_utc':start,'finished_utc':finish,'raw':info(raw),'gzip':info(packed),'runtime':runtime()}
"""
def remote(label,body,sudo=False):
    args=SSH+(['sudo','-n','python3','-'] if sudo else ['python3','-'])
    value=json.loads(invoke(args,label,COMMON+'\n'+body));record(label+'-result',value);return value
def verify_backup(label,meta):
    packed=OUT/meta['gzip']['name'];raw=OUT/meta['raw']['name']
    assert not packed.exists() and not raw.exists()
    invoke(SCP+['xnlh-aliyun:'+TEMP+'/'+packed.name,str(packed)],label+'-download')
    assert packed.stat().st_size==meta['gzip']['size'] and sha(packed)==meta['gzip']['sha256']
    raw.write_bytes(gzip.decompress(packed.read_bytes()));assert raw.stat().st_size==meta['raw']['size'] and sha(raw)==meta['raw']['sha256']
    digest=sha(raw); con=sqlite3.connect(raw.as_uri()+'?mode=ro&immutable=1',uri=True);con.row_factory=sqlite3.Row
    assert [r[0] for r in con.execute('PRAGMA integrity_check')]==['ok']
    def rows(sql,args=()):return [dict(r) for r in con.execute(sql,args)]
    keys=('peak_equity','kill_switch_stopped','kill_switch_reason','consecutive_losses','day_start_equity','daily_anchor_day','exposure_pct','capital','breadth_gate_state')
    state={}
    for key in keys:
        found=con.execute('SELECT value FROM shadow_state WHERE key=?',(key,)).fetchone();assert found is not None,key;state[key]=found[0]
    eq=rows('SELECT * FROM equity ORDER BY ts DESC LIMIT 12');assert eq
    latest=con.execute('SELECT MAX(ts) FROM position_snapshots').fetchone()[0]
    pos=rows('SELECT * FROM position_snapshots WHERE ts=? ORDER BY symbol,id',(latest,))
    pending=sorted(r[0] for r in con.execute('SELECT key FROM shadow_state') if r[0].startswith(('entry_inflight_','sl_inflight_','pending_sl_cancel_','sl_cloid_')))
    fact={'equity':eq[0]['equity'],'capital':eq[0]['capital'],'positions':eq[0]['positions'],'shadow_state':state,'pending_keys':pending,'trade_count':con.execute('SELECT COUNT(*) FROM trades').fetchone()[0],'latest_trade':rows('SELECT ts,symbol,direction,exit_type,pnl FROM trades ORDER BY ts DESC LIMIT 1'),'pool':rows('SELECT symbol,config,updated_at FROM pool_symbols ORDER BY symbol')}
    con.close(); assert sha(raw)==digest
    age=(datetime.datetime.fromisoformat(meta['finished_utc'])-datetime.datetime.strptime(eq[0]['ts'],'%Y-%m-%d %H:%M:%S').replace(tzinfo=datetime.timezone.utc)).total_seconds()
    assert 0<=age<=120 and latest==eq[0]['ts'], 'stale/inconsistent batch'
    assert eq[0]['positions']==0 and len(pos)==1 and pos[0]['symbol']=='__FLAT__' and pos[0]['size']==0 and not pending,'new position/pending; stop'
    assert state['kill_switch_stopped']=='0' and state['consecutive_losses']=='0','risk state changed; stop'
    result={'verified_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'snapshot':meta,'integrity':'ok','raw_sha256_before':digest,'raw_sha256_after':sha(raw),'equity_latest_12':eq,'position_batch':pos,'equity_age_seconds':age,'business':fact}
    record(label+'-verified',result);return result
m=json.loads((PACKAGE/'release-manifest.json').read_text())
assert sha(PACKAGE/'xnlh-ops')==m['sha256']==NEW
assert sha(PACKAGE/'xnlh-ops.gz')==m['gzip_sha256']
assert gzip.decompress((PACKAGE/'xnlh-ops.gz').read_bytes())==(PACKAGE/'xnlh-ops').read_bytes()
phase=sys.argv[1]
if phase=='pre':
    assert subprocess.check_output(['git','-C',str(ROOT),'diff','2a0ac36'],text=True)==''
    value=remote('pre',r"""TEMP.mkdir(mode=0o700,exist_ok=False)
r=runtime();assert r['ops_disk_sha256']==OLD
print(json.dumps(backup('pre'),ensure_ascii=False,indent=2))
""")
    result=verify_backup('pre',value)
    prior=json.loads((PACKAGE/'baseline/verified-baseline.json').read_text())
    assert result['business']['shadow_state']==prior['shadow_state'],'risk/gate state changed'
    for key in ('equity','capital','positions'):assert result['business'][key]==prior['equity_latest_12'][0][key],key
    assert result['business']['trade_count']==prior['trade_count'] and result['business']['pool']==prior['pool']
    print(json.dumps(result,ensure_ascii=False,indent=2))
elif phase=='stage':
    pre=json.loads((OUT/'pre-verified.json').read_text()); assert (datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(pre['snapshot']['finished_utc'])).total_seconds()<300,'preflight expired'
    invoke(SCP+[str(PACKAGE/'xnlh-ops.gz'),'xnlh-aliyun:'+TEMP+'/xnlh-ops.gz'],'upload')
    value=remote('stage',r"""current=runtime();assert current['ops_disk_sha256']==OLD
assert LIVE.is_file() and not LIVE.is_symlink(); info=LIVE.stat()
assert info.st_uid==0 and info.st_gid==0 and stat.S_IMODE(info.st_mode)==0o755
packed=TEMP/'xnlh-ops.gz';assert sha(packed)=='5f823e080a092f382c5e7931ed791e04887c23eaf105181d26477463e2548df2'
raw=gzip.decompress(packed.read_bytes());assert len(raw)==8241624 and hashlib.sha256(raw).hexdigest()==NEW
assert not BACKUP.exists() and not BACKUP.is_symlink() and not STAGE.exists() and not STAGE.is_symlink()
BACKUP.mkdir(mode=0o755)
with (BACKUP/'xnlh-ops').open('xb') as out:out.write(LIVE.read_bytes());out.flush();os.fsync(out.fileno())
os.chmod(BACKUP/'xnlh-ops',0o755);os.chown(BACKUP/'xnlh-ops',0,0)
assert sha(BACKUP/'xnlh-ops')==OLD
manifest={'created_utc':now(),'business_source':'69b66a195305d7c4dcf71ae95b11d99dd4b3cab0','merged_source':'2a0ac36aaa06c11776ee5f52747fa6ef0422d9ac','old_sha256':OLD,'new_sha256':NEW,'mode':'0755','uid':0,'gid':0,'old_size':info.st_size,'old_mtime_ns':info.st_mtime_ns,'new_size':len(raw),'runtime_before':current,'authorization':'user: 执行部署; no restart; rollback not authorized'}
with (BACKUP/'manifest.json').open('x') as out:out.write(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n');out.flush();os.fsync(out.fileno())
with STAGE.open('xb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
os.chmod(STAGE,0o755);os.chown(STAGE,0,0)
assert sha(STAGE)==NEW and sha(LIVE)==OLD
assert STAGE.stat().st_dev==LIVE.stat().st_dev
print(json.dumps({'finished_utc':now(),'backup_path':str(BACKUP),'backup_sha256':sha(BACKUP/'xnlh-ops'),'manifest_sha256':sha(BACKUP/'manifest.json'),'stage_sha256':sha(STAGE),'runtime':current},ensure_ascii=False,indent=2))
""",sudo=True)
    expected=pre['snapshot']['runtime'];assert value['runtime']==expected,'runtime drift after staging; stop before activation'
    print(json.dumps(value,ensure_ascii=False,indent=2))
elif phase=='activate':
    pre=json.loads((OUT/'pre-verified.json').read_text());assert (datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(pre['snapshot']['finished_utc'])).total_seconds()<300,'preflight expired'
    # Runtime/service expectations are embedded into the remote assertion, before any rename.
    expected=repr(pre['snapshot']['runtime'])
    body='EXPECTED='+expected+'\n'+r"""current=runtime();assert current==EXPECTED,'runtime drift'
assert sha(LIVE)==OLD and sha(STAGE)==NEW and sha(BACKUP/'xnlh-ops')==OLD
assert LIVE.is_file() and not LIVE.is_symlink() and STAGE.is_file() and not STAGE.is_symlink()
s=STAGE.stat();assert s.st_uid==s.st_gid==0 and stat.S_IMODE(s.st_mode)==0o755
assert s.st_dev==LIVE.stat().st_dev
at=now();os.replace(STAGE,LIVE)
fd=os.open(str(LIVE.parent),os.O_DIRECTORY);os.fsync(fd);os.close(fd)
assert sha(LIVE)==NEW and not STAGE.exists()
after=runtime();expected=dict(EXPECTED);expected['ops_disk_sha256']=NEW;assert after==expected,'unexpected service identity after rename'
receipt={'activated_utc':at,'finished_utc':now(),'runtime':after,'new_size':LIVE.stat().st_size,'mode':oct(stat.S_IMODE(LIVE.stat().st_mode)),'backup_sha256':sha(BACKUP/'xnlh-ops'),'manifest_sha256':sha(BACKUP/'manifest.json')}
with (BACKUP/'activation.json').open('x') as out:out.write(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n');out.flush();os.fsync(out.fileno())
print(json.dumps(receipt,ensure_ascii=False,indent=2))
"""
    print(json.dumps(remote('activate',body,sudo=True),ensure_ascii=False,indent=2))
elif phase=='post':
    meta=remote('post',"assert runtime()['ops_disk_sha256']==NEW\nprint(json.dumps(backup('post'),ensure_ascii=False,indent=2))\n")
    result=verify_backup('post',meta);pre=json.loads((OUT/'pre-verified.json').read_text())
    assert result['business']==pre['business'],'post business baseline differs; stop and inspect'
    expected=dict(pre['snapshot']['runtime']);expected['ops_disk_sha256']=NEW
    assert meta['runtime']==expected
    print(json.dumps(result,ensure_ascii=False,indent=2))
elif phase=='observe':
    count=len(list(OUT.glob('observe-*-result.json')))+1
    value=remote('observe-'+str(count),r"""print(json.dumps({'observed_utc':now(),'runtime':runtime(),'heartbeat_tail':cmd(['tail','-n','18','/opt/xnlh/data/logs/heartbeat.log']),'trading_tail':cmd(['tail','-n','8','/opt/xnlh/data/logs/trading.log']),'stage_absent':not STAGE.exists(),'backup_sha256':sha(BACKUP/'xnlh-ops'),'manifest_sha256':sha(BACKUP/'manifest.json')},ensure_ascii=False,indent=2))
""")
    pre=json.loads((OUT/'pre-verified.json').read_text());expected=dict(pre['snapshot']['runtime']);expected['ops_disk_sha256']=NEW
    assert value['runtime']==expected and value['stage_absent'] and value['backup_sha256']==OLD
    activation=json.loads((OUT/'activate-result.json').read_text());at=datetime.datetime.fromisoformat(activation['activated_utc'])
    ok=[]
    for line in value['heartbeat_tail'].splitlines():
        if line.startswith('[OK] ') and len(line)==24:
            stamp=datetime.datetime.strptime(line[5:],'%Y-%m-%d %H:%M:%S').replace(tzinfo=datetime.timezone.utc)
            if stamp>at:ok.append(stamp.isoformat())
    record('observation-'+str(count),{'fresh_success_after_activation':ok,'only_normal_path_verified':True,'actual_telegram_delivery':'not_verified'})
    print(json.dumps({'fresh_success_after_activation':ok,**value},ensure_ascii=False,indent=2))
elif phase=='clean':
    assert any(json.loads(f.read_text())['fresh_success_after_activation'] for f in OUT.glob('observation-*.json')),'no post-activation natural heartbeat'
    assert (OUT/'post-verified.json').exists()
    value=remote('cleanup',r"""assert TEMP.is_dir() and not TEMP.is_symlink()
expected={'pre.db','pre.db.gz','post.db','post.db.gz','xnlh-ops.gz'}
assert {p.name for p in TEMP.iterdir()}==expected
for name in sorted(expected):
    p=TEMP/name;assert p.is_file() and not p.is_symlink();p.unlink()
TEMP.rmdir();assert not TEMP.exists() and not STAGE.exists()
print(json.dumps({'finished_utc':now(),'temp_absent':True,'stage_absent':True,'runtime':runtime(),'backup_preserved':str(BACKUP)},ensure_ascii=False,indent=2))
""")
    print(json.dumps(value,ensure_ascii=False,indent=2))
else:raise ValueError(phase)

```


> 2026-10-20文档整合：本文件及DEC-20261020-02已纳入本次显式目录修复统一候选，原部署分支不再单独合。这里只整合既有证据，没有再次连接或操作生产。
