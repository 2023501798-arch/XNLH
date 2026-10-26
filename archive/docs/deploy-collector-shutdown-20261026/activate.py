from pathlib import Path
import ast,datetime,gzip,hashlib,io,json,os,subprocess,tarfile,time
M=json.loads('{"source_commit": "6860c98db3ea3226af0a09569eb682dbf2fbda79", "business_commit": "5b39a8b33a901f4e7781824f6c9c9b7e3206a286", "payload_path": "quant/scripts/market_collector.py", "new_sha256": "5e0768b2101ece337fb47de1b7594481cee0085964eaa77edd840a4f0c524068", "new_size": 34956, "old": {"sha256": "aff6e6b37e31e276e3be37dcb8571f3460fa1c3721a38c55fce6eb718b4c8edc", "size": 30313, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "baseline": {"utc": "2026-10-26 12:00:51", "services": {"xnlh-real": {"TimeoutStartUSec": "1min 30s", "TimeoutStopUSec": "1min 30s", "MainPID": "2855416", "Result": "success", "NRestarts": "0", "ExecMainStartTimestamp": "Sun 2026-10-25 05:09:37 UTC", "ExecMainStatus": "0", "ControlGroup": "/system.slice/xnlh-real.service", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-real.service", "unit_sha256": "ec96015e224ab61d97c823bcc2977c17d05bb336416f7d94b37e7debac21eeee", "cmdline_sha256": "208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d", "running_sha256": "ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e"}, "xnlh-dashboard": {"TimeoutStartUSec": "1min 30s", "TimeoutStopUSec": "40s", "MainPID": "2900248", "Result": "success", "NRestarts": "0", "ExecMainStartTimestamp": "Mon 2026-10-26 10:04:36 UTC", "ExecMainStatus": "0", "ControlGroup": "/system.slice/xnlh-dashboard.service", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-dashboard.service", "unit_sha256": "8f94aea77ab127229ee3f050782a0ef18b2c65c1bf68b01195aeecd305f13e2b", "cmdline_sha256": "ada66e1222de189672b51f87fbe3515b24aa2ca90d53595cce1d0c85f957ae40"}, "xnlh-market-collector": {"TimeoutStartUSec": "1min 30s", "TimeoutStopUSec": "1min 30s", "MainPID": "2900249", "Result": "success", "NRestarts": "0", "ExecMainStartTimestamp": "Mon 2026-10-26 10:04:36 UTC", "ExecMainStatus": "0", "ControlGroup": "/system.slice/xnlh-market-collector.service", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-market-collector.service", "unit_sha256": "7dff8ef3a465556f6a5e1da89fd7c92a91d7ec787bc859d61b3dcaeec4a41f50", "cmdline_sha256": "714a3f58f4c3a04ddbb8d2f67de2c08590721a667844662e8b269b81c62b7014"}}, "files": {"quant/scripts/market_collector.py": {"sha256": "aff6e6b37e31e276e3be37dcb8571f3460fa1c3721a38c55fce6eb718b4c8edc", "size": 30313, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "quant/trading/__init__.py": {"sha256": "102dff08ba6bae16e3fbffcc4e510bbe4cdc772af960cecca70551aec82ad455", "size": 580, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/app.py": {"sha256": "7851f552c9081e493ec18b6d5051cd60db5a8248321f6428fd78df2981024844", "size": 93206, "mode": 493, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/gunicorn.conf.py": {"sha256": "ef4100a58d955bdfb41a2322dc83da55260546f2b3a087e845c9d3752e26c8af", "size": 1098, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "bin/xnlh-real": {"sha256": "ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e", "size": 7606840, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "bin/xnlh-ops": {"sha256": "d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f", "size": 6862776, "mode": 493, "uid": 0, "gid": 0, "symlink": false}}, "trading_tail": "2026-10-26 12:00:03 [Signal] Persisted 5 signal records to trading_log.db\\n2026-10-26 12:00:22 [Collector] source=userNonFundingLedgerUpdates observed_ms=1793015933457 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=637 input_digest=cf7a54f66dd2b881b7ba7de8be03424dc4a1390e3dd12d56ab699cc7940609c8; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=observations=0 kinds={} directions={} assets={} gaps=[] batch=1ee41390ea93b9d91ba367ee994560026c71952ab729474f0288009d6d257a8e window=1793015033428..1793015933457 collected_ms=1793015993633; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive\\n2026-10-26 12:00:25 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%", "collector_journal": "2026-10-26T08:22:10+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 08:22:10 [WARNING] WS 会话正常关闭, 重连\\n2026-10-26T08:22:13+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 08:22:13 [INFO] 已通过 WebSocket 订阅 20 个标的 (l2Book + trades=True) (零 REST 权重) | L2: /opt/xnlh/data/market_data | Trades: /opt/xnlh/data/trades\\n2026-10-26T08:36:24+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 08:36:24 [INFO] [TTL 清理] [market_data] 删除超期文件 20 个 (释放 3834.2 KB) | 当前保留数据总量: 1266.7 MB (上限 14 天)\\n2026-10-26T08:36:24+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 08:36:24 [INFO] [TTL 清理] [trades] 删除超期文件 20 个 (释放 1995.3 KB) | 当前保留数据总量: 1338.4 MB (上限 14 天)\\n2026-10-26T09:36:24+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 09:36:24 [INFO] [TTL 清理] [market_data] 删除超期文件 20 个 (释放 4013.5 KB) | 当前保留数据总量: 1266.6 MB (上限 14 天)\\n2026-10-26T09:36:24+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 09:36:24 [INFO] [TTL 清理] [trades] 删除超期文件 20 个 (释放 3612.4 KB) | 当前保留数据总量: 1338.7 MB (上限 14 天)\\n2026-10-26T10:00:44+00:00 iZt4ng39paveju1oh3nvg0Z python[1755712]: 2026-10-26 10:00:44 [INFO] 接收到停止信号 (15), 正在优雅关闭并 flush 数据...\\n2026-10-26T10:04:37+00:00 iZt4ng39paveju1oh3nvg0Z python[2900249]: 2026-10-26 10:04:37 [INFO] [TTL 清理] [market_data] 删除超期文件 20 个 (释放 3921.7 KB) | 当前保留数据总量: 1264.5 MB (上限 14 天)\\n2026-10-26T10:04:37+00:00 iZt4ng39paveju1oh3nvg0Z python[2900249]: 2026-10-26 10:04:37 [INFO] [TTL 清理] [trades] 删除超期文件 20 个 (释放 2773.2 KB) | 当前保留数据总量: 1337.4 MB (上限 14 天)\\n2026-10-26T10:04:37+00:00 iZt4ng39paveju1oh3nvg0Z python[2900249]: 2026-10-26 10:04:37 [INFO] 已通过 WebSocket 订阅 20 个标的 (l2Book + trades=True) (零 REST 权重) | L2: /opt/xnlh/data/market_data | Trades: /opt/xnlh/data/trades\\n2026-10-26T11:04:37+00:00 iZt4ng39paveju1oh3nvg0Z python[2900249]: 2026-10-26 11:04:37 [INFO] [TTL 清理] [market_data] 删除超期文件 20 个 (释放 3835.8 KB) | 当前保留数据总量: 1264.5 MB (上限 14 天)\\n2026-10-26T11:04:37+00:00 iZt4ng39paveju1oh3nvg0Z python[2900249]: 2026-10-26 11:04:37 [INFO] [TTL 清理] [trades] 删除超期文件 20 个 (释放 2217.9 KB) | 当前保留数据总量: 1339.0 MB (上限 14 天)", "samples": [{"path": "/opt/xnlh/data/market_data/EWY/20261026_12.jsonl.gz", "size": 2855, "mtime_ns": 1793016047284390609}, {"path": "/opt/xnlh/data/market_data/MSTR/20261026_12.jsonl.gz", "size": 3061, "mtime_ns": 1793016047284390609}, {"path": "/opt/xnlh/data/market_data/SPCX/20261026_12.jsonl.gz", "size": 3101, "mtime_ns": 1793016047284390609}, {"path": "/opt/xnlh/data/market_data/MRVL/20261026_12.jsonl.gz", "size": 2871, "mtime_ns": 1793016047283390601}, {"path": "/opt/xnlh/data/trades/EWY/20261026_12.jsonl.gz", "size": 646, "mtime_ns": 1793016047286390626}, {"path": "/opt/xnlh/data/trades/SPCX/20261026_12.jsonl.gz", "size": 2962, "mtime_ns": 1793016047286390626}, {"path": "/opt/xnlh/data/trades/MRVL/20261026_12.jsonl.gz", "size": 5192, "mtime_ns": 1793016047285390617}, {"path": "/opt/xnlh/data/trades/AMD/20261026_12.jsonl.gz", "size": 7056, "mtime_ns": 1793016047285390617}], "websockets_version": "17.1"}, "temp_dir": "/tmp/xnlh-collector-stop-6860c98-20261026", "backup_dir": "/opt/xnlh/backup/collector-stop-6860c98-20261026", "stage_name": "market_collector.py.stage-6860c98", "service": "xnlh-market-collector", "ssh_timeout_s": 480, "plan": {"replace_source_only": true, "initial_old_stop_may_hit_existing_systemd_timeout": true, "additional_new_version_normal_stop_start_acceptance": true, "allow_manual_kill": false, "allow_automatic_rollback": false, "initial_timeout_forward_switch_requires_explicit_user_confirmation": true}, "authorization": "user approved merge/deploy; exceptional old-timeout continuation and extra controlled stop/start acceptance pending concrete confirmation"}')
PACKAGE=json.loads('{"tar_sha256": "967f2ed1bb6147389c29b7c2a65e42d6215151d11d1f21747ab9e96699041f57", "gzip_sha256": "bb0622db97791bc4b49055d12fdc058642766aeb2a286d230f9bd3c4060daee2", "tar_bytes": 51200, "gzip_bytes": 13100}')
ROOT=Path('/opt/xnlh')
TARGET=ROOT/M['payload_path']
STAGE=TARGET.with_name(M['stage_name'])
BACKUP=Path(M['backup_dir'])
TEMP=Path(M['temp_dir'])
SERVICE=M['service']
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def run(args,timeout=20):
 return subprocess.run(args,capture_output=True,text=True,timeout=timeout,check=True).stdout.strip()
