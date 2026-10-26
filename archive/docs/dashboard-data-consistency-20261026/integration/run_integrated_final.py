from pathlib import Path
import json,os,subprocess,time,datetime,hashlib
r=Path(__file__).resolve().parents[1]
lab=r/"scratch/isolated-data"
env={k:v for k,v in os.environ.items() if k in ["PATH","HOME","USER","LOGNAME","LANG","WSL_INTEROP","WSL_DISTRO_NAME","SYSTEMROOT"]}
env.update(XNLH_DATA_DIR=str(lab),BASELINE_DATA_DIR=str(lab/"baseline"),PYTHON_DOTENV_DISABLED="1",PYTHONDONTWRITEBYTECODE="1",TZ="UTC",AUDIT_EMPTY=str(lab/"empty-env"),AUDIT_HOSTS=str(lab/"hosts"),PYTEST_PLUGINS="failure_observer",PYTHONPATH=str(r/"scratch"),AUDIT_FAILURE_DIR=str(r/"scratch/failure-details"))
argv=json.loads((r/"scratch/full-integrated.json").read_text())["argv"]
source=subprocess.check_output(["git","rev-parse","HEAD"],cwd=r,text=True).strip()
assert subprocess.check_output(["git","diff","HEAD","--"],cwd=r)==b""
start=datetime.datetime.now(datetime.timezone.utc).isoformat();begin=time.monotonic()
log=r/"scratch/full-integrated-final.log"
assert not log.exists()
with log.open("wb") as stream:
    p=subprocess.run(argv,cwd=r,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=900)
receipt={"source":source,"started_utc":start,"elapsed_s":time.monotonic()-begin,"proc_returncode":p.returncode,"log_sha256":hashlib.sha256(log.read_bytes()).hexdigest(),"argv":argv,"observer":"readonly pytest failure traceback capture; no test changes","scope":"private data and pinned baseline; loopback only; no production"}
(r/"scratch/full-integrated-final.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n")
print(json.dumps(receipt,ensure_ascii=False));print(log.read_text()[-6500:])
