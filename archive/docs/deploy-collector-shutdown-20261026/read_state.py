from pathlib import Path
import subprocess,json,hashlib,datetime,os
def run(args):return subprocess.check_output(args,text=True).strip()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def service(name):
 out=run(['systemctl','show',name,'-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','Result','-p','ExecMainStatus','-p','ExecMainStartTimestamp','-p','FragmentPath','-p','ControlGroup','-p','TimeoutStopUSec','-p','TimeoutStartUSec'])
 d=dict(x.split('=',1) for x in out.splitlines())
 d['unit_sha256']=sha(d['FragmentPath'])
 pid=d['MainPID']
 if int(pid)>0:
  d['cmdline_sha256']=sha('/proc/'+pid+'/cmdline')
  if name=='xnlh-real':d['running_sha256']=sha('/proc/'+pid+'/exe')
 return d
files=['quant/scripts/market_collector.py','quant/trading/__init__.py','quant/dashboard/app.py','quant/dashboard/gunicorn.conf.py','bin/xnlh-real','bin/xnlh-ops']
snapshot={'utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
 'services':{s:service(s) for s in ['xnlh-real','xnlh-dashboard','xnlh-market-collector']},
 'files':{},
 'trading_tail':run(['tail','-n','3','/opt/xnlh/data/logs/trading.log']),
 'collector_journal':run(['journalctl','-u','xnlh-market-collector','-n','12','--no-pager','-o','short-iso'])}
for name in files:
 p=Path('/opt/xnlh')/name;st=p.stat()
 snapshot['files'][name]={'sha256':sha(p),'size':st.st_size,'mode':st.st_mode&0o777,'uid':st.st_uid,'gid':st.st_gid,'symlink':p.is_symlink()}
meta=[]
for folder in ['market_data','trades']:
 items=sorted((Path('/opt/xnlh/data')/folder).glob('*/*.jsonl.gz'),key=lambda p:p.stat().st_mtime,reverse=True)[:4]
 for p in items:
  st=p.stat();meta.append({'path':str(p),'size':st.st_size,'mtime_ns':st.st_mtime_ns})
snapshot['samples']=meta
snapshot['websockets_version']=run(['/opt/xnlh/.venv/bin/python','-B','-c','from importlib.metadata import version; print(version("websockets"))'])
print(json.dumps(snapshot,ensure_ascii=False))