def service(name):
 out=run(['systemctl','show',name,'-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','Result','-p','ExecMainStatus','-p','ExecMainStartTimestamp','-p','ControlGroup','-p','FragmentPath'])
 return dict(x.split('=',1) for x in out.splitlines())
def receipt(phase,**data):
 print(json.dumps({'phase':phase,'utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),**data},ensure_ascii=False),flush=True)
def guard_other():
 for name in ['xnlh-real','xnlh-dashboard']:
  now=service(name);old=M['baseline']['services'][name]
  for key in now:assert now[key]==old[key],(name,key,now[key],old[key])
  assert sha('/proc/'+now['MainPID']+'/cmdline')==old['cmdline_sha256']
  if name=='xnlh-real':assert sha('/proc/'+now['MainPID']+'/exe')==old['running_sha256']
 for name,prior in M['baseline']['files'].items():
  if name!=M['payload_path']:assert sha(ROOT/name)==prior['sha256'],name
 for prior in M['baseline']['services'].values():
  assert sha(prior['FragmentPath'])==prior['unit_sha256']
def guard_target(expected):
 assert TARGET.is_file() and not TARGET.is_symlink()
 assert TARGET.parent.resolve().is_relative_to(ROOT)
 assert sha(TARGET)==expected
def assert_stopped(state):
 assert state['MainPID']=='0' and state['ActiveState'] in ('inactive','failed'),state
 group=state['ControlGroup']
 if group:
  cgroup=Path('/sys/fs/cgroup')/group.lstrip('/')
  assert cgroup.resolve().is_relative_to(Path('/sys/fs/cgroup'))
  processes=cgroup/'cgroup.procs'
  assert not processes.exists() or not processes.read_text().strip(),group
def guarded_replace(expected,replacement,replacement_sha):
 guard_other()
 guard_target(expected)
 assert replacement.is_file() and not replacement.is_symlink()
 assert sha(replacement)==replacement_sha
 os.replace(replacement,TARGET)
 assert sha(TARGET)==replacement_sha
def write_exclusive(path,data,mode,uid,gid):
 with path.open('xb') as stream:
  stream.write(data);stream.flush()
  os.fchmod(stream.fileno(),mode);os.fchown(stream.fileno(),uid,gid)
  os.fsync(stream.fileno())
def ready(previous_pid, since_ns):
 deadline=time.monotonic()+40
 while time.monotonic()<deadline:
  state=service(SERVICE)
  if state['ActiveState']=='active' and int(state['MainPID'])>0:
   pid=state['MainPID']
   assert pid!=previous_pid
   assert state['NRestarts']=='0'
   assert sha('/proc/'+pid+'/cmdline')==M['baseline']['services'][SERVICE]['cmdline_sha256']
   logs=run(['journalctl','-u',SERVICE,'_PID='+pid,'-n','25','--no-pager','-o','cat'])
   fresh=[]
   hour=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H')
   for kind in ['market_data','trades']:
    for file in (ROOT/'data'/kind).glob('*/'+hour+'.jsonl.gz'):
     info=file.stat()
     if info.st_mtime_ns>=since_ns and info.st_size>0:
      fresh.append({'path':str(file),'size':info.st_size,'mtime_ns':info.st_mtime_ns,'kind':kind})
   if '已通过 WebSocket 订阅 20 个标的' in logs and {s['kind'] for s in fresh}=={'market_data','trades'}:
    return {'service':state,'logs':logs,'fresh_samples':[s for s in fresh if s['kind']=='market_data'][:4]+[s for s in fresh if s['kind']=='trades'][:4]}
  time.sleep(.5)
 raise RuntimeError('Collector readiness failed; preserve files/state, no automatic rollback')
def start(previous_pid):
 since_ns=time.time_ns()
 run(['systemctl','start',SERVICE],timeout=110)
 status=ready(previous_pid,since_ns)
 guard_other()
 guard_target(M['new_sha256'])
 receipt('started',**status)
 return status['service']['MainPID']

def activate():
 assert os.environ.get('XNLH_COLLECTOR_STOP_ACCEPTANCE_APPROVED')=='6860c98','Explicit cutover/old-timeout/normal-stop acceptance confirmation required'
 guard_other();guard_target(M['old']['sha256'])
 old=service(SERVICE);prior=M['baseline']['services'][SERVICE]
 for key in old:assert old[key]==prior[key],(key,old[key],prior[key])
 assert sha('/proc/'+old['MainPID']+'/cmdline')==prior['cmdline_sha256']
 assert sha(STAGE)==M['new_sha256'] and sha(BACKUP/'market_collector.py')==M['old']['sha256']
 receipt('stopping-old',pid=old['MainPID'],unit_timeout_s=90)
 begin=time.monotonic()
 result=subprocess.run(['systemctl','stop',SERVICE],capture_output=True,text=True,timeout=120)
 stopped=service(SERVICE)
 receipt('old-stopped',elapsed_s=time.monotonic()-begin,returncode=result.returncode,stdout=result.stdout,stderr=result.stderr,state=stopped)
 assert_stopped(stopped)
 if result.returncode==0:
  assert stopped['ActiveState']=='inactive' and stopped['Result']=='success' and stopped['ExecMainStatus']=='0',stopped
 else:
  # This exact exception is separately explained and needs explicit user
  # confirmation before this helper is ever executed. No manual kill command.
  assert stopped['Result']=='timeout' and stopped['ExecMainStatus']=='9',stopped
  receipt('old-timeout-observed',detail='existing unit SIGKILL; no manual kill; old stop not marked normal')
 guard_other()
 guarded_replace(M['old']['sha256'],STAGE,M['new_sha256'])
 receipt('replaced',sha256=sha(TARGET))
 first_pid=start(old['MainPID'])
 # Once the repaired process has subscribed, verify the actual normal stop.
 begin=time.monotonic()
 result=subprocess.run(['systemctl','stop',SERVICE],capture_output=True,text=True,timeout=15)
 stopped=service(SERVICE)
 logs=run(['journalctl','-u',SERVICE,'_PID='+first_pid,'-n','25','--no-pager','-o','cat'])
 receipt('new-normal-stop',elapsed_s=time.monotonic()-begin,returncode=result.returncode,state=stopped,logs=logs)
 assert result.returncode==0 and stopped['Result']=='success' and stopped['ExecMainStatus']=='0',stopped
 assert_stopped(stopped)
 assert 'WS 采集器停止' in logs,logs
 stats_line=[line for line in logs.splitlines() if 'WS 采集器停止' in line][-1]
 stats=ast.literal_eval(stats_line[stats_line.index('{'):])
 assert stats['msgs']>0 and stats['trades_recv']==stats['trades_written'],stats
 receipt('drained',stats=stats)
 start(first_pid)
if __name__=='__main__':activate()
