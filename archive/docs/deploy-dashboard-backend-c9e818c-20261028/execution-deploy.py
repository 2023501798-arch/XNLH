from pathlib import Path
import json,subprocess,sys

ROOT=Path('/mnt/d/XNLH')
LOCAL=ROOT/'scratch/release-backend-c9e818c-20261027'
REMOTE_TMP='/tmp/xnlh-dashboard-backend-c9e818c-20261027'
BACKUP='/opt/xnlh/backup/dashboard-backend-c9e818c-20261027'
SSH=['ssh','-i',str(Path.home()/'.ssh/xnlh-new'),'-o','BatchMode=yes','-o','ConnectTimeout=8','-p','2222','xnlh-aliyun']
COMMON=r'''
from pathlib import Path
from datetime import datetime,timezone
import ast,gzip,hashlib,io,json,os,re,shutil,stat,subprocess,tarfile,time,urllib.error,urllib.request
ROOT=Path('/opt/xnlh')
UNITS=('xnlh-real','xnlh-dashboard','xnlh-market-collector')
TARGETS=('quant/dashboard/app.py','quant/dashboard/runtime_status.py')
GUARDS=('bin/xnlh-real','bin/xnlh-ops','quant/dashboard/templates/terminal_v6.html','quant/dashboard/static/js/panel.js','quant/dashboard/static/css/panel.css','quant/dashboard/gunicorn.conf.py','quant/trading/__init__.py','quant/scripts/market_collector.py')
def stamp():return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        while True:
            part=stream.read(1048576)
            if not part:break
            h.update(part)
    return h.hexdigest()
def fileinfo(path):
    if not path.exists() and not path.is_symlink():return None
    s=path.lstat()
    assert stat.S_ISREG(s.st_mode),'not a regular file: '+str(path)
    return dict(sha256=digest(path),bytes=s.st_size,mode=stat.S_IMODE(s.st_mode),uid=s.st_uid,gid=s.st_gid)
def services():
    result=subprocess.run(['systemctl','show',*UNITS,'--no-pager','--property=Id,ActiveState,SubState,MainPID,NRestarts,Result,ExecMainStartTimestamp,ExecStart,User,Group,ControlGroup'],capture_output=True,text=True,timeout=8)
    assert result.returncode==0 and len(result.stdout)<32768,'service metadata unavailable'
    states={}
    for block in re.split(r'\n\s*\n',result.stdout.strip()):
        fields=dict(line.split('=',1) for line in block.splitlines() if '=' in line)
        name=fields.pop('Id').removesuffix('.service')
        fields['ExecStart_sha256']=hashlib.sha256(fields.pop('ExecStart','').encode()).hexdigest()
        fields['MainPID']=int(fields['MainPID']);fields['NRestarts']=int(fields['NRestarts'])
        states[name]=fields
    assert set(states)==set(UNITS),'missing unit'
    return states
def healthy(states):
    assert all(s['ActiveState']=='active' and s['SubState']=='running' and s['MainPID']>0 for s in states.values()),'required service not running'
def health():
    try:
        with urllib.request.urlopen('http://127.0.0.1:5002/api/system_status',timeout=4) as response:return response.status
    except urllib.error.HTTPError as e:return e.code
def snapshot():
    states=services();healthy(states)
    files={relative:fileinfo(ROOT/relative) for relative in (*TARGETS,*GUARDS)}
    pid=states['xnlh-real']['MainPID']
    assert digest(Path('/proc')/str(pid)/'exe')==files['bin/xnlh-real']['sha256'],'real running/disk mismatch'
    code=health();assert code==401,'dashboard auth changed'
    return dict(observed_utc=stamp(),services=states,files=files,real_running_sha256=digest(Path('/proc')/str(pid)/'exe'),unauthenticated_status=code,production_database_read=False,credential_files_read=False)
def unchanged(baseline,targets_old=True):
    states=services()
    for name in ('xnlh-real','xnlh-market-collector'):
        assert states[name]==baseline['services'][name],'bystander service drift: '+name
    for relative in GUARDS:
        assert fileinfo(ROOT/relative)==baseline['files'][relative],'bystander file drift: '+relative
    if targets_old:
        for relative in TARGETS:assert fileinfo(ROOT/relative)==baseline['files'][relative],'target drift: '+relative
    return states
def verify_dashboard_command(baseline):
    current=services()['xnlh-dashboard'];prior=baseline['services']['xnlh-dashboard']
    raw=subprocess.check_output(['systemctl','show','xnlh-dashboard','--property=ExecStart','--value'],text=True,timeout=5).strip()
    assert hashlib.sha256(raw.encode()).hexdigest()==current['ExecStart_sha256']
    rebuilt,n_time=re.subn(r'(start_time=\[)'+re.escape(current['ExecMainStartTimestamp'])+r'(\])',lambda m:m[1]+prior['ExecMainStartTimestamp']+m[2],raw)
    rebuilt,n_pid=re.subn(r'(; pid=)'+str(current['MainPID'])+r'(?= ;)',lambda m:m[1]+str(prior['MainPID']),rebuilt)
    assert n_time==1 and n_pid==1,'dynamic field format not recognized'
    reconstructed_sha=hashlib.sha256(rebuilt.encode()).hexdigest()
    assert reconstructed_sha==prior['ExecStart_sha256'],'static ExecStart changed beyond timestamp/PID'
    return dict(current_raw_sha256=current['ExecStart_sha256'],reconstructed_before_sha256=reconstructed_sha,baseline_raw_sha256=prior['ExecStart_sha256'],normalized_fields=['start_time','pid'],exact_before_hash_reproduced=True)
'''

