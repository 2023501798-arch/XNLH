from pathlib import Path
import hashlib,json,os,stat,subprocess,sys

MANIFEST=__MANIFEST__
ROOT=Path('/opt/xnlh')
BACKUP=Path(__file__).resolve().parent

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def validate_restore(root,backup):
    for relative,entry in MANIFEST['files'].items():
        target=root/relative
        assert target.parent.resolve().is_relative_to(root.resolve()) and not target.is_symlink()
        current=digest(target) if target.exists() else None
        old=entry['old']
        assert current in (entry['new']['sha256'],old['sha256'] if old else None),'unexpected target: '+relative
        if old:
            saved=backup/Path(relative).name
            assert saved.is_file() and not saved.is_symlink() and digest(saved)==old['sha256'],'invalid old backup'

def restore_files(root,backup):
    validate_restore(root,backup)
    stages=[]
    for relative,entry in MANIFEST['files'].items():
        old=entry['old']
        if not old:continue
        target=root/relative
        stage=target.with_name(target.name+'.rollback-c9e818c')
        assert not stage.exists() and not stage.is_symlink()
        with stage.open('xb') as stream:
            stream.write((backup/target.name).read_bytes());stream.flush();os.fsync(stream.fileno())
        stage.chmod(old['mode']);assert digest(stage)==old['sha256']
        stages.append((stage,target))
    for stage,target in stages:os.replace(stage,target)
    for relative,entry in MANIFEST['files'].items():
        if entry['old'] is None and (root/relative).exists():
            assert digest(root/relative)==entry['new']['sha256']
            (root/relative).unlink()
    for relative,entry in MANIFEST['files'].items():
        target=root/relative;old=entry['old']
        assert digest(target)==old['sha256'] if old else not target.exists()

def guard_bystanders():
    for relative,expected in MANIFEST['guards'].items():
        path=ROOT/relative
        assert path.is_file() and not path.is_symlink() and digest(path)==expected['sha256'],'bystander drift'

def main():
    assert sys.argv[1:]==['--execute-approved'],'separate user rollback approval required'
    validate_restore(ROOT,BACKUP);guard_bystanders()
    subprocess.run(['sudo','-n','systemctl','stop','xnlh-dashboard'],check=True,timeout=120)
    state=subprocess.check_output(['systemctl','show','xnlh-dashboard','--property=ActiveState,MainPID,ControlGroup'],text=True)
    fields=dict(line.split('=',1) for line in state.splitlines() if '=' in line)
    assert fields['ActiveState']=='inactive' and fields['MainPID']=='0'
    group=fields.get('ControlGroup','')
    assert not group or group.startswith('/system.slice/xnlh-dashboard.service')
    procs=Path('/sys/fs/cgroup')/group.lstrip('/')/'cgroup.procs'
    assert not group or not procs.exists() or not procs.read_text().strip()
    restore_files(ROOT,BACKUP);guard_bystanders()
    subprocess.run(['sudo','-n','systemctl','start','xnlh-dashboard'],check=True,timeout=120)
    print(json.dumps(dict(rollback='two target paths restored',database_restored=False)))

if __name__=='__main__':main()
