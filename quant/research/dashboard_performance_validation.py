"""Repeat the dashboard first-paint benchmark on a private fixture. Run as a script."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import argparse
import atexit
import base64
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

work = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description='Compare dashboard first paint with private SQLite and loopback Gunicorn.')
parser.add_argument('--playwright', type=Path, required=True, help='Existing Playwright Node package directory (WSL path)')
parser.add_argument('--node', default='node', help='Node executable, or absolute WSL path to node.exe')
parser.add_argument('--main', default='f6f55b1', help='Main reference Git revision')
parser.add_argument('--reference', default='5569991', help='Pre-change candidate Git revision')
args = parser.parse_args()
os.chdir(work)
scratch = work / 'scratch'
scratch.mkdir(exist_ok=True)
temporary = tempfile.TemporaryDirectory(prefix='dashboard-benchmark-', dir=scratch)
atexit.register(temporary.cleanup)
folder = Path(temporary.name)
browser_source = r"""
const {chromium}=require(process.argv[2]);
const ports=JSON.parse(process.argv[3]);
const labels=['account','risk','markets','warm','queue_max'];
const js=async()=>{
 const browser=await chromium.launch({headless:true,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 const result={};
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   const points=Object.fromEntries(Object.keys(ports).map(k=>[k,[]]));
   for(let i=0;i<30;i++){
    const variants=Object.keys(ports);
    for(const name of variants.slice(i%3).concat(variants.slice(0,i%3))){
     const url='http://127.0.0.1:'+ports[name];
     const ctx=await browser.newContext({viewport,httpCredentials:{username:'fixture',password:'benchmark-fixture',origin:url}});
     try{
      const page=await ctx.newPage();
      await page.route('**/*',route=>route.request().url().startsWith(url+'/')?route.continue():route.abort());
      await page.addInitScript(()=>{
       window.bench={};
       window.WebSocket=class { static OPEN=1; static CONNECTING=0; constructor(){this.readyState=1;} send(){} close(){} };
       const draw=()=>{
        if(typeof DATA!=='undefined'){
         if(DATA.positionValid&&document.querySelector('#eq-val')?.textContent.includes('1000.0000'))bench.account??=performance.now();
         if(DATA.risk?.valid&&document.querySelector('#risk-body .risk-grid'))bench.risk??=performance.now();
         if(document.querySelector(innerWidth < 700 ? '#matrix-cards [data-sym]' : '#matrix-tbody tr[data-sym]'))bench.markets??=performance.now();
        }
        if(Object.keys(bench).length<3)requestAnimationFrame(draw);
       };requestAnimationFrame(draw);
      });
      const system = page.waitForResponse(r=>new URL(r.url()).pathname==='/api/system_status');
      await page.goto(url,{waitUntil:'domcontentloaded',timeout:15000});
      await page.waitForFunction(()=>bench.account&&bench.risk&&bench.markets,{},{timeout:10000});
      await page.evaluate(async()=>{
        const t=performance.now();
        await Promise.all([pollFast(),fetchRisk()]);
        bench.warm=performance.now()-t;
      });
      await (await system).finished();
      await page.waitForFunction(()=>performance.getEntriesByType('resource').some(x=>x.name.includes('/api/system_status')));
      const point=await page.evaluate(()=>{
        const api=performance.getEntriesByType('resource').filter(x=>x.name.includes('/api/'));
        return {...bench,queue_max:Math.max(0,...api.map(x=>x.requestStart-x.fetchStart)),api_ms:api.map(x=>[new URL(x.name).pathname,x.responseEnd-x.requestStart])};
      });
      points[name].push(point);
     }finally{await ctx.close();}
    }
   }
   const pct=(v,p)=>+v.slice().sort((a,b)=>a-b)[Math.ceil(v.length*p)-1].toFixed(1);
   result[viewport.width]=Object.fromEntries(Object.entries(points).map(([name,rows])=>[name,{
    ...Object.fromEntries(labels.map(k=>[k,[pct(rows.map(x=>x[k]),.5),pct(rows.map(x=>x[k]),.95)]])),
    interfaces:Object.fromEntries(['/api/position_monitor','/api/risk_status','/api/pool','/api/system_status'].flatMap(k=>{
      const v=rows.flatMap(x=>x.api_ms.filter(t=>t[0]===k).map(t=>t[1]));
      return v.length?[[k,[pct(v,.5),pct(v,.95)]]]:[];
    }))
   }]));
   process.stdout.write(JSON.stringify({viewport:viewport.width,metrics:result[viewport.width]})+'\n');
  }
 }finally{await browser.close();}
};
js().catch(e=>{console.error(e);process.exitCode=1;});
"""
(folder/'browser.cjs').write_text(browser_source, encoding='utf-8')
data = folder/'data'
data.mkdir(exist_ok=True)
now = datetime.now(timezone.utc).replace(microsecond=0)
ts = now.strftime('%Y-%m-%d %H:%M:%S')
with sqlite3.connect(data/'trading_log.db') as c:
    c.executescript("""
        CREATE TABLE equity(ts TEXT PRIMARY KEY,equity REAL,capital REAL,positions INTEGER);
        CREATE TABLE position_snapshots(ts,symbol,size,entry_price,mark_price);
        CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value);
        CREATE TABLE pool_symbols(symbol TEXT PRIMARY KEY,config,updated_at);
        CREATE TABLE signals(ts,symbol,direction,status,reason,entry_price,stop_loss_price);
        CREATE TABLE trades(symbol,pnl,fee_total,ts,exit_time);
        CREATE TABLE event_log(timestamp,event_type,data);
    """)
    c.executemany('INSERT INTO equity VALUES (?,1000,1000,0)',
        (((now-timedelta(minutes=i)).strftime('%Y-%m-%d %H:%M:%S'),) for i in range(1,133627)))
    c.execute('UPDATE equity SET ts=substr(ts,1,19) WHERE length(ts)>19')
    c.execute('INSERT INTO equity VALUES (?,1000,1000,0)', (ts,))
    c.execute("INSERT INTO position_snapshots VALUES (?,'__FLAT__',0,0,0)", (ts,))
    c.executemany('INSERT INTO shadow_state VALUES (?,?)',[
       ('base_capital','1000'),('kill_switch_stopped','0'),('peak_equity','1020'),
       ('consecutive_losses','0'),('day_start_equity','1000'),('daily_anchor_day',ts[:10]),
       ('breadth_gate_state',json.dumps(dict(state='ON',b_now=.15,asof=ts)))])
    c.executemany('INSERT INTO pool_symbols VALUES (?, ?, ?)',
        [(s,'{"weight":0.2}',ts) for s in ['AMD','CRWV','KORU','NET','NBIS']])
with sqlite3.connect(data/'alpha_os.db') as c:
    c.execute('CREATE TABLE ohlcv_1h(symbol TEXT,ts TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL, PRIMARY KEY(symbol, ts))')
    c.executemany('INSERT INTO ohlcv_1h VALUES (?,?,100,101,99,100,200)',(
        (symbol,(now.replace(minute=0,second=0)-timedelta(hours=i)).strftime('%Y-%m-%d %H:%M:%S'))
        for symbol in ['AMD','CRWV','KORU','NET','NBIS'] for i in range(1,361)))
with sqlite3.connect(data/'universe.db') as c:
    c.executescript("CREATE TABLE kv(k,v); CREATE TABLE symbols(symbol,state);")
for folder_name in ('trades','market_data'):
    path=data/folder_name/'AMD'
    path.mkdir(parents=True)
    for i in range(100):
        (path/f'{i}.jsonl.gz').touch()
(folder/'wsgi.py').write_text("""
import datetime, os, sys, types
from pathlib import Path
from flask import request
from jinja2 import FileSystemLoader
root=Path(os.environ['BENCH_ROOT'])
sys.path.insert(0,str(root))
sys.path.insert(0,str(root/'quant'))
from dashboard import app as panel
assets=Path(os.environ['BENCH_ASSETS'])
source=assets/'app.py'
if source.exists():
    exec(compile(source.read_bytes(), str(panel.__file__), 'exec'), panel.__dict__)