def remote(action,body,timeout=160):
    command=COMMON+'\n'+body
    proc=subprocess.run([*SSH,'python3 -B -'],input=command,capture_output=True,text=True,timeout=timeout)
    rows=[line for line in proc.stdout.splitlines() if line.startswith('{')]
    if proc.returncode or len(rows)!=1:
        (LOCAL/(action+'-error.txt')).write_text(proc.stderr+'\n'+proc.stdout)
        raise RuntimeError(action+' failed: '+proc.stderr[-1800:])
    result=json.loads(rows[0]);result['ssh_returncode']=proc.returncode
    (LOCAL/(action+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    return result

def preflight():
    value=remote('baseline',"print(json.dumps(snapshot()))")
    old=subprocess.check_output(['git','show','586320a:quant/dashboard/app.py'],cwd=ROOT)
    import hashlib
    assert value['files']['quant/dashboard/app.py']['sha256']==hashlib.sha256(old).hexdigest(),'old app differs from fixed expected version'
    assert value['files']['quant/dashboard/runtime_status.py'] is None,'new helper path already exists'
    old_info=value['files']['quant/dashboard/app.py']
    assert old_info['uid']==1000,'unexpected app owner; no ownership change authorized'
    print(json.dumps(dict(phase='preflight',old_app=old_info,helper_absent=True,services={k:v['MainPID'] for k,v in value['services'].items()},unauthenticated_status=value['unauthenticated_status']),ensure_ascii=False))

def bindings():
    baseline=json.loads((LOCAL/'baseline.json').read_text())
    package=json.loads((LOCAL/'package.json').read_text())
    return baseline,package,'\nBASE=json.loads('+repr(json.dumps(baseline))+')\nPACKAGE=json.loads('+repr(json.dumps(package))+')\nTEMP=Path('+repr(REMOTE_TMP)+')\nSAVED=Path('+repr(BACKUP)+')\n'

def rollback_material(baseline,package):
    import ast,hashlib,runpy,shutil
    manifest=dict(source_commit=package['source_commit'],files={relative:dict(old=baseline['files'][relative],new=package['files'][Path(relative).name]) for relative in ('quant/dashboard/app.py','quant/dashboard/runtime_status.py')},guards={key:value for key,value in baseline['files'].items() if key not in ('quant/dashboard/app.py','quant/dashboard/runtime_status.py')})
    code=(LOCAL/'rollback-template.py').read_text().replace('__MANIFEST__',repr(manifest))
    ast.parse(code);(LOCAL/'rollback.py').write_text(code)
    funcs=runpy.run_path(str(LOCAL/'rollback.py'),run_name='private_rollback_test')
    old=subprocess.check_output(['git','show','586320a:quant/dashboard/app.py'],cwd=ROOT)
    new={name:(ROOT/name).read_bytes() for name in manifest['files']}
    results={}
    for case in ('new','mixed','old','unexpected_app','unexpected_helper','bad_backup'):
        private=LOCAL/'rollback-private'/case;root=private/'root';saved=private/'backup'
        (root/'quant/dashboard').mkdir(parents=True);saved.mkdir()
        (saved/'app.py').write_bytes(old)
        (root/'quant/dashboard/app.py').write_bytes(old if case in ('mixed','old') else new['quant/dashboard/app.py'])
        if case!='old':(root/'quant/dashboard/runtime_status.py').write_bytes(new['quant/dashboard/runtime_status.py'])
        if case=='unexpected_app':(root/'quant/dashboard/app.py').write_bytes(b'external app drift')
        if case=='unexpected_helper':(root/'quant/dashboard/runtime_status.py').write_bytes(b'external helper drift')
        if case=='bad_backup':(saved/'app.py').write_bytes(b'bad backup')
        before={p.name:p.read_bytes() for p in (root/'quant/dashboard').iterdir()}
        rejected=False
        try:funcs['restore_files'](root,saved)
        except AssertionError:rejected=True
        if case.startswith('unexpected') or case=='bad_backup':
            assert rejected and before=={p.name:p.read_bytes() for p in (root/'quant/dashboard').iterdir()}
            results[case]='rejected_before_target_writes'
        else:
            assert not rejected and (root/'quant/dashboard/app.py').read_bytes()==old and not (root/'quant/dashboard/runtime_status.py').exists()
            results[case]='restored_original_app_and_helper_absence'
    (LOCAL/'rollback-local-tests.json').write_text(json.dumps(results,indent=2)+'\n')
    return code,manifest

def stage():
    base,pkg,bound=bindings()
    code,manifest=rollback_material(base,pkg)
    remote('create-temp',bound+"unchanged(BASE)\nassert not TEMP.exists() and not TEMP.is_symlink()\nTEMP.mkdir(mode=0o700)\nprint(json.dumps(dict(created=str(TEMP),at=stamp())))")
    transfer=['scp','-O','-C','-i',str(Path.home()/'.ssh/xnlh-new'),'-o','BatchMode=yes','-o','ConnectTimeout=8','-P','2222',str(LOCAL/'bundle.tar.gz'),'xnlh-aliyun:'+REMOTE_TMP+'/bundle.tar.gz']
    proc=subprocess.run(transfer,capture_output=True,text=True,timeout=45)
    assert proc.returncode==0,'scp transfer failed'
    body=bound+'\nROLLBACK_SOURCE='+repr(code)+'\nRELEASE_MANIFEST='+repr(manifest)+r'''
unchanged(BASE)
assert services()['xnlh-dashboard']==BASE['services']['xnlh-dashboard'],'dashboard drift'
compressed=(TEMP/'bundle.tar.gz').read_bytes()
assert len(compressed)==PACKAGE['gzip_bytes'] and hashlib.sha256(compressed).hexdigest()==PACKAGE['gzip_sha256']
raw=gzip.decompress(compressed)
assert hashlib.sha256(raw).hexdigest()==PACKAGE['tar_sha256']
payload={}
with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as package:
    members=package.getmembers()
    assert len(members)==3 and {m.name for m in members}=={'app.py','runtime_status.py','manifest.json'}
    assert all(m.isfile() and m.size<200000 for m in members)
    for m in members:payload[m.name]=package.extractfile(m).read()
embedded=json.loads(payload.pop('manifest.json'))
assert embedded['source_commit']==PACKAGE['source_commit'] and embedded['files']==PACKAGE['files']
for name,data in payload.items():
    assert hashlib.sha256(data).hexdigest()==PACKAGE['files'][name]['sha256']
    ast.parse(data)
assert not SAVED.exists() and not SAVED.is_symlink()
assert all((ROOT/relative).parent.resolve().is_relative_to(ROOT.resolve()) for relative in TARGETS)
assert (ROOT/'quant/dashboard/app.py').stat().st_uid==os.getuid()
SAVED.mkdir(mode=0o700)
shutil.copy2(ROOT/'quant/dashboard/app.py',SAVED/'app.py')
assert digest(SAVED/'app.py')==BASE['files']['quant/dashboard/app.py']['sha256']
(SAVED/'manifest.json').write_text(json.dumps(dict(baseline=BASE,package=PACKAGE,files=RELEASE_MANIFEST['files']),indent=2)+'\n')
(SAVED/'manifest.json').chmod(0o600)
(SAVED/'rollback.py').write_text(ROLLBACK_SOURCE);(SAVED/'rollback.py').chmod(0o700)
stages={}
for relative in TARGETS:
    target=ROOT/relative;path=target.with_name(target.name+'.stage-c9e818c')
    assert not path.exists() and not path.is_symlink()
    with path.open('xb') as stream:
        stream.write(payload[target.name]);stream.flush();os.fsync(stream.fileno())
    path.chmod(BASE['files']['quant/dashboard/app.py']['mode'] if target.name=='app.py' else 0o644)
    assert digest(path)==PACKAGE['files'][target.name]['sha256']
    assert path.stat().st_uid==BASE['files']['quant/dashboard/app.py']['uid']
    stages[relative]=fileinfo(path)
unchanged(BASE)
print(json.dumps(dict(staged_utc=stamp(),files=stages,backup=str(SAVED),backup_app_sha256=digest(SAVED/'app.py'),rollback_sha256=digest(SAVED/'rollback.py'),services=services(),source_commit=PACKAGE['source_commit'])))
'''
    value=remote('stage',body)
    print(json.dumps(dict(phase='stage',files=list(value['files']),backup=value['backup'])))

def activate():
    base,pkg,bound=bindings()
    staged=json.loads((LOCAL/'stage.json').read_text())
    body=bound+'\nSTAGED='+repr(staged)+r'''
unchanged(BASE)
assert services()['xnlh-dashboard']==BASE['services']['xnlh-dashboard'],'dashboard changed before stop'
assert digest(SAVED/'app.py')==BASE['files']['quant/dashboard/app.py']['sha256']
assert digest(SAVED/'rollback.py')==STAGED['rollback_sha256']
for relative in TARGETS:
    path=(ROOT/relative).with_name(Path(relative).name+'.stage-c9e818c')
    assert fileinfo(path)==STAGED['files'][relative]
stopping=stamp()
subprocess.run(['sudo','-n','systemctl','stop','xnlh-dashboard'],check=True,capture_output=True,text=True,timeout=120)
stopped=services()['xnlh-dashboard']
assert stopped['ActiveState']=='inactive' and stopped['MainPID']==0 and stopped['Result']=='success','old dashboard did not stop normally'
group=stopped.get('ControlGroup','')
assert not group or group.startswith('/system.slice/xnlh-dashboard.service')
procs=Path('/sys/fs/cgroup')/group.lstrip('/')/'cgroup.procs'
assert not group or not procs.exists() or not procs.read_text().strip(),'dashboard cgroup not empty'
for relative in TARGETS:
    target=ROOT/relative;path=target.with_name(target.name+'.stage-c9e818c')
    os.replace(path,target)
    assert digest(target)==PACKAGE['files'][target.name]['sha256']
unchanged(BASE,targets_old=False)
subprocess.run(['sudo','-n','systemctl','start','xnlh-dashboard'],check=True,capture_output=True,text=True,timeout=120)
deadline=time.monotonic()+30
children=[]
while time.monotonic()<deadline:
    state=services()['xnlh-dashboard'];pid=state['MainPID']
    if state['ActiveState']=='active' and pid>0:
        child_path=Path('/proc')/str(pid)/'task'/str(pid)/'children'
        if child_path.exists():children=child_path.read_text().split()
        if children:
            try:
                if health()==401:break
            except OSError:pass
    time.sleep(.5)
assert children and health()==401,'new worker/auth not ready'
after=snapshot();unchanged(BASE,targets_old=False)
verify_dashboard_command(BASE)
assert after['services']['xnlh-dashboard']['MainPID']!=BASE['services']['xnlh-dashboard']['MainPID']
print(json.dumps(dict(stop_requested_utc=stopping,verified_utc=stamp(),snapshot=after,worker_pids=children,rollback_executed=False,production_database_read=False,source_commit=PACKAGE['source_commit'])))
'''
    value=remote('activate',body,timeout=200)
    print(json.dumps(dict(phase='active',dashboard_pid=value['snapshot']['services']['xnlh-dashboard']['MainPID'],workers=value['worker_pids'],unauthenticated_status=value['snapshot']['unauthenticated_status'])))

def post():
    base,pkg,bound=bindings()
    body=bound+r'''
after=snapshot();unchanged(BASE,targets_old=False)
command_verification=verify_dashboard_command(BASE)
for relative in TARGETS:assert after['files'][relative]['sha256']==PACKAGE['files'][Path(relative).name]['sha256']
import importlib.util
spec=importlib.util.spec_from_file_location('released_runtime_status',ROOT/'quant/dashboard/runtime_status.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
service_probe=module.collect_services();job_probe=module.scheduled_jobs()
assert len(service_probe)==3 and all(row['status']=='active' for row in service_probe)
assert len(job_probe)==10
assert digest(SAVED/'app.py')==BASE['files']['quant/dashboard/app.py']['sha256']
assert all(not (ROOT/relative).with_name(Path(relative).name+'.stage-c9e818c').exists() for relative in TARGETS)
print(json.dumps(dict(verified_utc=stamp(),snapshot=after,command_verification=command_verification,metadata_only_helper_probe=dict(services=service_probe,job_registrations=job_probe),authenticated_database_api_verified=False,production_database_read=False,backup=str(SAVED),verification_only=True,service_restarted_in_this_check=False)))
'''
    value=remote('post',body)
    print(json.dumps(dict(phase='post',dashboard_pid=value['snapshot']['services']['xnlh-dashboard']['MainPID'],metadata_probe_services=len(value['metadata_only_helper_probe']['services']),metadata_probe_jobs=len(value['metadata_only_helper_probe']['job_registrations']))))

def cleanup():
    base,pkg,bound=bindings()
    body=bound+r'''
unchanged(BASE,targets_old=False);after=snapshot()
for relative in TARGETS:assert after['files'][relative]['sha256']==PACKAGE['files'][Path(relative).name]['sha256']
assert TEMP.parent==Path('/tmp') and TEMP.name=='xnlh-dashboard-backend-c9e818c-20261027' and not TEMP.is_symlink()
assert {p.name for p in TEMP.iterdir()}=={'bundle.tar.gz'}
assert digest(TEMP/'bundle.tar.gz')==PACKAGE['gzip_sha256']
(TEMP/'bundle.tar.gz').unlink();TEMP.rmdir()
print(json.dumps(dict(cleaned_utc=stamp(),temporary_directory_absent=not TEMP.exists(),backup_retained=str(SAVED),services=after['services'],frontend_unchanged=True,production_database_read=False)))
'''
    print(json.dumps(remote('cleanup',body)))

if __name__=='__main__':
    actions=dict(preflight=preflight,stage=stage,activate=activate,post=post,cleanup=cleanup)
    actions[sys.argv[1]]()
