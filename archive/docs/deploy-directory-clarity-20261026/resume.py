import json,hashlib,subprocess,os,time,datetime,urllib.request,urllib.error
from pathlib import Path
M=json.loads('{"source": "c10077f08751ba5c4ea9d67eda10229064c9b591", "source_diff_empty": true, "payload": {"quant/trading/__init__.py": {"sha256": "102dff08ba6bae16e3fbffcc4e510bbe4cdc772af960cecca70551aec82ad455", "size": 580, "old": {"sha256": "81b8b71de7eab498f25d04a322294cc219e9943117b0c07746989e34a17deaf8", "size": 446, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}}}, "baseline": {"utc": "2026-10-26 09:46:53", "services": {"xnlh-real": {"MainPID": "2855416", "NRestarts": "0", "ExecMainStartTimestamp": "Sun 2026-10-25 05:09:37 UTC", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-real.service", "cmdline_sha256": "208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d", "running_sha256": "ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e", "unit_sha256": "ec96015e224ab61d97c823bcc2977c17d05bb336416f7d94b37e7debac21eeee"}, "xnlh-dashboard": {"MainPID": "2895539", "NRestarts": "0", "ExecMainStartTimestamp": "Mon 2026-10-26 05:57:58 UTC", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-dashboard.service", "cmdline_sha256": "ada66e1222de189672b51f87fbe3515b24aa2ca90d53595cce1d0c85f957ae40", "children": ["2895541"], "unit_sha256": "8f94aea77ab127229ee3f050782a0ef18b2c65c1bf68b01195aeecd305f13e2b"}, "xnlh-market-collector": {"MainPID": "1755712", "NRestarts": "0", "ExecMainStartTimestamp": "Tue 2026-09-22 06:13:47 UTC", "ActiveState": "active", "SubState": "running", "FragmentPath": "/etc/systemd/system/xnlh-market-collector.service", "cmdline_sha256": "714a3f58f4c3a04ddbb8d2f67de2c08590721a667844662e8b269b81c62b7014", "unit_sha256": "7dff8ef3a465556f6a5e1da89fd7c92a91d7ec787bc859d61b3dcaeec4a41f50"}}, "files": {"quant/dashboard/app.py": {"sha256": "7851f552c9081e493ec18b6d5051cd60db5a8248321f6428fd78df2981024844", "size": 93206, "mode": 493, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/templates/terminal_v6.html": {"sha256": "7c27d047f2952335bcc67ab992f60d294b55237b3513b1d749590fc60180c827", "size": 11845, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/static/js/panel.js": {"sha256": "712a7497f8939b018a14fda55462631ac87cf1e3764a7f8216384516b6e56f47", "size": 97727, "mode": 420, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/static/css/panel.css": {"sha256": "a8028b82a311ccfac489e7c73b991bc1370e8b80f2b5c1eddc2e68097c19e449", "size": 25735, "mode": 420, "uid": 1000, "gid": 1000, "symlink": false}, "quant/dashboard/gunicorn.conf.py": {"sha256": "ef4100a58d955bdfb41a2322dc83da55260546f2b3a087e845c9d3752e26c8af", "size": 1098, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "bin/xnlh-real": {"sha256": "ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e", "size": 7606840, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "bin/xnlh-ops": {"sha256": "d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f", "size": 6862776, "mode": 493, "uid": 0, "gid": 0, "symlink": false}, "quant/trading/__init__.py": {"sha256": "81b8b71de7eab498f25d04a322294cc219e9943117b0c07746989e34a17deaf8", "size": 446, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "quant/universe/momentum_selector.py": {"sha256": "48610aa9ac386fc2b0193be20c9bd11d90e6a5ae7d3fa310e6e6876965ad8e2d", "size": 8678, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}, "quant/universe/registry.py": {"sha256": "42fdf6b8b5d625a9c408d9abf168f031d7c53d7dac0361196045ad3a7df80de2", "size": 15047, "mode": 509, "uid": 1000, "gid": 1000, "symlink": false}}, "unauth_http": 401, "trading_tail": "2026-10-26 09:43:22 [Collector] source=userFunding observed_ms=1793007533166 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=609 input_digest=9ee3d6f4726d9bbc50fb99b113f796f7fac4ba7809c5c36e51d6e1004f21c1f9; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 09:43:22 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 09:43:52 [Collector] source=userFunding observed_ms=1793007533166 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=609 input_digest=9ee3d6f4726d9bbc50fb99b113f796f7fac4ba7809c5c36e51d6e1004f21c1f9; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 09:43:55 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 09:44:26 [Collector] source=userFunding observed_ms=1793007533166 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=609 input_digest=9ee3d6f4726d9bbc50fb99b113f796f7fac4ba7809c5c36e51d6e1004f21c1f9; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=not evaluated: this tick is not non-funding; risk_eligible=false; NAV inactive\\n2026-10-26 09:44:26 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 09:44:56 [Collector] source=userNonFundingLedgerUpdates observed_ms=1793007833171 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=610 input_digest=2abc85b6d3e991fba9b812e23c3950000381f15478d023e1028f119cd08e5245; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=observations=0 kinds={} directions={} assets={} gaps=[] batch=addea0c553c62467f7428a054e2cd8dd1b878fb4dd1f3b78a3502249ce2d6b92 window=1793004233171..1793007833171 collected_ms=1793007893348; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive\\n2026-10-26 09:44:59 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 09:45:29 [Collector] source=userNonFundingLedgerUpdates observed_ms=1793007833171 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=610 input_digest=2abc85b6d3e991fba9b812e23c3950000381f15478d023e1028f119cd08e5245; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=observations=0 kinds={} directions={} assets={} gaps=[] batch=addea0c553c62467f7428a054e2cd8dd1b878fb4dd1f3b78a3502249ce2d6b92 window=1793004233171..1793007833171 collected_ms=1793007893348; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive\\n2026-10-26 09:45:29 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 09:45:59 [Collector] source=userNonFundingLedgerUpdates observed_ms=1793007833171 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=610 input_digest=2abc85b6d3e991fba9b812e23c3950000381f15478d023e1028f119cd08e5245; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=observations=0 kinds={} directions={} assets={} gaps=[] batch=addea0c553c62467f7428a054e2cd8dd1b878fb4dd1f3b78a3502249ce2d6b92 window=1793004233171..1793007833171 collected_ms=1793007893348; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive\\n2026-10-26 09:46:03 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%\\n2026-10-26 09:46:33 [Collector] source=userNonFundingLedgerUpdates observed_ms=1793007833171 incomplete=false issues=0 (query traversal only); cost=unallocated: context unavailable: no uniquely owned lifecycle; account costs/funding unallocated; revision=610 input_digest=2abc85b6d3e991fba9b812e23c3950000381f15478d023e1028f119cd08e5245; as-recorded only; funding unallocated; settlement unproven; risk-ineligible; old PnL/risk unchanged; risk comparison unavailable: \\"context unavailable: no uniquely owned lifecycle; account costs/funding unallocated\\"; principal=observations=0 kinds={} directions={} assets={} gaps=[] batch=addea0c553c62467f7428a054e2cd8dd1b878fb4dd1f3b78a3502249ce2d6b92 window=1793004233171..1793007833171 collected_ms=1793007893348; counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive\\n2026-10-26 09:46:33 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%"}, "temp": "/tmp/xnlh-directory-c10077f", "backup": "/opt/xnlh/backup/directory-c10077f-20261026", "restart_services": ["xnlh-dashboard", "xnlh-market-collector"]}')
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
    for name in ['xnlh-real']:
        actual=service(name); prior=M['baseline']['services'][name]
        for key in actual:
            assert actual[key]==prior[key], (name,key,actual[key],prior[key])
        pid=actual['MainPID']
        assert sha('/proc/'+pid+'/cmdline')==prior['cmdline_sha256']
        assert sha(actual['FragmentPath'])==prior['unit_sha256']
        if name=='xnlh-real':assert sha('/proc/'+pid+'/exe')==prior['running_sha256']
    for rel,prior in M['baseline']['files'].items():
        if rel not in M['payload']:assert sha(ROOT/rel)==prior['sha256'],rel
    for name in M['restart_services']:
        prior=M['baseline']['services'][name]
        assert sha(prior['FragmentPath'])==prior['unit_sha256'], name
