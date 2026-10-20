# 告警工具发布：已授权前基线核查（codex；2026-10-20）

本报告只记录主干合入和账本backup授权执行结果；未授权也未执行生产二进制发布或回滚。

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

## 清理与下一步具体动作（待批准）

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
