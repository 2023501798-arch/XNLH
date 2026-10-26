from pathlib import Path
from contextlib import closing
import sqlite3,shutil,json,os,subprocess,time,datetime,hashlib
r=Path(__file__).resolve().parents[1]
lab=r/'scratch/isolated-data';lab.mkdir()
fixed=lab/'baseline';fixed.mkdir()
for name in ['alpha_os.db','hyperliquid_1h.db','universe.db']:
    shutil.copyfile(Path('/mnt/d/XNLH/data/baseline')/name,fixed/name)
for name in ['alpha_os.db','hyperliquid_1h.db','universe.db','trading_log.db']:
    source=Path('/mnt/d/XNLH/scratch/fresh_data')/name
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as reader:
        with closing(sqlite3.connect(lab/name)) as writer:reader.backup(writer)
bars=json.loads(Path('/mnt/d/XNLH/scratch/principal-candidates-20261025/public-candles.json').read_text())
with sqlite3.connect(lab/'hyperliquid_1h.db') as c:
    for b in bars:
        ts=datetime.datetime.fromtimestamp(b['t']/1000,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        c.execute('DELETE FROM ohlcv_1h WHERE symbol=? AND ts=?',('BTC',ts))
        c.execute('INSERT INTO ohlcv_1h(ts,symbol,open,high,low,close,volume) VALUES (?,?,?,?,?,?,?)',(ts,'BTC',float(b['o']),float(b['h']),float(b['l']),float(b['c']),float(b['v'])))
links={r/'data':lab,r/'quant/universe/universe.db':lab/'universe.db',r/'quant/data/alpha_os.db':lab/'alpha_os.db',r/'quant/data/hyperliquid_1h.db':lab/'hyperliquid_1h.db',r/'quant-rs/target':Path('/home/man_shan_ji/.cargo_target_cache/xnlh')}
for dest,target in links.items():
    assert not dest.exists() and not dest.is_symlink(),str(dest)
    dest.parent.mkdir(exist_ok=True,parents=True)
    dest.symlink_to(target)
(lab/'empty-env').write_text('')
(lab/'hosts').write_text('127.0.0.1 localhost\n::1 localhost\n8.8.8.8 api.hyperliquid.xyz api.hyperliquid-testnet.xyz\n')
env={k:v for k,v in os.environ.items() if k in ['PATH','HOME','USER','LOGNAME','LANG','WSL_INTEROP','WSL_DISTRO_NAME','SYSTEMROOT']}
env.update(XNLH_DATA_DIR=str(lab),BASELINE_DATA_DIR=str(fixed),PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1',TZ='UTC',AUDIT_EMPTY=str(lab/'empty-env'),AUDIT_HOSTS=str(lab/'hosts'))
argv=json.loads((r/'archive/docs/dashboard-review-tail-20261026/full.json').read_text())['argv']
source=subprocess.check_output(['git','rev-parse','HEAD'],cwd=r,text=True).strip()
assert subprocess.check_output(['git','diff','HEAD','--'],cwd=r)==b''
start=datetime.datetime.now(datetime.timezone.utc).isoformat();begin=time.monotonic()
log=r/'scratch/full-integrated.log'
with log.open('wb') as stream:
    p=subprocess.run(argv,cwd=r,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=900)
receipt={'source':source,'started_utc':start,'elapsed_s':time.monotonic()-begin,'proc_returncode':p.returncode,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'argv':argv,'scope':'private data and separately pinned baseline; loopback only; no production'}
(r/'scratch/full-integrated.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(receipt,ensure_ascii=False));print(log.read_text()[-6500:])