panel.app.template_folder=str(assets/'templates')
panel.app.jinja_loader=FileSystemLoader(panel.app.template_folder)
panel.app.static_folder=str(assets/'static')
panel.app.static_url_path='/static'
panel._ensure_price_thread=lambda: None
panel.UNIVERSE_DB=str(Path(os.environ['XNLH_DATA_DIR'])/'universe.db')
freeze=datetime.datetime.fromisoformat(os.environ['BENCH_TIME'])
class Clock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return freeze.astimezone(tz) if tz else freeze.replace(tzinfo=None)
panel.datetime=Clock
panel.subprocess.run=lambda *args, **kwargs: types.SimpleNamespace(returncode=1,stdout='',stderr='')
application=panel.create_production_app()
""")
versions={'main':args.main,'batch2':args.reference,'batch3':None}
assets={}
for name,rev in versions.items():
    target=folder/name
    for f in ['app.py','static/js/panel.js','templates/terminal_v6.html']:
        p=target/f
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(subprocess.check_output(['git','show',f'{rev}:quant/dashboard/{f}']) if rev else (work/'quant/dashboard'/f).read_bytes())
    for f in ('css','img','video','manifest.json'):
        origin=work/'quant/dashboard/static'/f
        if origin.exists():
            (target/'static'/f).symlink_to(origin,target_is_directory=origin.is_dir())
    assets[name]=target
servers=[]
ports={}
files=[]
try:
    for name in versions:
        with socket.socket() as free:
            free.bind(('127.0.0.1',0))
            port=free.getsockname()[1]
        ports[name]=port
        out=(folder/f'{name}.log').open('wb')
        files.append(out)
        env={**os.environ,'BENCH_ROOT':str(work),'BENCH_ASSETS':str(assets[name]),
             'BENCH_TIME':now.isoformat(),'XNLH_DATA_DIR':str(data),
             'DASHBOARD_HOST':'127.0.0.1','DASHBOARD_PORT':str(port),
             'DASHBOARD_USER':'fixture','DASHBOARD_PASS':'benchmark-fixture',
             'PYTHON_DOTENV_DISABLED':'1','PYTHONDONTWRITEBYTECODE':'1'}
        proc=subprocess.Popen([sys.executable,'-m','gunicorn','--config',str(work/'quant/dashboard/gunicorn.conf.py'),'wsgi:application'],cwd=folder,env=env,stdout=out,stderr=out)
        servers.append(proc)
        hdr={'Authorization':'Basic '+base64.b64encode(b'fixture:benchmark-fixture').decode()}
        for i in range(70):
            if proc.poll() is not None:
                raise RuntimeError((folder/f'{name}.log').read_text())
            try:
                with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/api/position_monitor',headers=hdr),timeout=.5) as response:
                    assert json.load(response)['valid']
                with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/api/risk_status',headers=hdr),timeout=.5) as response:
                    assert json.load(response)['valid']
                break
            except OSError:
                time.sleep(.2)
        else:
            raise RuntimeError((folder/f'{name}.log').read_text()[-4000:])
    def node_path(path):
        if args.node.lower().endswith('.exe'):
            return subprocess.check_output(['wslpath','-w',str(path)],text=True).strip()
        return str(path)

    command = [args.node, node_path(folder/'browser.cjs'), node_path(args.playwright.resolve()), json.dumps(ports)]
    subprocess.run(command,check=True,timeout=270)
finally:
    for proc in servers: proc.terminate()
    for proc in servers: proc.wait(timeout=10)
    for out in files: out.close()
