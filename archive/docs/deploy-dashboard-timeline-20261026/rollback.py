import json,hashlib,subprocess,os,time,datetime,urllib.request,urllib.error
from pathlib import Path
M=json.loads('{"source": "758f8f942ed8afac5a5ffe701c8651639d0e7514", "source_diff_empty": true, "payload": {"quant/dashboard/templates/terminal_v6.html": {"sha256": "7c27d047f2952335bcc67ab992f60d294b55237b3513b1d749590fc60180c827", "size": 11845, "old": {"sha256": "9fe1040bbe522559b5a35d173e3b1631dadc47ad808bdfbaa3a191bd3747a27d", "size": 11745, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}}, "quant/dashboard/static/js/panel.js": {"sha256": "4626d532d58597ba6054efa08036c83f0b0d3d5c964e173e2baee0318a4d78e8", "size": 96883, "old": {"sha256": "9b0606a51c7361efc4e9e3a9cc2feddea6e818d4c6947ee4248c31dff91b086f", "size": 96167, "mode": 420, "uid": 1000, "gid": 1000, "symlink": false}}}, "baseline": {"utc": "2026-10-26 00:23:26", "services": {"xnlh-real": {"MainPID": "2855416", "NRestarts": "0", "ExecMainStartTimestamp": "Sun 2026-10-25 05:09:37 UTC", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-real.service", "cmdline_sha256": "208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d", "running_sha256": "ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e", "unit_sha256": "ec96015e224ab61d97c823bcc2977c17d05bb336416f7d94b37e7debac21eeee"}, "xnlh-dashboard": {"MainPID": "2880956", "NRestarts": "0", "ExecMainStartTimestamp": "Sun 2026-10-25 18:05:52 UTC", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-dashboard.service", "cmdline_sha256": "ada66e1222de189672b51f87fbe3515b24aa2ca90d53595cce1d0c85f957ae40", "children": ["2880957"], "unit_sha256": "8f94aea77ab127229ee3f050782a0ef18b2c65c1bf68b01195aeecd305f13e2b"}, "xnlh-market-collector": {"MainPID": "1755712", "NRestarts": "0", "ExecMainStartTimestamp": "Tue 2026-09-22 06:13:47 UTC", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-market-collector.service", "cmdline_sha256": "714a3f58f4c3a04ddbb8d2f67de2c08590721a667844662e8b269b81c62b7014", "unit_sha256": "7dff8ef3a465556f6a5e1da89fd7c92a91d7ec787bc859d61b3dcaeec4a41f50"}}, "files": {"quant/dashboard/app.py": {"sha256": "52e2b223f8ece658dd2bbc2511e330050ebc34553cdd1fcf29fbc9c0f43ab8b4", "size": 90708, "mode": 493, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/templates/terminal_v6.html": {"sha256": "9fe1040bbe522559b5a35d173e3b1631dadc47ad808bdfbaa3a191bd3747a27d", "size": 11745, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/static/js/panel.js": {"sha256": "9b0606a51c7361efc4e9e3a9cc2feddea6e818d4c6947ee4248c31dff91b086f", "size": 96167, "mode": 420, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/static/css/panel.css": {"sha256": "a8028b82a311ccfac489e7c73b991bc1370e8b80f2b5c1eddc2e68097c19e449", "size": 25735, "mode": 420, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/gunicorn.conf.py": {"sha256": "ef4100a58d955bdfb41a2322dc83da55260546f2b3a087e845c9d3752e26c8af", "size": 1098, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "bin/xnlh-real": {"sha256": "ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e", "size": 7606840, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "bin/xnlh-ops": {"sha256": "d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f", "size": 6862776, "mode": 493, "uid": 0, "gid": 0, "symlink": false}}, "unauth_http": 401, "trading_tail": "2026-10-26 00:19:45 [Collector] source=userNonFundingLedgerUpdates observed_ms=1792972731799 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=496 input_digest=2da19fb94ec975be07a5f5bc719437ef32e04ba14ee46bb6f6b138de31dcba9a; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=observations=0 kinds={} directions={} assets={} gaps=[] batch=50320da802fe13ef2679db01d5e32c35a6b32198e3b948e12835cd44a4474c85 window=1792887231829..1792890831829 collected_ms=1792973692073; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive\\n2026-10-26 00:19:48 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 00:20:18 [Collector] source=userFillsByTime observed_ms=1792973931837 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=497 input_digest=5fcf9dbcb6e5607cea9e4a1760dc9de0f03796fadf33a12bf2bc20cf44feae22; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 00:20:18 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 00:20:48 [Collector] source=userFillsByTime observed_ms=1792973931837 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=497 input_digest=5fcf9dbcb6e5607cea9e4a1760dc9de0f03796fadf33a12bf2bc20cf44feae22; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 00:20:51 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 00:21:22 [Collector] source=userFillsByTime observed_ms=1792973931837 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=497 input_digest=5fcf9dbcb6e5607cea9e4a1760dc9de0f03796fadf33a12bf2bc20cf44feae22; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 00:21:22 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 00:21:52 [Collector] source=userFillsByTime observed_ms=1792973931837 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=497 input_digest=5fcf9dbcb6e5607cea9e4a1760dc9de0f03796fadf33a12bf2bc20cf44feae22; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 00:21:55 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 00:22:26 [Collector] source=userFillsByTime observed_ms=1792973931837 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=497 input_digest=5fcf9dbcb6e5607cea9e4a1760dc9de0f03796fadf33a12bf2bc20cf44feae22; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 00:22:26 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 00:22:56 [Collector] source=userFillsByTime observed_ms=1792973931837 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=497 input_digest=5fcf9dbcb6e5607cea9e4a1760dc9de0f03796fadf33a12bf2bc20cf44feae22; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 00:22:59 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%"}, "temp": "/tmp/xnlh-dashboard-timeline-758f8f9", "backup": "/opt/xnlh/backup/dashboard-timeline-758f8f9-20261026"}')
ROOT=Path('/opt/xnlh')
BACKUP=Path(M['backup'])
TEMP=Path(M['temp'])
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()
def run(args):
    return subprocess.run(args,text=True,capture_output=True,check=True).stdout.strip()
