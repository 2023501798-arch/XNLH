from pathlib import Path
import hashlib,json,datetime
root=Path('/opt/xnlh')
temp=Path('/tmp/xnlh-collector-stop-6860c98-20261026')
backup=Path('/opt/xnlh/backup/collector-stop-6860c98-20261026')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(root/'quant/scripts/market_collector.py')=='5e0768b2101ece337fb47de1b7594481cee0085964eaa77edd840a4f0c524068'
assert sha(backup/'market_collector.py')=='aff6e6b37e31e276e3be37dcb8571f3460fa1c3721a38c55fce6eb718b4c8edc'
assert (backup/'manifest.json').is_file() and (backup/'rollback.py').is_file()
assert not (root/'quant/scripts/market_collector.py.stage-6860c98').exists()
assert temp.parent==Path('/tmp') and not temp.is_symlink()
assert {p.name for p in temp.iterdir()}=={'payload.tar.gz'}
p=temp/'payload.tar.gz'
assert p.is_file() and not p.is_symlink()
p.unlink();temp.rmdir()
print(json.dumps({'utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),'temp_removed':not temp.exists(),'stage_absent':True,'backup_retained':True,'rollback_executed':False}))
