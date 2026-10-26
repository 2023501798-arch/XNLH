"""Real Chrome + loopback synthetic API fixtures; no production or external WS."""
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json, subprocess, threading, urllib.parse, datetime, re, html, shutil
ROOT=Path(__file__).resolve().parents[1]
OUT=Path('/mnt/d/XNLH/scratch/dashboard-data-consistency-20261026')
OUT.mkdir(exist_ok=True)
now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
pm=dict(valid=True,equity=1000,base_capital=1000,position_count=0,details={},prices={},price_age_s=0)
signals=[dict(record_id=str(i),symbol='CRWV',direction='LONG',status='PENDING',reason='dual_mode_1h bar=2026-10-26 00:00:00',display_date='10-26',display_ts='01:00:00') for i in range(60)]
signals.append(dict(record_id='bad',symbol='CRWV',direction='LONG',status='EXECUTED',time_valid=False,ts='damaged-time',utc_ts=None))
trade=dict(ts=now,symbol='CRWV',direction='LONG',entry_price=100,exit_price=101,pnl=.943,fee_total=.0535,pnl_pct=.00943,exit_type='timeout')
cfg=dict(version='BREAKOUT_V20',factor='dual_mode_1h',factor_display='momentum_breakout',leverage=2,factor_params=dict(hold_hours=3,wick_threshold=.38,body_threshold=.55,enable_sweep=False),risk_params=dict(fixed_sl=.03,trailing_sl=.015,be_threshold=.015,be_buffer=.002,take_profit=.08,max_positions=5))
stats=dict(valid=True,since_date='fixture',total_trades=1,wins=1,losses=0,realized_pnl=.943,today_pnl=.943,avg_win=.943,avg_loss=0,ledger_costs=dict(fees=dict(valid=True,total='1.093',records=1)))
payloads={
'/api/position_monitor':pm,'/api/fast_poll':dict(position_monitor=pm,signals=signals,signals_valid=True,factors=[],market_radar=[]),
'/api/signals':signals,'/api/engine_config':cfg,'/api/risk_status':dict(valid=True,is_stopped=False,drawdown_pct=0,max_drawdown_pct=10,consecutive_losses=0,max_consecutive_losses=6,daily_loss_pct=0,max_daily_loss_pct=5),
'/api/equity':[dict(equity=1000,ts=now)],'/api/trades':[trade],'/api/positions':[],'/api/factors':[],'/api/data_status':{'ohlcv_1h':[]},'/api/market_radar':[],
'/api/data_center':{},'/api/price_history':{},'/api/trade_stats':stats,'/api/system_status':dict(cpu_pct=2,mem_pct=20,disk_pct=40,services=[]),'/api/pool':dict(pool=[],production=[],rotation={},alpha_freshness=[])}
prefix="""<style>*{animation:none!important;transition:none!important}</style><script>
window.__auditErrors=[];window.addEventListener('error',e=>{if(e.message)window.__auditErrors.push(e.message)});window.addEventListener('unhandledrejection',e=>window.__auditErrors.push(String(e.reason)));
window.WebSocket=class {constructor(){this.readyState=0;}send(){}close(){this.readyState=3;}};window.WebSocket.OPEN=1;
window.addEventListener('DOMContentLoaded',()=>setTimeout(async()=>{
try {
 await pollFast();await pollMedium();await pollSlow();
 const tab=document.querySelector('[data-audit-tab="siglog"]');tab.click();
 const section=document.getElementById('audit-tab-siglog');
 const before=section.classList.contains('active');
 const more=document.getElementById('signal-more');more.click();
 const after=section.classList.contains('active');
 const lines=document.getElementById('siglog').querySelectorAll('.log-line').length;
 tab.click();
 more.click();
 const finalRows=document.getElementById('siglog').querySelectorAll('.log-line').length;
 const finalTab=section.classList.contains('active');
 const result={width:innerWidth,scroll:document.documentElement.scrollWidth,equity:document.getElementById('eq-val').textContent,feeTotal:document.getElementById('stat-fees').textContent,tradeText:document.getElementById('trades-body').textContent,cardDisplay:getComputedStyle(document.getElementById('trades-cards')).display,glass:getComputedStyle(document.documentElement).getPropertyValue('--glass').trim(),beforeMoreTabActive:before,afterMoreTabActive:after,signalRowsAfterClick:lines,finalRows:finalRows,finalTabActive:finalTab,moreHidden:more.hidden,timeIssueCount:document.getElementById('siglog-count').textContent,errors:window.__auditErrors};
 const marker=document.createElement('pre');marker.id='audit-result';marker.hidden=true;marker.textContent=JSON.stringify(result);document.body.appendChild(marker);
}catch(e){const marker=document.createElement('pre');marker.id='audit-result';marker.hidden=true;marker.textContent=JSON.stringify({error:String(e),errors:window.__auditErrors});document.body.appendChild(marker)}
},1500));
</script>"""
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        path=urllib.parse.urlsplit(self.path).path
        if path=='/':
            text=(ROOT/'quant/dashboard/templates/terminal_v6.html').read_text().replace('<head>','<head>'+prefix).replace('<body>','<body><div style="position:fixed;bottom:0;right:0;z-index:99999;background:#ffdb85;color:black">本地合成数据 · 非实盘</div>')
            data=text.encode();ct='text/html; charset=utf-8'
        elif path in payloads:data=json.dumps(payloads[path]).encode();ct='application/json'
        elif path.startswith('/static/'):
            target=(ROOT/'quant/dashboard'/path.lstrip('/')).resolve()
            if not target.is_relative_to((ROOT/'quant/dashboard/static').resolve()) or not target.is_file():self.send_error(404);return
            data=target.read_bytes();ct={'.js':'application/javascript','.css':'text/css','.jpg':'image/jpeg','.json':'application/json'}.get(target.suffix,'application/octet-stream')
        else:self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',ct);self.send_header('Content-Length',str(len(data)))
        self.send_header('Content-Security-Policy',"default-src 'self' data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self' data:")
        self.end_headers();self.wfile.write(data)
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()

