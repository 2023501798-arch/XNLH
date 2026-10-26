from pathlib import Path
import os,sys,json,subprocess,time,datetime,hashlib
w=Path('/home/man_shan_ji/wt/codex-collector-shutdown')
lab=w/'scratch/isolated-data'
env={k:v for k,v in os.environ.items() if k in ['PATH','HOME','USER','LOGNAME','LANG','WSL_INTEROP','WSL_DISTRO_NAME','SYSTEMROOT']}
env.update(XNLH_DATA_DIR=str(lab),BASELINE_DATA_DIR=str(lab/'baseline'),PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1',TZ='UTC',AUDIT_EMPTY=str(lab/'empty-env'),AUDIT_HOSTS=str(lab/'hosts'),AUDIT_SSH_EMPTY=str(lab/'empty-ssh'))
env.update(PYTEST_PLUGINS='failure_observer',PYTHONPATH=str(w/'scratch'),AUDIT_FAILURE_DIR=str(w/'scratch/failure-details-v4'))
argv=['unshare', '-Urnm', '--', '/bin/bash', '-c', 'mount --make-rprivate /; mount --bind /home/man_shan_ji/wt/codex-collector-shutdown/scratch/isolated-data/hardcoded-data /mnt/d/XNLH/data || exit; mount --bind /home/man_shan_ji/wt/codex-collector-shutdown/scratch/isolated-data/baseline/universe.db /mnt/d/XNLH/quant/universe/universe.db || exit; for f in /mnt/d/XNLH/.env /opt/xnlh/.env; do if test -e "$f"; then mount --bind "$AUDIT_EMPTY" "$f" || exit; fi; done; if test -d "$HOME/.ssh"; then mount --bind "$AUDIT_SSH_EMPTY" "$HOME/.ssh" || exit; fi; mount --bind "$AUDIT_HOSTS" /etc/hosts || exit; /usr/sbin/ip link set lo up && exec setpriv --bounding-set=-dac_override,-dac_read_search "$@"', 'isolated-dashboard-gate'] + ['/home/man_shan_ji/xnlh-venv/bin/python','quant/scripts/code_check.py','--full']
log=w/'scratch/collector-shutdown/full-v4.log'
assert not log.exists()
start=time.monotonic()
with log.open('wb') as stream:
 p=subprocess.run(argv,cwd=w,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=900)
r={'source':subprocess.check_output(['git','rev-parse','HEAD'],cwd=w,text=True).strip(),'tracked_diff_empty':subprocess.check_output(['git','diff','HEAD','--'],cwd=w)==b'','utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proc_returncode':p.returncode,'elapsed_s':time.monotonic()-start,'argv':argv,'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'scope':'private SQLite copies, pinned baseline, loopback-only network namespace, dotenv and SSH keys masked'}
(w/'scratch/collector-shutdown/full-v4.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps(r));print(log.read_text()[-6500:])
sys.exit(p.returncode)
