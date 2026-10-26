from pathlib import Path
import os,sys,json,subprocess,time,datetime,hashlib
r=Path(__file__).resolve().parents[1];lab=r/"scratch/isolated-data"
env={k:v for k,v in os.environ.items() if k in ["PATH","HOME","USER","LOGNAME","LANG","WSL_INTEROP","WSL_DISTRO_NAME","SYSTEMROOT"]}
env.update(XNLH_DATA_DIR=str(lab),BASELINE_DATA_DIR=str(lab/"baseline"),PYTHON_DOTENV_DISABLED="1",PYTHONDONTWRITEBYTECODE="1",TZ="UTC",AUDIT_EMPTY=str(lab/"empty-env"),AUDIT_HOSTS=str(lab/"hosts"),AUDIT_SSH_EMPTY=str(lab/"empty-ssh"))
prefix=json.loads((r/"archive/docs/dashboard-data-consistency-20261026/integration/full-integrated-final.json").read_text())["argv"][:-3]
prefix[5]=prefix[5].replace('mount --bind "$AUDIT_HOSTS"', 'if test -d "$HOME/.ssh"; then mount --bind "$AUDIT_SSH_EMPTY" "$HOME/.ssh" || exit; fi; mount --bind "$AUDIT_HOSTS"')
mode=sys.argv[1]
if mode in ("full-observed","full-final"):
    env.update(PYTEST_PLUGINS="failure_observer",PYTHONPATH=str(r/"scratch"),AUDIT_FAILURE_DIR=str(r/("scratch/failure-details-final" if mode=="full-final" else "scratch/failure-details")))
commands={
    "params":["/home/man_shan_ji/xnlh-venv/bin/python","quant/scripts/param_audit.py"],
    "go":["go","test","-race","-count=1","./pkg/ops","-run","TestCollectManifest|TestPackManifest"],
    "full":["/home/man_shan_ji/xnlh-venv/bin/python","quant/scripts/code_check.py","--full"],
    "full-observed":["/home/man_shan_ji/xnlh-venv/bin/python","quant/scripts/code_check.py","--full"],
    "full-final":["/home/man_shan_ji/xnlh-venv/bin/python","quant/scripts/code_check.py","--full"],
}
argv=prefix+commands[mode];cwd=r/"quant-go" if mode=="go" else r
log=r/("scratch/"+mode+".log");assert not log.exists()
started=datetime.datetime.now(datetime.timezone.utc).isoformat();begin=time.monotonic()
with log.open("wb") as output:
    p=subprocess.run(argv,cwd=cwd,env=env,stdout=output,stderr=subprocess.STDOUT,timeout=900)
receipt={"source":subprocess.check_output(["git","rev-parse","HEAD"],cwd=r,text=True).strip(),"tracked_diff_empty":subprocess.check_output(["git","diff","HEAD","--"],cwd=r)==b"","mode":mode,"utc":started,"elapsed_s":time.monotonic()-begin,"proc_returncode":p.returncode,"log_sha256":hashlib.sha256(log.read_bytes()).hexdigest(),"argv":argv,"scope":"private SQLite copies; pinned baseline; loopback-only namespace; dotenv and SSH keys masked"}
(r/("scratch/"+mode+".json")).write_text(json.dumps(receipt,indent=2)+"\n")
print(json.dumps(receipt));print(log.read_text()[-4500:])
sys.exit(p.returncode)