def guard_old():
    guard_other()
    for name in M['restart_services']:
        current=service(name);prior=M['baseline']['services'][name]
        for key in current:assert current[key]==prior[key],(name,key)
        assert sha('/proc/'+current['MainPID']+'/cmdline')==prior['cmdline_sha256']
    for rel,item in M['payload'].items():
        target=ROOT/rel
        assert not target.is_symlink() and target.parent.resolve().is_relative_to(ROOT)
        assert sha(target)==item['old']['sha256'],rel
def stage_path(rel):
    p=ROOT/rel
    return p.with_name(p.name+'.stage-c10077f')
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
                collector=service('xnlh-market-collector')
                if e.code==401 and children and collector['ActiveState']=='active' and int(collector['MainPID'])>0:
                    return {'service':state,'workers':children,'unauth_http':401,'collector':collector}
            except urllib.error.URLError:pass
        time.sleep(0.5)
    raise RuntimeError('Dashboard failed readiness; preserve state, no automatic rollback')
def receipt(stage,extra=None):
    out={'stage':stage,'utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}
    if extra:out.update(extra)
    print(json.dumps(out,ensure_ascii=False),flush=True)

guard_other()
for name in M['restart_services']:
    state=service(name)
    assert state['MainPID']=='0' and state['ActiveState'] in ('inactive','failed'), (name,state)
    group=run(['systemctl','show',name,'-p','ControlGroup','--value'])
    if group:
        procs=Path('/sys/fs/cgroup'+group)/'cgroup.procs'
        assert not procs.exists() or not procs.read_text().strip(), (name,'nonempty cgroup')
for rel,item in M['payload'].items():
    target=ROOT/rel
    assert not target.is_symlink() and target.parent.resolve().is_relative_to(ROOT)
    assert sha(target)==item['old']['sha256'], rel
    assert sha(backup_path(rel))==item['old']['sha256'], rel
    assert sha(stage_path(rel))==item['sha256'], rel
receipt('resume-prechecked-stopped')
for rel,item in M['payload'].items():
    os.replace(stage_path(rel),ROOT/rel)
    assert sha(ROOT/rel)==item['sha256'], rel
receipt('replaced',{'files':{rel:sha(ROOT/rel) for rel in M['payload']}})
run(['systemctl','start',*M['restart_services']])
status=ready()
for name in M['restart_services']:
    state=service(name)
    assert state['ActiveState']=='active' and int(state['MainPID'])>0, (name,state)
    assert state['MainPID']!=M['baseline']['services'][name]['MainPID']
    assert state['NRestarts']=='0'
    assert sha('/proc/'+state['MainPID']+'/cmdline')==M['baseline']['services'][name]['cmdline_sha256']
guard_other()
receipt('started',status)
