from pathlib import Path
import tempfile,json
d=Path(__file__).resolve().parent
scope={'__name__':'local_rollback_test'}
exec(compile((d/'rollback.py').read_text(),'rollback.py','exec'),scope)
m=scope['M']
cases=[]
with tempfile.TemporaryDirectory(dir=d) as directory:
    root=Path(directory)
    scope['ROOT']=root
    scope['BACKUP']=root/'backup'
    scope['BACKUP'].mkdir()
    scope['guard_other']=lambda:None
    for rel,item in m['payload'].items():
        target=root/rel;target.parent.mkdir(parents=True,exist_ok=True)
        # Production old bytes are in the already accepted repository commit.
        import subprocess
        old=subprocess.check_output(['git','-C','/mnt/d/XNLH','show','758f8f9:'+rel])
        (scope['BACKUP']/Path(rel).name).write_bytes(old)
    for label,states in [('new',[True,True]),('mixed',[True,False]),('old',[False,False])]:
        for (rel,item),new in zip(m['payload'].items(),states):
            if new:
                data=Path('/home/man_shan_ji/wt/codex-dashboard-data-consistency-deploy',rel).read_bytes()
            else:
                data=(scope['BACKUP']/Path(rel).name).read_bytes()
            (root/rel).write_bytes(data)
        scope['verify_restore']()
        scope['restore_files']()
        assert all(scope['sha'](root/rel)==item['old']['sha256'] for rel,item in m['payload'].items())
        cases.append({'case':label,'restored':True})
    bad=root/next(iter(m['payload']))
    bad.write_bytes(b'unknown drift')
    before={rel:(root/rel).read_bytes() for rel in m['payload']}
    try:
        scope['verify_restore']()
    except AssertionError:
        assert before=={rel:(root/rel).read_bytes() for rel in m['payload']}
        cases.append({'case':'unknown_sha','refused_before_stop':True})
    else:raise AssertionError('Unknown source accepted')
(d/'rollback-local-tests.json').write_text(json.dumps(cases,indent=2))
print(json.dumps(cases))