def service(name):
    out=run(['systemctl','show',name,'-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestamp','-p','ActiveState','-p','SubState','-p','FragmentPath'])
    return dict(line.split('=',1) for line in out.splitlines())
def guard_other():
    for name in ['xnlh-real','xnlh-market-collector']:
        actual=service(name); prior=M['baseline']['services'][name]
        for key in actual:
            assert actual[key]==prior[key], (name,key,actual[key],prior[key])
        pid=actual['MainPID']
        assert sha('/proc/'+pid+'/cmdline')==prior['cmdline_sha256']
        assert sha(actual['FragmentPath'])==prior['unit_sha256']
        if name=='xnlh-real':assert sha('/proc/'+pid+'/exe')==prior['running_sha256']
    for rel,prior in M['baseline']['files'].items():
        if rel not in M['payload']:assert sha(ROOT/rel)==prior['sha256'],rel
    dash=M['baseline']['services']['xnlh-dashboard']
    assert sha(dash['FragmentPath'])==dash['unit_sha256']
def guard_old():
    guard_other()
    current=service('xnlh-dashboard')
    prior=M['baseline']['services']['xnlh-dashboard']
    for key in current:assert current[key]==prior[key],('dashboard',key)
    assert sha('/proc/'+current['MainPID']+'/cmdline')==prior['cmdline_sha256']
    for rel,item in M['payload'].items():
        target=ROOT/rel
        assert not target.is_symlink() and target.parent.resolve().is_relative_to(ROOT)
        assert sha(target)==item['old']['sha256'],rel
def stage_path(rel):
    p=ROOT/rel
    return p.with_name(p.name+'.stage-758f8f9')
def backup_path(rel):return BACKUP/Path(rel).name
def ready():
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        state=service('xnlh-dashboard')
        pid=state['MainPID']
        if state['ActiveState']=='active' and int(pid)>0:
            children=Path('/proc/'+pid+'/task/'+pid+'/children').read_text().split()
            try:
                urllib.request.urlopen('http://127.0.0.1:5002/api/fast_poll',timeout=2)
            except urllib.error.HTTPError as e:
                if e.code==401 and children:return {'service':state,'workers':children,'unauth_http':401}
            except urllib.error.URLError:pass
        time.sleep(0.5)
    raise RuntimeError('Dashboard failed readiness; preserve state, no automatic rollback')
def receipt(stage,extra=None):
    out={'stage':stage,'utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}
    if extra:out.update(extra)
    print(json.dumps(out,ensure_ascii=False),flush=True)

def verify_restore():
    guard_other()
    for rel,item in M['payload'].items():
        assert sha(backup_path(rel))==item['old']['sha256'],rel
        assert sha(ROOT/rel) in (item['sha256'],item['old']['sha256']),rel
def restore_files():
    for rel,item in M['payload'].items():
        data=backup_path(rel).read_bytes()
        assert hashlib.sha256(data).hexdigest()==item['old']['sha256']
        target=ROOT/rel
        staged=target.with_name(target.name+'.rollback-758f8f9')
        with staged.open('xb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.chmod(staged,item['old']['mode'])
        os.chown(staged,item['old']['uid'],item['old']['gid'])
        os.replace(staged,target)
        assert sha(target)==item['old']['sha256']
if __name__=='__main__':
    verify_restore()
    run(['systemctl','stop','xnlh-dashboard'])
    state=service('xnlh-dashboard')
    assert state['ActiveState']=='inactive' and state['MainPID']=='0'
    verify_restore()
    restore_files()
    run(['systemctl','start','xnlh-dashboard'])
    state=ready()
    guard_other()
    receipt('rollback',state)
