from pathlib import Path
from datetime import datetime, timezone
import ast,gzip,hashlib,io,json,os,shutil,stat,subprocess,tarfile
r=Path('/mnt/d/XNLH');out=r/'scratch/release-backend-c9e818c-20261027'
source='c9e818c8e60826cad0b5a38fcdac49a70b86afbf'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
assert not subprocess.check_output(['git','diff',source],cwd=r)
files=['quant/dashboard/app.py','quant/dashboard/runtime_status.py']
payload={}
for relative in files:
    data=(r/relative).read_bytes()
    assert data==subprocess.check_output(['git','show',source+':'+relative],cwd=r)
    ast.parse(data)
    payload[Path(relative).name]=data
manifest=dict(source_commit=source,files={name:dict(sha256=sha(data),bytes=len(data)) for name,data in payload.items()},frontend_files_included=False)
buffer=io.BytesIO()
with tarfile.open(fileobj=buffer,mode='w') as tar:
    for name,data in [*payload.items(),('manifest.json',(json.dumps(manifest,indent=2)+'\n').encode())]:
        entry=tarfile.TarInfo(name);entry.size=len(data);entry.mode=0o644;entry.mtime=0;tar.addfile(entry,io.BytesIO(data))
raw=buffer.getvalue();compressed=gzip.compress(raw,mtime=0)
(out/'bundle.tar.gz').write_bytes(compressed)
(out/'package.json').write_text(json.dumps(dict(**manifest,tar_sha256=sha(raw),gzip_sha256=sha(compressed),gzip_bytes=len(compressed)),indent=2)+'\n')

current=r/'quant-go/bin/xnlh-ctl'
prior=current.read_bytes();prior_sha=sha(prior)
assert prior_sha=='25f20fdc227d0112ccf2bb01be23a09b407432b4a970bf3f4ef31169eb30a5e0'
candidate=out/'xnlh-ctl'
build=subprocess.run(['go','build','-buildvcs=false','-trimpath','-ldflags=-s -w','-o',str(candidate),'./cmd/xnlh-ctl'],cwd=r/'quant-go',env={**os.environ,'GOTOOLCHAIN':'local'},capture_output=True,text=True)
assert build.returncode==0,build.stderr
expected=json.loads((r/'archive/docs/dashboard-backend-only-20261027/full-final.json').read_text())['expected_candidate_sha256']
assert sha(candidate.read_bytes())==expected
smoke={}
for argument in ('version','help'):
    result=subprocess.run([str(candidate),argument],cwd=r,capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stderr
    smoke[argument]=dict(returncode=result.returncode,output_sha256=sha(result.stdout.encode()))
backup=r/'quant-go/bin/xnlh-ctl.bak-25f20fdc'
if backup.exists():assert backup.read_bytes()==prior
else:shutil.copy2(current,backup)
assert sha(current.read_bytes())==prior_sha
stage=current.with_name('xnlh-ctl.stage-c9e818c')
assert not stage.exists()
shutil.copyfile(candidate,stage);stage.chmod(stat.S_IMODE(current.stat().st_mode))
assert sha(stage.read_bytes())==expected
os.replace(stage,current)
assert sha(current.read_bytes())==expected and sha(backup.read_bytes())==prior_sha
receipt=dict(source_commit=source,adopted_utc=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),previous_sha256=prior_sha,new_sha256=expected,backup=str(backup),help_and_version=smoke,production_go_serve_deployed=False)
(out/'local-go.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(dict(package_files=list(payload),package_gzip_bytes=len(compressed),go_cli_adopted=expected,old_cli_backup=str(backup)),ensure_ascii=False))
