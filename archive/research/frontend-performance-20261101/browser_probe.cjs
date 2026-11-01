// Offline engineering audit: actual HTML/CSS/JS, synthetic API fixtures, no real WS.
// Run through WSL node.exe: probe.cjs WINDOWS_ROOT PLAYWRIGHT_PACKAGE OUTPUT_JSON
const fs = require('node:fs'), path = require('node:path');
const crypto = require('node:crypto'), assert = require('node:assert/strict');
const [root, packagePath, output] = process.argv.slice(2);
if (!root || !packagePath || !output) throw new Error('ROOT PLAYWRIGHT_PACKAGE OUTPUT_JSON required');
const {chromium} = require(packagePath);
const base = path.join(root, 'quant/dashboard');
const syms = ['CRWV','AMD','KORU','NBIS','NET'];
const history = Object.fromEntries(syms.map(s=>[s,Array.from({length:48},(_,i)=>100+i)]));
const prices = Object.fromEntries(syms.map(s=>[s,{last:120,change_24h:1,venue:'synthetic'}]));
const pm = {valid:true,equity:1000,base_capital:1000,position_count:0,details:{},prices,price_age_s:0};
const signals = Array.from({length:25},(_,i)=>({record_id:i+1,display_date:'2026-11-01',display_ts:'12:00:00',symbol:syms[i%5],signal:'FLAT',status:'FLAT'}));
const factors = syms.map(symbol=>({symbol,signal:'FLAT',bar:'2026-11-01 11:00:00'}));
const radar = syms.map(symbol=>({symbol,price:120,ret_24h:1,badge:'neutral'}));
const trades = Array.from({length:8},(_,i)=>({ts:'2026-11-01 12:00:00',symbol:syms[i%5],direction:'LONG',entry_price:100,exit_price:101,pnl_pct:.01,pnl:1,fee:.1,exit_reason:'timeout'}));
const responses = {
 '/api/position_monitor':pm,'/api/factors':factors,'/api/signals':signals,
 '/api/market_radar':radar,'/api/fast_poll':{position_monitor:pm,factors,signals,signals_valid:true,market_radar:radar},
 '/api/trades':trades,'/api/equity':Array.from({length:2000},(_,i)=>({equity:1000+Math.sin(i/100)})),
 '/api/trade_stats':{valid:true,total_trades:28,wins:14,losses:14,avg_win:2,avg_loss:-4,today_pnl:0},
 '/api/risk_status':{valid:false,error:'synthetic fixture'},
 '/api/pool':{pool:syms.map(symbol=>({symbol,weight:.2,session:'US'})),production:[],rotation:{},stock_perp:{},alpha_freshness:[]},
 '/api/engine_config':{valid:false,status:'unavailable'},'/api/price_history':history,
 '/api/data_center':[],'/api/data_freshness':[],'/api/system_status':{services:[]}
};
function deferred(){let release;const promise=new Promise(r=>release=r);return {promise,release};}
async function open(browser, options={}) {
 const context=await browser.newContext({viewport:options.mobile?{width:390,height:844}:{width:1440,height:900},deviceScaleFactor:options.mobile?2:1});
 const page=await context.newPage();
 await page.addInitScript(()=>{
  window.__audit={requests:[],intervals:[],retries:[],sockets:[],raf:0};
  const a=__audit,fetch0=fetch.bind(window),timeout0=setTimeout.bind(window),raf0=requestAnimationFrame.bind(window);
  window.fetch=(...args)=>{a.requests.push(String(args[0]));return fetch0(...args);};
  // Explicit timer driving tests scheduling logic without making wall-time claims.
  window.setInterval=(fn,delay)=>{a.intervals.push({fn,delay});return a.intervals.length;};
  window.clearInterval=()=>{};
  window.setTimeout=(fn,delay,...args)=>{
   if(delay===3000||delay===5000){a.retries.push({fn,delay});return 90000+a.retries.length;}
   return timeout0(fn,delay,...args);
  };
  window.requestAnimationFrame=fn=>raf0(t=>{a.raf++;fn(t);});
  class OfflineSocket {
   static CONNECTING=0;static OPEN=1;static CLOSED=3;
   constructor(url){this.url=url;this.readyState=1;this.sent=[];a.sockets.push(this);timeout0(()=>this.onopen?.(),0);}
   send(x){this.sent.push(x);}
   close(){this.readyState=3;this.onclose?.();}
  }
  window.WebSocket=OfflineSocket;
 });
 const state={holds:options.holds||new Map(),blocked:[],errors:[]};page.on('pageerror',e=>state.errors.push(String(e)));
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.hostname!=='audit.invalid'){
   state.blocked.push(u.hostname);
   if(options.fontHold&&u.hostname==='fonts.googleapis.com'){await options.fontHold.promise;return route.fulfill({contentType:'text/css',body:''});}
   return route.abort();
  }
  if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(base,'templates/terminal_v6.html'),'utf8')});
  if(u.pathname.startsWith('/static/')){
   const local=path.join(base,u.pathname.slice(1));if(!fs.existsSync(local))return route.fulfill({status:404,body:''});
   const type=u.pathname.endsWith('.js')?'application/javascript':u.pathname.endsWith('.css')?'text/css':u.pathname.endsWith('.jpg')?'image/jpeg':'application/json';
   return route.fulfill({contentType:type,body:fs.readFileSync(local)});
  }
  const hold=state.holds.get(u.pathname);if(hold)await hold.promise;
  return route.fulfill({contentType:'application/json',body:JSON.stringify(responses[u.pathname]??[])});
 });
 await page.goto('http://audit.invalid/',{waitUntil:options.fontHold?'commit':'domcontentloaded'});
 return {context,page,state};
}
async function ready(page){await page.waitForFunction(()=>document.querySelector('#matrix-tbody tr')&&DATA.positionValid);await page.waitForTimeout(100);}
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 const result={schema_version:1,scope:'offline synthetic API and socket fixtures; no production data or credentials',browser:browser.version(),cases:{},hashes:{}};
 try {
  for(const f of ['static/js/panel.js','static/css/panel.css','templates/terminal_v6.html'])result.hashes[f]=crypto.createHash('sha256').update(fs.readFileSync(path.join(base,f))).digest('hex');
  const main=await open(browser);await ready(main.page);const page=main.page;
  const hold=deferred();main.state.holds.set('/api/position_monitor',hold);
  result.cases.pending_monitor=await page.evaluate(async()=>{
   window.__pending=fetchPositionMonitor();await fetchPositionMonitor();renderEquity();renderPositions();
   return {position_valid:DATA.positionValid,equity:DATA.equity,display:document.querySelector('#eq-val').textContent};
  });
  assert.equal(result.cases.pending_monitor.position_valid,false);hold.release();main.state.holds.delete('/api/position_monitor');
  await page.evaluate(()=>window.__pending);assert.equal(await page.evaluate(()=>DATA.positionValid),true);
  await page.evaluate(()=>{
   window.__calls={};for(const name of ['renderMarkets','buildSparkSVG','renderTrades','renderSignals','renderEquityChart']){
    const original=window[name];window[name]=function(...args){__calls[name]=(__calls[name]||0)+1;return original.apply(this,args);};
   }
  });
  result.cases.fast_render=await page.evaluate(async()=>{
   const signalNode=document.querySelector('#siglog').firstChild,tradeNode=document.querySelector('#trades-body').firstChild;
   const display=getComputedStyle(document.querySelector('#audit-tab-siglog')).display;
   await pollFast();return {calls:{...__calls},signal_tab_display:display,
    signal_node_replaced:signalNode!==document.querySelector('#siglog').firstChild,trade_node_replaced:tradeNode!==document.querySelector('#trades-body').firstChild,
    desktop_rows:document.querySelectorAll('#matrix-tbody tr').length,hidden_mobile_rows:document.querySelectorAll('#matrix-cards .mkt-card-mobile').length};
  });assert.equal(result.cases.fast_render.calls.renderMarkets,2);
  result.cases.same_length_history=await page.evaluate(()=>{
   const before=document.querySelector('.mkt-col-spark').innerHTML,old=buildSparkSVG('CRWV',DATA.priceHistory.CRWV,poolColor('CRWV'));
   DATA.priceHistory.CRWV=DATA.priceHistory.CRWV.slice();DATA.priceHistory.CRWV[47]=300;renderMarkets();
   return {generated_markup_changed:old!==buildSparkSVG('CRWV',DATA.priceHistory.CRWV,poolColor('CRWV')),displayed_markup_unchanged:before===document.querySelector('.mkt-col-spark').innerHTML};
  });assert.equal(result.cases.same_length_history.generated_markup_changed,true);assert.equal(result.cases.same_length_history.displayed_markup_unchanged,true);
  result.cases.equity_rebuild=await page.evaluate(()=>{const old=document.querySelector('#eq-hover-zone');renderEquityChart();return {unchanged_data_points:DATA.equityHistory.length,hover_node_replaced:old!==document.querySelector('#eq-hover-zone')};});
  await page.evaluate(()=>{const mids={};for(let i=0;i<600;i++)mids['UNRELATED'+i]='100';for(const k of poolSyms())mids['xyz:'+k]='120';_liveWsObj.onmessage({data:JSON.stringify({channel:'allMids',data:{mids}})});});await page.waitForTimeout(250);
  result.cases.quote_scope=await page.evaluate(()=>({pool_symbols:poolSyms().length,cached_quotes:Object.keys(LIVE_WS_PRICES).length,display_price_keys:Object.keys(DATA.prices).length}));
  result.cases.late_socket_close=await page.evaluate(()=>{const old=_liveWsObj;old.onerror();__audit.retries.at(-1).fn();const current=_liveWsObj;old.onclose();return {new_socket_was_created:current!==old,new_socket_not_closed:current.readyState!==WebSocket.CLOSED,current_reference_lost:_liveWsObj===null};});assert.equal(result.cases.late_socket_close.current_reference_lost,true);
  await page.emulateMedia({reducedMotion:'reduce'});const frames=await page.evaluate(()=>__audit.raf);await page.waitForTimeout(100);
  result.cases.reduced_motion=await page.evaluate(start=>({requested:matchMedia('(prefers-reduced-motion: reduce)').matches,snow_frames_continue:__audit.raf>start}),frames);
  result.cases.hidden_document=await page.evaluate(async()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));const before=__audit.requests.length;await __audit.intervals.find(t=>t.fn.name==='pollFast').fn();return {poll_fast_ran_when_hidden:__audit.requests.length>before,timer_intervals:__audit.intervals.map(x=>({name:x.fn.name,ms:x.delay}))};});
  result.cases.browser_errors=main.state.errors;assert.deepEqual(main.state.errors,[]);await main.context.close();
  const barrier=deferred(),delayed=await open(browser,{holds:new Map([['/api/data_center',barrier]])});await delayed.page.waitForTimeout(250);
  result.cases.initial_barrier=await delayed.page.evaluate(()=>({equity_loaded:DATA.positionValid,equity_display:document.querySelector('#eq-val').textContent,intervals_started:__audit.intervals.some(x=>x.fn.name==='pollFast')}));
  assert.equal(result.cases.initial_barrier.equity_loaded,true);assert(!result.cases.initial_barrier.equity_display.includes('1,000'));
  barrier.release();delayed.state.holds.clear();await ready(delayed.page);await delayed.context.close();
  const fonts=deferred(),font=await open(browser,{fontHold:fonts});await font.page.waitForTimeout(250);
  result.cases.font_dependency=await font.page.evaluate(()=>({panel_started:typeof api==='function',api_requests:__audit.requests.length,ready_state:document.readyState}));
  fonts.release();await ready(font.page);await font.context.close();
  const mobile=await open(browser,{mobile:true});await ready(mobile.page);
  result.cases.mobile=await mobile.page.evaluate(()=>({viewport:innerWidth,desktop_hidden:getComputedStyle(document.querySelector('.desktop-only')).display==='none',desktop_rows_still_exist:document.querySelectorAll('#matrix-tbody tr').length,mobile_rows:document.querySelectorAll('#matrix-cards .mkt-card-mobile').length}));
  assert.deepEqual(mobile.state.errors,[]);await mobile.context.close();
  result.status='completed';fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({status:result.status,browser:result.browser,cases:Object.keys(result.cases),output}));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
