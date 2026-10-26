import hashlib,json,subprocess,datetime,urllib.request,urllib.error
from pathlib import Path
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()
def cmd(args):
    p=subprocess.run(args,text=True,capture_output=True,check=True)
    return p.stdout.strip()
services={}
for name in ['xnlh-real','xnlh-dashboard','xnlh-market-collector']:
    out=cmd(['systemctl','show',name,'-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestamp','-p','ActiveState','-p','SubState','-p','FragmentPath'])
    row=dict(line.split('=',1) for line in out.splitlines())
    pid=int(row['MainPID'])
    if pid:
        row['cmdline_sha256']=sha('/proc/'+str(pid)+'/cmdline')
        if name=='xnlh-real':row['running_sha256']=sha('/proc/'+str(pid)+'/exe')
        if name=='xnlh-dashboard':
            row['children']=cmd(['cat','/proc/'+str(pid)+'/task/'+str(pid)+'/children']).split()
    row['unit_sha256']=sha(row['FragmentPath'])
    services[name]=row
files={}
for rel in ['quant/dashboard/app.py','quant/dashboard/templates/terminal_v6.html','quant/dashboard/static/js/panel.js','quant/dashboard/static/css/panel.css','quant/dashboard/gunicorn.conf.py','bin/xnlh-real','bin/xnlh-ops','quant/trading/__init__.py','quant/universe/momentum_selector.py','quant/universe/registry.py']:
    p=Path('/opt/xnlh')/rel
    if not p.exists():
        files[rel]={'exists':False,'symlink':p.is_symlink()}
        continue
    st=p.stat()
    files[rel]={'sha256':sha(p),'size':st.st_size,'mode':st.st_mode&0o777,'uid':st.st_uid,'gid':st.st_gid,'symlink':p.is_symlink()}
try:
    response=urllib.request.urlopen('http://127.0.0.1:5002/api/fast_poll',timeout=8)
    http=response.status
except urllib.error.HTTPError as e:http=e.code
print(json.dumps({'utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),'services':services,'files':files,'unauth_http':http,'trading_tail':cmd(['tail','-n','14','/opt/xnlh/data/logs/trading.log'])},ensure_ascii=False,indent=2))