import urllib.request,base64,websocket,os,time
os.environ['NO_PROXY']='localhost,127.0.0.1'
profile=OUT/'chrome-cdp390'
wp=lambda p:subprocess.check_output(['wslpath','-w',str(p)],text=True).strip()
argv=['/mnt/c/Program Files/Google/Chrome/Application/chrome.exe','--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-extensions','--no-proxy-server','--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1','--remote-debugging-port=0','--remote-allow-origins=http://localhost','--user-data-dir='+wp(profile),'about:blank']
err=(OUT/'cdp390.stderr').open('w')
proc=subprocess.Popen(argv,stdout=err,stderr=err)
sock=None;serial=0
def rpc(method,params=None):
    global serial
    serial+=1
    current=serial
    sock.send(json.dumps({'id':current,'method':method,'params':params or {}}))
    while True:
        msg=json.loads(sock.recv())
        if msg.get('id')==current:
            assert 'error' not in msg,msg
            return msg.get('result',{})
try:
    active=profile/'DevToolsActivePort'
    deadline=time.monotonic()+15
    while not active.exists():
        assert proc.poll() is None
        if time.monotonic()>deadline:raise TimeoutError('CDP startup')
        time.sleep(.2)
    port=int(active.read_text().splitlines()[0])
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:'+str(port)+'/json/list',timeout=5) as resp:
        pages=json.load(resp)
    target=next(p for p in pages if p['type']=='page')
    sock=websocket.create_connection(target['webSocketDebuggerUrl'],origin='http://localhost',timeout=5,http_no_proxy=['localhost','127.0.0.1'])
    rpc('Page.enable')
    rpc('Emulation.setDeviceMetricsOverride',{'width':390,'height':1000,'deviceScaleFactor':1,'mobile':True})
    rpc('Page.navigate',{'url':'http://localhost:'+str(server.server_port)+'/'})
    deadline=time.monotonic()+25
    result=None
    while time.monotonic()<deadline:
        answer=rpc('Runtime.evaluate',{'expression':"document.getElementById('audit-result')?.textContent",'returnByValue':True})
        value=answer.get('result',{}).get('value')
        if value:
            result=json.loads(value)
            break
        time.sleep(.3)
    assert result and result.get('width')==390,result
    image=rpc('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})
    (OUT/'mobile-390.png').write_bytes(base64.b64decode(image['data']))
    (OUT/'mobile-390.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False),flush=True)
    rpc('Browser.close')
    proc.wait(timeout=10)
finally:
    if sock:sock.close()
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=10)
    err.close()
    server.shutdown();server.server_close()
    shutil.rmtree(profile,ignore_errors=True)
