from pathlib import Path
import hashlib,json,os,stat,subprocess,sys

MANIFEST={'source_commit': 'c9e818c8e60826cad0b5a38fcdac49a70b86afbf', 'files': {'quant/dashboard/app.py': {'old': {'sha256': '7851f552c9081e493ec18b6d5051cd60db5a8248321f6428fd78df2981024844', 'bytes': 93206, 'mode': 493, 'uid': 1000, 'gid': 1000}, 'new': {'sha256': '085bd52e45de2aa9fcd9d4ff3984c34f935b613ff4cadbd65a7dac534f4c1f4c', 'bytes': 91974}}, 'quant/dashboard/runtime_status.py': {'old': None, 'new': {'sha256': '274bae7f5278ae52ac9d00d4e5fd3393059a185bcf5567d2c5c3f34677c37710', 'bytes': 17268}}}, 'guards': {'bin/xnlh-real': {'sha256': 'ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e', 'bytes': 7606840, 'mode': 509, 'uid': 1000, 'gid': 1000}, 'bin/xnlh-ops': {'sha256': 'd8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f', 'bytes': 6862776, 'mode': 493, 'uid': 0, 'gid': 0}, 'quant/dashboard/templates/terminal_v6.html': {'sha256': '7c27d047f2952335bcc67ab992f60d294b55237b3513b1d749590fc60180c827', 'bytes': 11845, 'mode': 509, 'uid': 1000, 'gid': 1000}, 'quant/dashboard/static/js/panel.js': {'sha256': '712a7497f8939b018a14fda55462631ac87cf1e3764a7f8216384516b6e56f47', 'bytes': 97727, 'mode': 420, 'uid': 1000, 'gid': 1000}, 'quant/dashboard/static/css/panel.css': {'sha256': 'a8028b82a311ccfac489e7c73b991bc1370e8b80f2b5c1eddc2e68097c19e449', 'bytes': 25735, 'mode': 420, 'uid': 1000, 'gid': 1000}, 'quant/dashboard/gunicorn.conf.py': {'sha256': 'ef4100a58d955bdfb41a2322dc83da55260546f2b3a087e845c9d3752e26c8af', 'bytes': 1098, 'mode': 509, 'uid': 1000, 'gid': 1000}, 'quant/trading/__init__.py': {'sha256': '102dff08ba6bae16e3fbffcc4e510bbe4cdc772af960cecca70551aec82ad455', 'bytes': 580, 'mode': 509, 'uid': 1000, 'gid': 1000}, 'quant/scripts/market_collector.py': {'sha256': '5e0768b2101ece337fb47de1b7594481cee0085964eaa77edd840a4f0c524068', 'bytes': 34956, 'mode': 509, 'uid': 1000, 'gid': 1000}}}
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
